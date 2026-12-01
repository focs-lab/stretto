"""Tables of a scan (experiments/dolfinx/scan.sh, experiments/amrex/scan.sh,
experiments/legion/scan.sh): one row per traced run (-runs.csv: the program, ranks and run, its
exit status, the trace size, the report's status and findings by level and class) and one row
per run and call site with a finding (-sites.csv: the source line that `stretto sites` names,
and the counts).
   python3 -I scan_csv.py WORK PREFIX   (writes PREFIX-runs.csv and PREFIX-sites.csv)
A run directory is named <prog>-np<n>-<i>, or <prog>-np<n>-t<threads>-<i>."""
import collections
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from provenance import code_commit  # noqa: E402

root, prefix = sys.argv[1], sys.argv[2]
commit = code_commit()
NAME = re.compile(r"^(?P<prog>.+)-np(?P<np>\d+)(-t(?P<threads>\d+))?-(?P<run>\d+)$")


def read(d, f):
    p = os.path.join(d, f)
    return open(p).read().strip() if os.path.exists(p) else ""


def key(name):
    m = NAME.match(name)
    return (m["prog"], int(m["np"]), int(m["threads"] or 0), int(m["run"])) if m else (name, 0, 0, 0)


def where_of(d):
    where = {}
    for line in read(d, "sites.txt").splitlines():
        parts = line.split(None, 3)
        if len(parts) >= 3 and parts[2] == "records":
            where[parts[0]] = parts[3].strip() if len(parts) > 3 else ""
    return where


# a site is an object and an offset, so another run of the same program names it too (a run whose
# own `stretto sites` did not finish)
known = {}
for name in os.listdir(root):
    if os.path.isdir(os.path.join(root, name)):
        known.update({k: v for k, v in where_of(os.path.join(root, name)).items() if v})

runs, sites = [], []
for name in sorted(os.listdir(root), key=key):
    m = NAME.match(name)
    d = os.path.join(root, name)
    if not m or not os.path.isdir(d) or not os.path.exists(os.path.join(d, "rc")):
        continue
    g = {k: (v or "") for k, v in m.groupdict().items()}
    row = {**g, "rc": read(d, "rc"), "trace_mb": read(d, "trace.mb"), "commit": commit}
    rc = read(d, "report.rc")
    try:
        rep = json.load(open(os.path.join(d, "report.json")))
    except (OSError, ValueError):
        rep = None
    if rep is None:
        row["status"] = {"size": "not analysed (trace of %s MB)" % row["trace_mb"], "none": "no trace",
                         "killed": "run killed (trace above the limit)",
                         "time": "not analysed (time; the trace is kept)"}.get(rc, "no report (rc %s)" % rc)
        runs.append(row)
        continue
    f = rep["findings"]
    cls = collections.Counter(f"{x['level']}:{x['cls']}" for x in f)
    row.update(status=rep["status"].replace(",", "+"), summary=rep["summary"].replace(",", ";"), findings=len(f),
               analysis_commit=rep.get("analysis_commit", ""),
               classes=" ".join(f"{k}={v}" for k, v in sorted(cls.items())))
    runs.append(row)
    where = where_of(d)
    per = collections.defaultdict(collections.Counter)
    for x in f:
        per[x.get("site") or "-"][f"{x['level']}:{x['cls']}"] += 1
    for s, cnt in sorted(per.items()):
        loc = re.sub(r"\S*/(src|build)/[^/ ]+/", "", where.get(s) or known.get(s, ""))   # paths in the project's tree
        sites.append({**g, "site": s, "location": loc,
                      "counts": " ".join(f"{k}={v}" for k, v in sorted(cnt.items())), "commit": commit})

for fn, rows, cols in (("runs", runs, ["prog", "np", "threads", "run", "rc", "trace_mb", "status", "findings",
                                       "classes", "summary", "analysis_commit", "commit"]),
                       ("sites", sites, ["prog", "np", "threads", "run", "site", "location", "counts", "commit"])):
    with open(f"{prefix}-{fn}.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)
