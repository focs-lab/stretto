"""The code version an experiment row comes from, written into every CSV row so that a table can
be traced to the commit that produced it, and marked when the code that ran is not that commit.

The commit is found, in this order:
  1. STRETTO_COMMIT, which a driver sets from this module (python3 experiments/provenance.py), so
     that its rows and those of the scripts it starts agree;
  2. git, when the repository is a working tree git can read: HEAD, with "-dirty" when a file of
     the code differs from it;
  3. COMMIT, which a deployment writes into a copy without .git, checked against COMMIT.files,
     the code's files at that commit as `git ls-tree -r HEAD` lists them (blob hashes): "-dirty"
     when a file differs or is missing, "-unchecked" when there is no list to check against.
The code is every tracked file under CODE except the result tables, which a run writes.

A dirty commit names its difference (5 Dec 2026): "<commit>-dirty-<hash>", where <hash> is the
first 12 hex digits of the SHA-256 of the difference, kept beside the results as
experiments/results/dirty/<commit>-<hash>.diff: under git, `git diff HEAD` of the code and the
code's untracked files (each as a new file); in a deployed copy, each file of COMMIT.files whose
content differs, with its content (or "missing"). A row's commit then says exactly which code ran.

`python3 experiments/provenance.py` prints the commit; `--write` writes COMMIT and COMMIT.files
from git, as a deployment or artifact/reproduce.sh does before each step. Python 3.6 (the
experiment machine's host) runs this file too."""
import functools
import hashlib
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CODE = ["analysis", "tracer", "replay", "rerun", "experiments", "scripts", "idioms", "artifact"]
NOT_CODE = ["experiments/results", "experiments/generated"]   # what a run and tables.py write
MANIFEST = "COMMIT.files"


def _git(*args):
    p = subprocess.run(["git", "-C", ROOT, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, check=True)
    return p.stdout


def _pathspec():
    return ["--", *CODE, *[":(exclude)" + x for x in NOT_CODE]]


def blob_hash(path: str) -> str:
    """git's hash of a file's content (git hash-object)."""
    with open(path, "rb") as fh:
        data = fh.read()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def manifest_differs(root: str = None):
    """The files of COMMIT.files whose content in root differs from the listed blob (or that are
    missing); None if there is no COMMIT.files."""
    root = root or ROOT
    path = os.path.join(root, MANIFEST)
    if not os.path.exists(path):
        return None
    out = []
    with open(path) as fh:
        for line in fh:
            meta, sep, rel = line.rstrip("\n").partition("\t")
            parts = meta.split()
            if not sep or len(parts) < 3 or parts[1] != "blob":
                continue
            f = os.path.join(root, rel)
            if not os.path.isfile(f) or blob_hash(f) != parts[2]:
                out.append(rel)
    return out


@functools.lru_cache(maxsize=1)
def code_commit() -> str:
    env = os.environ.get("STRETTO_COMMIT")
    if env:
        return env
    try:
        head = _git("rev-parse", "--short", "HEAD").strip()
        dirty = _git("status", "--porcelain", *_pathspec()).strip()
        if not dirty:
            return head
        return head + "-dirty" + _keep_diff(head, _git_difference())
    except (OSError, subprocess.CalledProcessError):
        pass
    try:
        with open(os.path.join(ROOT, "COMMIT")) as fh:
            deployed = fh.read().strip()
    except OSError:
        deployed = ""
    if not deployed:
        return "unknown"
    differs = manifest_differs()
    if differs is None:
        return deployed + "-unchecked"
    if not differs:
        return deployed
    return deployed + "-dirty" + _keep_diff(deployed, _copy_difference(differs))


DIFFS = os.path.join("experiments", "results", "dirty")


def _git_difference() -> bytes:
    """`git diff HEAD` of the code, then each untracked file of the code as a new file."""
    out = subprocess.run(["git", "-C", ROOT, "diff", "--binary", "HEAD", *_pathspec()], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, check=True).stdout
    for rel in sorted(_git("ls-files", "--others", "--exclude-standard", *_pathspec()).splitlines()):
        with open(os.path.join(ROOT, rel), "rb") as fh:
            out += b"new file %s\n" % rel.encode() + fh.read() + b"\n"
    return out


def _copy_difference(differs) -> bytes:
    """Each differing file of a deployed copy with its content, or "missing"."""
    out = b""
    for rel in sorted(differs):
        f = os.path.join(ROOT, rel)
        if os.path.isfile(f):
            with open(f, "rb") as fh:
                out += b"changed file %s\n" % rel.encode() + fh.read() + b"\n"
        else:
            out += b"missing file %s\n" % rel.encode()
    return out


def _keep_diff(commit: str, diff: bytes) -> str:
    """'-<hash>' of the difference, written to DIFFS/<commit>-<hash>.diff unless it is there
    already; '' when it cannot be written (the row then says only -dirty)."""
    h = hashlib.sha256(diff).hexdigest()[:12]
    path = os.path.join(ROOT, DIFFS, "%s-%s.diff" % (commit, h))
    try:
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "wb") as fh:
                fh.write(diff)
            os.replace(path + ".tmp", path)
    except OSError:
        return ""
    return "-" + h


def write_commit(root: str = None) -> str:
    """COMMIT and COMMIT.files from git's HEAD, for a copy that has no .git; the commit."""
    root = root or ROOT
    head = _git("rev-parse", "--short", "HEAD").strip()
    # ls-tree takes no exclude pathspec: the results are left out here
    listing = "".join(line + "\n" for line in _git("ls-tree", "-r", "HEAD", "--", *CODE).splitlines()
                      if not any(line.partition("\t")[2].startswith(x + "/") for x in NOT_CODE))
    with open(os.path.join(root, "COMMIT"), "w") as fh:
        fh.write(head + "\n")
    with open(os.path.join(root, MANIFEST), "w") as fh:
        fh.write(listing)
    return head


def audit(root: str = None):
    """[(path, rows, rows whose commit is empty, unknown, unset or dirty, the commits of those rows)]
    of every table under experiments/ that has a commit column (commit, code_commit or
    analysis_commit, the first of them), the tables with such rows only."""
    import collections
    import csv
    import glob
    csv.field_size_limit(1 << 30)
    root = root or ROOT
    out = []
    for p in sorted(glob.glob(os.path.join(root, "experiments", "**", "*.csv"), recursive=True)):
        with open(p, newline="", errors="replace") as fh:
            r = csv.reader(fh)
            head = next(r, None) or []
            col = next((head.index(c) for c in ("commit", "code_commit", "analysis_commit") if c in head), None)
            if col is None:
                continue
            n, bad = 0, collections.Counter()
            for row in r:
                n += 1
                v = row[col] if col < len(row) else ""
                if v in ("", "unknown", "unset") or "-dirty" in v or v.endswith("-unchecked"):
                    bad[v or "(empty)"] += 1
        if bad:
            out.append((os.path.relpath(p, root), n, sum(bad.values()), ";".join("%s=%d" % kv for kv in bad.most_common())))
    return out


if __name__ == "__main__":
    if "--audit" in sys.argv[1:]:
        for path, n, k, which in audit():
            print("%s\t%d\t%d\t%s" % (path, n, k, which))
        sys.exit(0)
    if "--write" in sys.argv[1:]:
        write_commit()
    print(code_commit())
