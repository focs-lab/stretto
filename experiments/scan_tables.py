"""Tables of a blind scan's work directory (experiments/{hypre-suite,superlu-suite,parhip,...}/
scan.sh): every directory under WORK with a report.rc is a traced run. One row per run
(PREFIX-runs.csv: the run's name, ranks, exit status, trace size, the report's status, its
findings by class and level, and the commit) and one row per run, call site, class and tag
(PREFIX-sites.csv). A site is named by `stretto sites` (sites.txt), or, for the objects given
with --obj NAME=PATH, by addr2line -i on PATH: the innermost frame of the inline chain whose file
does not match --skip (thin MPI wrappers a link-time optimisation inlined into their callers).
   python3 -I scan_tables.py WORK PREFIX [--obj ij=/h/build/.../ij ...] [--skip REGEX]"""
import argparse
import collections
import csv
import functools
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from provenance import code_commit  # noqa: E402

TAG = re.compile(r"tag=(-?\d+|ANY)")
LABEL = re.compile(r"^(?P<obj>\S+)\+0x(?P<off>[0-9a-f]+)\s+\d+ records\s+(?P<loc>.*)$")


def read(d, f):
    p = os.path.join(d, f)
    return open(p, errors="replace").read().strip() if os.path.exists(p) else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("prefix")
    ap.add_argument("--obj", action="append", default=[], help="NAME=PATH of a traced object")
    ap.add_argument("--skip", default=r"mpistubs\.c|/memory\.c", help="files of frames to skip")
    ap.add_argument("--no-tags", action="store_true", help="one row per site and class, the tags left out "
                    "(a program whose every exchange takes a fresh tag)")
    a = ap.parse_args()
    objs = dict(o.split("=", 1) for o in a.obj)
    skip = re.compile(a.skip)
    commit = code_commit()

    @functools.lru_cache(maxsize=None)
    def resolve(obj, off):
        # the address twice, the second answer kept: binutils 2.42's addr2line answers ":?" to
        # the first query of a link-time-optimised object, and the right chain afterwards
        pc = hex(off - 1)
        out = subprocess.run(["addr2line", "-a", "-i", "-f", "-C", "-e", objs[obj], pc, pc],
                             capture_output=True, text=True).stdout.split("\n")
        marks = [i for i, line in enumerate(out) if line.startswith("0x")]
        out = out[marks[-1] + 1:] if marks else []
        frames = [(out[i], out[i + 1].split(" (")[0]) for i in range(0, len(out) - 1, 2)]
        for fn, loc in frames:
            if not skip.search(loc) and not loc.startswith("??"):
                return f"{fn} at {loc}"
        return f"{frames[0][0]} at {frames[0][1]}" if frames else ""

    runs, sites = [], []
    for root, dirs, files in os.walk(a.work):
        dirs.sort()
        if "report.rc" not in files:
            continue
        name = os.path.relpath(root, a.work)
        names = {}
        for line in read(root, "sites.txt").splitlines():
            m = LABEL.match(line.strip())
            if m:
                key = f"{m['obj']}+0x{m['off']}"
                names[key] = resolve(m["obj"], int(m["off"], 16)) if m["obj"] in objs else m["loc"]
        rc = read(root, "report.rc")
        row = {"run": name, "np": read(root, "np"), "rc": read(root, "rc"),
               "trace_mb": read(root, "trace.mb"), "report_rc": rc, "status": "", "summary": "",
               "findings": "", "alternatives": 0, "buffering": "", "commit": commit}
        rep = None
        if rc not in ("none", "size", "killed") and read(root, "report.json"):
            try:
                rep = json.loads(read(root, "report.json"))
            except ValueError:
                row["status"] = "unreadable"
        if rep is not None:
            row["status"] = rep.get("status", "")
            row["summary"] = rep.get("summary", "")
            fs = rep.get("findings", [])
            by = collections.Counter(f"{f['cls']}@{f['level']}" for f in fs)
            row["findings"] = " ".join(f"{k}={n}" for k, n in sorted(by.items()))
            row["alternatives"] = sum(1 for f in fs if f.get("send") and (f.get("recv") or f.get("probe")))
            row["buffering"] = " ".join(sorted({f.get("B", "") for f in fs if f["cls"] == "2-buffering"}))
            # the tags in the finding's title (its receive's or probe's, then the message's), which
            # name the message kind where the site does not (a Fortran program's calls all
            # return into the MPI library's Fortran bindings)
            per = collections.Counter((f.get("site") or "-", f["cls"], f["level"],
                                       "-" if a.no_tags else
                                       "/".join(TAG.findall(f.get("title", ""))[:2]) or "-") for f in fs)
            for (site, cls, level, tag), n in sorted(per.items()):
                sites.append({"run": name, "site": site, "where": names.get(site, ""), "cls": cls,
                              "level": level, "tag": tag, "count": n, "commit": commit})
        runs.append(row)
    with open(a.prefix + "-runs.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(runs[0]) if runs else ["run"], lineterminator="\n")
        w.writeheader()
        w.writerows(runs)
    with open(a.prefix + "-sites.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["run", "site", "where", "cls", "level", "tag", "count", "commit"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(sites)
    print(f"{len(runs)} runs, {len(sites)} site rows")


if __name__ == "__main__":
    main()
