"""Tables of experiments/zoltan/scan.sh: one row per traced zdrive call (-runs.csv: the test
directory, the package, the input, the ranks, the harness's verdict for that input, the trace
size, the report's status and findings by level and class) and one row per call and call site
with a finding (-sites.csv: the source line `stretto sites` names, and the counts).
   python3 -I scan_csv.py WORK PREFIX   (writes PREFIX-runs.csv and PREFIX-sites.csv)"""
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
NAME = re.compile(r"^(?P<dir>.+)-(?P<pkg>Zoltan|ParMETIS)-(?P<run>\d+)$")
VERDICT = re.compile(r"^Test [^:]+:(?P<input>\S+) (?P<verdict>PASSED|FAILED.*)$")


def read(d, f):
    p = os.path.join(d, f)
    return open(p).read().strip() if os.path.exists(p) else ""


runs, sites = [], []
for name in sorted(os.listdir(root)):
    m = NAME.match(name)
    d = os.path.join(root, name)
    if not m or not os.path.isdir(os.path.join(d, "calls")):
        continue
    verdicts = {}
    for line in read(d, "log").splitlines():
        v = VERDICT.match(line.strip())
        if v:
            verdicts[v["input"]] = v["verdict"]
    calls = os.path.join(d, "calls")
    for c in sorted(os.listdir(calls), key=lambda x: int(x) if x.isdigit() else 0):
        cd = os.path.join(calls, c)
        cmd = read(cd, "cmd").split()
        if not cmd or "zdrive" not in " ".join(cmd):
            continue                                     # the harness's own probe of mpiexec (uptime)
        inp = cmd[-1]
        np_ = cmd[cmd.index("-n") + 1] if "-n" in cmd else ""
        row = {**m.groupdict(), "call": c, "input": inp.replace("zdrive.inp.", ""), "np": np_,
               "test": verdicts.get(inp.replace("zdrive.inp.", ""), ""), "rc": read(cd, "rc"),
               "trace_mb": read(cd, "trace.mb"), "commit": commit}
        rc = read(cd, "report.rc")
        try:
            rep = json.load(open(os.path.join(cd, "report.json")))
        except (OSError, ValueError):
            rep = None
        if rep is None:
            row["status"] = {"size": "not analysed (trace of %s MB)" % row["trace_mb"], "none": "no trace",
                             "killed": "call killed (trace above the limit)"}.get(rc, "no report (rc %s)" % rc)
            runs.append(row)
            continue
        f = rep["findings"]
        cls = collections.Counter(f"{x['level']}:{x['cls']}" for x in f)
        row.update(status=rep["status"].replace(",", "+"), summary=rep["summary"].replace(",", ";"), findings=len(f),
                   analysis_commit=rep.get("analysis_commit", ""),
                   classes=" ".join(f"{k}={v}" for k, v in sorted(cls.items())))
        runs.append(row)
        where = {}
        for line in read(cd, "sites.txt").splitlines():
            parts = line.split(None, 3)
            if len(parts) >= 3 and parts[2] == "records":
                where[parts[0]] = parts[3].strip() if len(parts) > 3 else ""
        per = collections.defaultdict(collections.Counter)
        for x in f:
            per[x.get("site") or "-"][f"{x['level']}:{x['cls']}"] += 1
        for s, cnt in sorted(per.items()):
            loc = re.sub(r"\S*/zoltan-src-[a-z]+/", "", where.get(s, ""))
            sites.append({**m.groupdict(), "call": c, "input": row["input"], "site": s, "location": loc,
                          "counts": " ".join(f"{k}={v}" for k, v in sorted(cnt.items())), "commit": commit})

for fn, rows, cols in (("runs", runs, ["dir", "pkg", "run", "call", "input", "np", "test", "rc", "trace_mb", "status",
                                       "findings", "classes", "summary", "analysis_commit", "commit"]),
                       ("sites", sites, ["dir", "pkg", "run", "call", "input", "site", "location", "counts", "commit"])):
    with open(f"{prefix}-{fn}.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)
