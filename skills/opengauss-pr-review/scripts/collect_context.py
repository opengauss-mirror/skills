#!/usr/bin/env python3
"""Collect a pinned, read-only Git comparison for openGauss PR review.

Python 3.10+, Git. No network, checkout, hooks, build, or working-tree edits.
Writes a new output directory and a disposable bare Git view in OS temp.
stdout is a compact JSON receipt.
"""

import argparse
from contextlib import contextmanager
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid


class ReviewError(Exception):
    pass


def git(repo, *args, allowed=(0,), isolated=False):
    env = os.environ.copy()
    env["GIT_OPTIONAL_LOCKS"] = "0"
    # Do not inherit plumbing overrides that could select a different index/tree.
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        env.pop(key, None)
    if isolated:
        for key in list(env):
            if key.startswith("GIT_CONFIG_") or key in (
                "GIT_ATTR_SOURCE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
            ):
                env.pop(key, None)
        env.update({
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ATTR_NOSYSTEM": "1", "GIT_NO_LAZY_FETCH": "1", "LC_ALL": "C",
        })
    command = [
        "git", "--no-pager", "--no-replace-objects", "-C", str(repo),
        "-c", "core.quotepath=false", "-c", "core.fsmonitor=false",
        *(["-c", "core.attributesFile=" + os.devnull] if isolated else []),
        *args,
    ]
    result = subprocess.run(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env, timeout=120, check=False,
    )
    if result.returncode not in allowed:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise ReviewError(f"Git {args[0]} failed ({result.returncode}): {detail}")
    return result


@contextmanager
def diff_repository(root):
    """Read shared objects without local config, attributes, index or worktree.

    A bare view with an unborn HEAD has no committed attribute source either.
    Git retains its native binary detection; --text would expose binary bytes.
    """
    objects_raw = git(root, "rev-parse", "--git-path", "objects").stdout.decode("utf-8").strip()
    objects = Path(objects_raw)
    objects = (objects if objects.is_absolute() else root / objects).resolve(strict=True)
    object_format = git(root, "rev-parse", "--show-object-format").stdout.decode("ascii").strip()
    with tempfile.TemporaryDirectory(prefix="opengauss-review-git-") as temporary:
        view = Path(temporary).resolve()
        git(view, "init", "--bare", "--template=", "--object-format=" + object_format, isolated=True)
        # Git accepts C-quoted alternate paths, including spaces and newlines.
        (view / "objects/info/alternates").write_text(
            json.dumps(objects.as_posix(), ensure_ascii=False) + "\n", encoding="utf-8")
        yield view


def commit(repo, ref):
    if not ref or ref.startswith("-"):
        raise ReviewError("A revision must be a non-empty ref or commit, not an option.")
    return git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").stdout.decode("ascii").strip()


def parse_changes(raw):
    """Parse --name-status -z, including rename/copy records and odd filenames."""
    fields = raw.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    records = []
    cursor = 0
    while cursor < len(fields):
        status = fields[cursor].decode("ascii")
        cursor += 1
        count = 2 if status.startswith(("R", "C")) else 1
        paths = fields[cursor:cursor + count]
        if len(paths) != count:
            raise ReviewError("Incomplete Git name-status record.")
        cursor += count
        decoded = [p.decode("utf-8", errors="surrogateescape") for p in paths]
        row = {"status": status, "path": decoded[-1]}
        if count == 2:
            row["old_path"] = decoded[0]
        records.append(row)
    return records


def write_json(path, value):
    # ASCII escapes also preserve non-UTF-8 Git filenames without losing bytes.
    path.write_text(json.dumps(value, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")


def collect(args):
    repo = Path(args.repo).expanduser().resolve(strict=True)
    root = Path(git(repo, "rev-parse", "--show-toplevel").stdout.decode("utf-8").strip()).resolve()
    target = commit(root, args.base)
    head = commit(root, args.head)
    shallow = git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == b"true"
    if args.comparison == "exact":
        diff_base = target
    else:
        bases = git(root, "merge-base", "--all", target, head, allowed=(0, 1)).stdout.decode("ascii").split()
        if not bases:
            hint = " Fetch the required history first (shallow repository)." if shallow else " Confirm related histories and the intended baseline."
            raise ReviewError("No merge-base." + hint)
        if len(bases) != 1:
            raise ReviewError("Multiple merge-bases; use the platform baseline with --comparison exact.")
        diff_base = bases[0]

    warnings = []
    diagnostics = []
    options = ["--no-ext-diff", "--no-textconv", "--no-color", "--ignore-submodules=none",
               "--submodule=short", "--find-renames=50%"]
    with diff_repository(root) as view:
        def diff(*formats, allowed=(0,)):
            result = git(view, "diff", *options, *formats, diff_base, head, "--",
                         allowed=allowed, isolated=True)
            if result.stderr:
                detail = result.stderr.decode("utf-8", errors="replace").strip()
                # --check uses exit 2 for whitespace findings, not every error.
                if any(line.startswith(("fatal:", "error:")) for line in detail.splitlines()):
                    raise ReviewError("Git diff failed: " + detail)
                diagnostics.append({"options": list(formats), "exit_code": result.returncode,
                                    "stderr": detail})
                warning = "Git diff diagnostic: " + detail
                if warning not in warnings:
                    warnings.append(warning)
            return result

        names = diff("--name-status", "-z").stdout
        files = parse_changes(names)
        if not files:
            raise ReviewError("Empty comparison. This is not a clean-review verdict; for an already merged PR, verify its historical range and use --comparison exact.")
        patch = diff("--full-index", "--unified=5").stdout
        summary = diff("--stat=120").stdout
        check = diff("--check", allowed=(0, 2))
    commits = git(root, "log", "--no-show-signature", "--format=commit %H%nparents %P%nsubject %s%n%b", f"{diff_base}..{head}", "--").stdout
    dirty = bool(git(root, "status", "--porcelain=v1", "-z", "--untracked-files=normal").stdout)

    common_raw = git(root, "rev-parse", "--git-common-dir").stdout.decode("utf-8").strip()
    common = Path(common_raw)
    common = (common if common.is_absolute() else root / common).resolve()
    git_dir = Path(git(root, "rev-parse", "--absolute-git-dir").stdout.decode("utf-8").strip()).resolve()
    output = Path(args.out).expanduser().resolve() if args.out else Path(tempfile.gettempdir()).resolve() / ("opengauss-pr-review-" + uuid.uuid4().hex)
    for protected in (root, common, git_dir):
        if output == protected or output.is_relative_to(protected):
            raise ReviewError("Output must be outside the repository, Git directory and common Git directory.")
    if output.exists():
        raise ReviewError("Output directory already exists; choose a new directory to avoid overwriting evidence.")
    if not output.parent.is_dir():
        raise ReviewError("Output parent directory must already exist.")

    if dirty:
        warnings.append("Working-tree, staged and untracked changes are excluded from this committed comparison.")
    if shallow:
        warnings.append("Repository is shallow; comparison resolved, but older history may be unavailable.")
    if args.comparison == "exact":
        warnings.append("Exact endpoint comparison; caller is responsible for choosing the correct historical range.")
    context = {
        "schema_version": 1,
        "collected_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "repo_root": str(root),
        "comparison": args.comparison,
        "target_ref": args.base,
        "head_ref": args.head,
        "target_sha": target,
        "diff_base_sha": diff_base,
        "head_sha": head,
        "changed_file_count": len(files),
        "patch_bytes": len(patch),
        "working_tree_changes_excluded": dirty,
        "shallow_repository": shallow,
        "diff_check_exit_code": check.returncode,
        "diff_policy": "Isolated bare Git view; all attributes and user diff config ignored; native binary detection; no textconv or external diff.",
        "git_diff_diagnostics": diagnostics,
        "warnings": warnings,
        "scope": "Committed Git objects only; no PR metadata, CI verification, builds or tests were fetched/executed.",
        "artifacts": ["files.json", "changes.patch", "diff-stat.txt", "commits.txt", "diff-check.txt"],
    }
    output.mkdir(mode=0o700)
    write_json(output / "context.json", context)
    write_json(output / "files.json", files)
    for name, content in (
        ("changes.patch", patch), ("diff-stat.txt", summary),
        ("commits.txt", commits), ("diff-check.txt", check.stdout),
    ):
        (output / name).write_bytes(content)
    return {
        "output_dir": str(output), "target_sha": target, "diff_base_sha": diff_base,
        "head_sha": head, "changed_files": len(files), "warnings": warnings,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="Local working repository (no fetch is performed)")
    parser.add_argument("--base", required=True, help="Verified PR target ref, or exact historical baseline")
    parser.add_argument("--head", default="HEAD", help="PR head ref/commit; default HEAD")
    parser.add_argument("--comparison", choices=("merge-base", "exact"), default="merge-base")
    parser.add_argument("--out", help="New output directory outside the repository; default a new OS temp directory")
    args = parser.parse_args()
    try:
        receipt = collect(args)
    except (ReviewError, OSError, subprocess.TimeoutExpired, UnicodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 2
    print(json.dumps(receipt, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
