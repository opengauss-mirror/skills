#!/usr/bin/env python3
"""Behavioral tests with tiny disposable Git repositories; no network.

Fixtures are left in the OS temporary directory so failures can be inspected.
"""

import hashlib
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


SCRIPT = Path(__file__).with_name("collect_context.py")
sys.dont_write_bytecode = True
SPEC = importlib.util.spec_from_file_location("collector", SCRIPT)
COLLECTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COLLECTOR)


class CollectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sandbox = Path(tempfile.mkdtemp(prefix="opengauss-review-tests-")).resolve()
        print("Fixture directory: " + str(cls.sandbox), flush=True)

    def setUp(self):
        self.case = self.sandbox / self._testMethodName
        self.case.mkdir()
        self.repo = self.case / "repo with spaces"
        self.repo.mkdir()
        self.env = os.environ.copy()
        self.env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "LC_ALL": "C"})
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
            self.env.pop(key, None)
        self.g("init", "--template=", "--initial-branch=main")
        self.g("config", "user.name", "Review fixture")
        self.g("config", "user.email", "review-fixture@example.invalid")
        self.g("config", "core.autocrlf", "false")
        (self.repo / "a.txt").write_text("base\n", encoding="utf-8")
        self.save("baseline")
        self.initial = self.g("rev-parse", "HEAD").strip()

    def g(self, *args):
        result = subprocess.run(["git", "-C", str(self.repo), *args], env=self.env,
                                capture_output=True, check=True)
        return result.stdout.decode("utf-8")

    def save(self, message):
        self.g("add", "--all")
        self.g("commit", "-m", message)

    def change(self):
        (self.repo / "a.txt").write_text("feature\n", encoding="utf-8")
        self.save("feature change")

    def run_collect(self, *args, out=None, repo=None, success=True):
        target = out or (self.case / ("report-" + str(len(list(self.case.glob("report-*"))))))
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--repo", str(repo or self.repo),
             "--out", str(target), *args], env=self.env, capture_output=True,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8"))
            return json.loads(result.stdout), target
        self.assertNotEqual(result.returncode, 0)
        return json.loads(result.stderr), target

    def test_divergence_and_dirty_tree_are_not_mixed(self):
        self.g("checkout", "-b", "feature")
        self.change()
        feature = self.g("rev-parse", "HEAD").strip()
        self.g("checkout", "main")
        (self.repo / "target-only.txt").write_text("upstream change\n")
        self.save("target advances")
        target = self.g("rev-parse", "HEAD").strip()
        self.g("checkout", "feature")
        (self.repo / "a.txt").write_text("staged local\n")
        self.g("add", "a.txt")
        (self.repo / "a.txt").write_text("unstaged local\n")
        (self.repo / "untracked.txt").write_text("local\n")
        before = self.g("status", "--porcelain=v1", "-z")
        index_before = hashlib.sha256((self.repo / ".git/index").read_bytes()).hexdigest()
        receipt, output = self.run_collect("--base", "main", "--head", "feature")
        self.assertEqual(receipt["target_sha"], target)
        self.assertEqual(receipt["head_sha"], feature)
        self.assertEqual(receipt["diff_base_sha"], self.initial)
        self.assertEqual(json.loads((output / "files.json").read_text()), [{"status": "M", "path": "a.txt"}])
        patch = (output / "changes.patch").read_text()
        self.assertIn("+feature", patch)
        self.assertNotIn("local", patch)
        self.assertEqual(before, self.g("status", "--porcelain=v1", "-z"))
        self.assertEqual(index_before, hashlib.sha256((self.repo / ".git/index").read_bytes()).hexdigest())
        self.assertEqual(self.g("rev-parse", "HEAD").strip(), feature)

    def test_unicode_rename_binary_and_deletion(self):
        (self.repo / "原文件 name.txt").write_text("unchanged rename content\n", encoding="utf-8")
        (self.repo / "binary.dat").write_bytes(b"\x00before\xff")
        self.save("add source files")
        base = self.g("rev-parse", "HEAD").strip()
        self.g("mv", "原文件 name.txt", "重命名 name.txt")
        (self.repo / "binary.dat").write_bytes(b"\x00after\xff")
        (self.repo / "a.txt").unlink()
        self.save("rename and binary")
        _, output = self.run_collect("--base", base)
        files = json.loads((output / "files.json").read_text())
        self.assertIn({"status": "R100", "old_path": "原文件 name.txt", "path": "重命名 name.txt"}, files)
        self.assertIn({"status": "D", "path": "a.txt"}, files)
        self.assertIn(b"Binary files", (output / "changes.patch").read_bytes())

    def test_merged_pr_requires_historical_range(self):
        self.g("checkout", "-b", "feature")
        self.change()
        self.g("checkout", "main")
        self.g("merge", "--no-ff", "feature", "-m", "merge feature")
        error, output = self.run_collect("--base", "main", "--head", "feature", success=False)
        self.assertIn("Empty comparison", error["error"])
        self.assertFalse(output.exists())
        receipt, _ = self.run_collect("--comparison", "exact", "--base", "HEAD^1", "--head", "HEAD")
        self.assertEqual(receipt["diff_base_sha"], self.initial)
        self.assertEqual(receipt["changed_files"], 1)

    def test_bad_ref_does_not_write_report(self):
        self.change()
        _, output = self.run_collect("--base", "missing-ref", success=False)
        self.assertFalse(output.exists())

    def test_output_inside_repository_rejected(self):
        self.change()
        error, output = self.run_collect("--base", self.initial, out=self.repo / "review", success=False)
        self.assertIn("outside", error["error"])
        self.assertFalse(output.exists())

    def test_existing_evidence_is_not_overwritten(self):
        self.change()
        output = self.case / "evidence"
        output.mkdir()
        marker = output / "keep.txt"
        marker.write_text("existing evidence")
        error, _ = self.run_collect("--base", self.initial, out=output, success=False)
        self.assertIn("already exists", error["error"])
        self.assertEqual(marker.read_text(), "existing evidence")

    def test_subdirectory_input_resolves_repository(self):
        self.change()
        subdirectory = self.repo / "subdir"
        subdirectory.mkdir()
        _, output = self.run_collect("--base", self.initial, repo=subdirectory)
        context = json.loads((output / "context.json").read_text())
        self.assertEqual(Path(context["repo_root"]), self.repo)

    def test_external_diff_and_textconv_are_not_executed(self):
        (self.repo / ".gitattributes").write_text("*.txt diff=unsafe\n")
        self.save("attributes")
        base = self.g("rev-parse", "HEAD").strip()
        self.change()
        self.g("config", "diff.external", "nonexistent-review-diff-command")
        self.g("config", "diff.unsafe.textconv", "nonexistent-review-textconv-command")
        self.run_collect("--base", base)

    def test_local_attributes_cannot_hide_text_changes(self):
        self.change()
        self.g("config", "diff.unsafe.binary", "true")
        external = self.case / "global-attributes"
        external.write_text("*.txt diff=unsafe\n")
        self.g("config", "core.attributesFile", str(external))
        for source in ("global", "worktree", "index", "info", "environment"):
            with self.subTest(source=source):
                if source == "worktree":
                    external.write_text("")
                    (self.repo / ".gitattributes").write_text("*.txt -diff\n")
                elif source == "index":
                    self.g("add", ".gitattributes")
                    (self.repo / ".gitattributes").unlink()
                elif source == "info":
                    self.g("reset", "HEAD", "--", ".gitattributes")
                    (self.repo / ".git/info").mkdir(exist_ok=True)
                    (self.repo / ".git/info/attributes").write_text("*.txt -diff\n")
                elif source == "environment":
                    (self.repo / ".git/info/attributes").write_text("")
                    external.write_text("*.txt diff=unsafe\n")
                    self.env.update({
                        "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "core.attributesFile",
                        "GIT_CONFIG_VALUE_0": str(external), "GIT_CONFIG_KEY_1": "diff.unsafe.binary",
                        "GIT_CONFIG_VALUE_1": "true", "GIT_ATTR_SOURCE": "HEAD",
                    })
                before = self.g("status", "--porcelain=v1", "-z")
                index_before = (self.repo / ".git/index").read_bytes()
                _, output = self.run_collect("--base", self.initial)
                patch = (output / "changes.patch").read_bytes()
                self.assertIn(b"-base", patch.splitlines())
                self.assertIn(b"+feature", patch.splitlines())
                self.assertEqual(before, self.g("status", "--porcelain=v1", "-z"))
                self.assertEqual(index_before, (self.repo / ".git/index").read_bytes())

    def test_committed_attributes_preserve_native_binary_detection(self):
        (self.repo / ".gitattributes").write_text("*.txt -diff\n*.dat diff\n")
        (self.repo / "binary.dat").write_bytes(b"\x00before\xff")
        self.save("attributes and binary")
        base = self.g("rev-parse", "HEAD").strip()
        (self.repo / "a.txt").write_text("feature\n")
        (self.repo / "binary.dat").write_bytes(b"\x00after\xff")
        self.save("text and binary change")
        _, output = self.run_collect("--base", base)
        patch = (output / "changes.patch").read_bytes()
        self.assertIn(b"-base", patch.splitlines())
        self.assertIn(b"+feature", patch.splitlines())
        self.assertIn(b"Binary files", patch)
        self.assertNotIn(b"\x00", patch)

    def test_rename_warnings_and_whitespace_findings_are_retained(self):
        for number in range(4):
            (self.repo / f"old-{number}.txt").write_text(
                "".join(f"file {number} line {line}\n" for line in range(30)))
        self.save("rename sources")
        base = self.g("rev-parse", "HEAD").strip()
        for number in range(4):
            self.g("mv", f"old-{number}.txt", f"new-{number}.txt")
            with (self.repo / f"new-{number}.txt").open("a") as handle:
                handle.write("changed line  \n")
        self.save("inexact renames with whitespace")
        self.g("config", "diff.renameLimit", "1")
        original_git = COLLECTOR.git

        def low_rename_limit(repo, *args, **kwargs):
            # Exercise real Git warnings even when the collector isolates local config.
            if args[0] == "diff":
                args = ("-c", "diff.renameLimit=1", *args)
            return original_git(repo, *args, **kwargs)

        output = self.case / "report-warnings"
        args = argparse.Namespace(repo=str(self.repo), base=base, head="HEAD",
                                  comparison="merge-base", out=str(output))
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(COLLECTOR, "git", side_effect=low_rename_limit):
            receipt = COLLECTOR.collect(args)
        self.assertTrue(any("rename detection was skipped" in w for w in receipt["warnings"]))
        context = json.loads((output / "context.json").read_text())
        self.assertEqual(context["diff_check_exit_code"], 2)
        self.assertTrue(any("--check" in d["options"] for d in context["git_diff_diagnostics"]))
        self.assertTrue(any("--name-status" in d["options"] for d in context["git_diff_diagnostics"]))
        self.assertIn("trailing whitespace", (output / "diff-check.txt").read_text())
        self.assertIn("changed line", (output / "changes.patch").read_text())

    def test_fatal_diff_check_error_does_not_write_report(self):
        self.change()
        original_run = subprocess.run

        def failed_check(command, **kwargs):
            if "--check" in command:
                return subprocess.CompletedProcess(command, 128, b"", b"fatal: fixture object read failure\n")
            return original_run(command, **kwargs)

        output = self.case / "report-failure"
        args = argparse.Namespace(repo=str(self.repo), base=self.initial, head="HEAD",
                                  comparison="merge-base", out=str(output))
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(COLLECTOR.subprocess, "run", side_effect=failed_check):
            with self.assertRaisesRegex(COLLECTOR.ReviewError, "fixture object read failure"):
                COLLECTOR.collect(args)
        self.assertFalse(output.exists())

    def test_sha256_linked_worktree_uses_shared_objects(self):
        self.repo = self.case / "sha256 repo"
        self.repo.mkdir()
        self.g("init", "--bare", "--template=", "--object-format=sha256")
        self.g("config", "user.name", "Review fixture")
        self.g("config", "user.email", "review-fixture@example.invalid")
        worktree = self.case / "linked worktree"
        self.g("worktree", "add", "--orphan", "-b", "feature", str(worktree))
        self.repo = worktree
        (self.repo / "a.txt").write_text("base\n")
        self.save("baseline")
        base = self.g("rev-parse", "HEAD").strip()
        self.change()
        before = self.g("status", "--porcelain=v1", "-z")
        receipt, output = self.run_collect("--base", base)
        self.assertEqual(len(receipt["head_sha"]), 64)
        self.assertEqual(receipt["changed_files"], 1)
        self.assertIn(b"+feature", (output / "changes.patch").read_bytes())
        self.assertEqual(before, self.g("status", "--porcelain=v1", "-z"))

    def test_multiple_merge_bases_are_not_guessed(self):
        tree = self.g("rev-parse", "HEAD^{tree}").strip()
        a = self.g("commit-tree", tree, "-p", self.initial, "-m", "a").strip()
        b = self.g("commit-tree", tree, "-p", self.initial, "-m", "b").strip()
        left = self.g("commit-tree", tree, "-p", a, "-p", b, "-m", "left").strip()
        right = self.g("commit-tree", tree, "-p", b, "-p", a, "-m", "right").strip()
        error, output = self.run_collect("--base", left, "--head", right, success=False)
        self.assertIn("Multiple merge-bases", error["error"])
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
