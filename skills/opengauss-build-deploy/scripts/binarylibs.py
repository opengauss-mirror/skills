#!/usr/bin/env python3
"""Resolve GCC 10.3 binarylibs from the checked-out upstream README's master row."""
import argparse
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ARCH = {"aarch64": "arm", "x86_64": "x86_64"}
SUFFIX = {"20.03": "", "22.03": "2203_", "24.03": "2403_"}
HOST = "opengauss.obs.cn-south-1.myhuaweicloud.com"


class Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif self.row is not None and tag in ("th", "td"):
            self.cell = {"text": [], "urls": []}
            self.row.append(self.cell)
        elif self.cell is not None and tag == "a":
            self.cell["urls"].append(dict(attrs).get("href", ""))

    def handle_data(self, data):
        if self.cell is not None:
            self.cell["text"].append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = self.cell = None


def detect(path=Path("/etc/os-release")):
    fields = {}
    for line in path.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep: fields[key] = value.strip().strip("\"'")
    if fields.get("ID", "").lower() != "openeuler":
        raise ValueError("Automatic package selection currently supports openEuler. Pass a matching binarylibs directory.")
    version = fields.get("VERSION_ID", "")
    arch = platform.machine()
    if version not in SUFFIX or arch not in ARCH:
        raise ValueError("No verified master mapping for openEuler %s / %s. Pass a matching binarylibs directory." % (version, arch))
    return version, arch


def resolve(readme, version, arch):
    filename = "openGauss-third_party_binarylibs_openEuler_" + SUFFIX[version] + ARCH[arch] + ".tar.gz"
    parser = Rows()
    parser.feed(readme.read_text(encoding="utf-8"))
    urls = set()
    for row in parser.rows:
        cells = ["".join(c["text"]).strip().lower() for c in row]
        if "master" not in cells or "gcc10.3" not in cells:
            continue
        for c in row:
            for url in c["urls"]:
                p = urlsplit(url)
                if (p.scheme == "https" and p.netloc == HOST and not p.query and not p.fragment
                        and p.path == "/latest/binarylibs/gcc10.3/" + filename):
                    urls.add(url)
    if len(urls) != 1:
        raise ValueError("Matching official master package missing or ambiguous in this checkout's README; supply binarylibs explicitly.")
    return {"os": "openEuler", "version": version, "arch": arch, "series": "master",
            "filename": filename, "url": urls.pop(), "openeuler_major": version != "20.03"}


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""): h.update(block)
    return h.hexdigest()


def unpack(archive, dest):
    # Trusted publisher, unprivileged extraction into an empty, private staging tree.
    # Resolve links against the extraction root, including on Python 3.7 without data_filter.
    root = dest.resolve()
    def inside(p):
        try: p.resolve().relative_to(root)
        except ValueError: raise ValueError("Unsafe archive path or link: %s" % p)
    with tarfile.open(str(archive), "r:gz") as tf:
        for m in tf:
            p = root / m.name
            if os.path.isabs(m.name) or ".." in Path(m.name).parts:
                raise ValueError("Unsafe archive member")
            inside(p)
            if not (m.isdir() or m.isreg() or m.issym() or m.islnk()):
                raise ValueError("Unsupported archive member: "+m.name)
            if m.issym() or m.islnk():
                if os.path.isabs(m.linkname): raise ValueError("Absolute archive link")
                inside((p.parent if m.issym() else root)/m.linkname)
            m.mode &= 0o777
            tf.extract(m, path=str(root), set_attrs=False)
            if m.isreg() and not p.is_symlink(): p.chmod(m.mode & 0o755)
    choices=[d for d in [root]+list(root.iterdir()) if d.is_dir() and
             (d/"buildtools/gcc10.3/gcc/bin/gcc").is_file() and (d/"kernel/dependency").is_dir()]
    if len(choices)!=1: raise ValueError("Expected one binarylibs tree with GCC 10.3")
    return choices[0]


def download(info, cache, archive, expected):
    import fcntl
    if os.geteuid()==0: raise ValueError("Download/extract as the build user.")
    if expected and not re.fullmatch(r"[0-9a-fA-F]{64}",expected): raise ValueError("Invalid SHA-256")
    expected = expected.lower() if expected else None
    cache=cache.expanduser().resolve(); cache.mkdir(mode=0o700,parents=True,exist_ok=True)
    if cache.stat().st_uid!=os.getuid() or cache.stat().st_mode & 0o022: raise ValueError("Use an owned cache without group/world write permission.")
    url=info["url"]
    if archive:
        archive=archive.expanduser().resolve(strict=True)
        if archive.name!=info["filename"]: raise ValueError("Offline archive basename does not match the selected platform")
        actual=digest(archive)
        if expected and actual!=expected: raise ValueError("Offline archive SHA-256 mismatch")
        identity=actual
        etag=None; size=archive.stat().st_size
    else:
        with urlopen(Request(url,method="HEAD"),timeout=40) as r:
            if r.geturl()!=url: raise ValueError("Unexpected package redirect")
            etag=r.headers.get("ETag"); size=int(r.headers["Content-Length"])
        if not expected:
            try:
                with urlopen(url+".sha256",timeout=30) as r:
                    if r.geturl()!=url+".sha256": raise ValueError("Unexpected checksum redirect")
                    raw=r.read(4096).decode("ascii").strip().split()
                    if not raw or not re.fullmatch(r"[0-9a-fA-F]{64}",raw[0]): raise ValueError("Invalid publisher checksum")
                    expected=raw[0].lower()
            except HTTPError as ex:
                if ex.code not in (403,404): raise
        identity=expected or ((etag+str(size)) if etag else os.urandom(16).hex())
    key=hashlib.sha256((url+"|"+identity).encode()).hexdigest()[:32]
    tree=cache/key
    with (cache/(key+".lock")).open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        marker=tree/"manifest.json"
        if not marker.is_file():
            with tempfile.TemporaryDirectory(prefix="stage-",dir=str(cache)) as t:
                tmp=Path(t)
                if not archive:
                    archive=tmp/"download.tar.gz"
                    subprocess.run(["curl","--fail","--silent","--show-error","--retry","2","--connect-timeout","12","--max-time","900","--output",str(archive),url],check=True)
                    if archive.stat().st_size!=size: raise ValueError("Incomplete binarylibs download")
                    actual=digest(archive)
                if expected and actual!=expected: raise ValueError("Package SHA-256 mismatch")
                out=tmp/"payload";out.mkdir()
                lib=unpack(archive,out)
                m=dict(info,sha256=actual,bytes=size,etag=etag,checksum_verified=bool(expected),
                       binarylibs=str(lib.relative_to(out)))
                (out/"manifest.json").write_text(json.dumps(m,indent=2)+"\n")
                out.rename(tree)
        m=json.loads(marker.read_text())
        if m["url"]!=url or (expected and m["sha256"]!=expected): raise ValueError("Cache manifest mismatch")
        lib=tree/m["binarylibs"]
        if not (lib/"buildtools/gcc10.3/gcc/bin/gcc").is_file():raise ValueError("Incomplete cached tree")
        return lib,m


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["plan","fetch"])
    p.add_argument("--readme",type=Path,required=True,help="README.md in the selected master checkout")
    p.add_argument("--cache",type=Path,default=Path(os.environ.get("OG_BINARYLIBS_CACHE",Path.home()/".cache/opengauss-build-deploy")))
    p.add_argument("--archive",type=Path,default=os.environ.get("OG_BINARYLIBS_ARCHIVE"),help="pre-downloaded official archive")
    p.add_argument("--sha256",default=os.environ.get("OG_BINARYLIBS_SHA256"))
    p.add_argument("--record",type=Path,help="write selected platform and artifact metadata")
    a=p.parse_args()
    info=resolve(a.readme,*detect())
    if a.action=="plan":
        print(json.dumps(info,indent=2));return
    os.umask(0o077)
    path,m=download(info,a.cache,a.archive,a.sha256)
    if a.record:a.record.write_text(json.dumps(m,indent=2)+"\n")
    print(str(path))


if __name__=="__main__":
    try: main()
    except (KeyError,ValueError,OSError,tarfile.TarError,subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
