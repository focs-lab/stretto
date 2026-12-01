"""The records of each observed 2-buffering cycle of a Zoltan scan (scan.sh), named by their call
sites: the finding's detail gives the cycle as rank#record nodes; each record is named by the
site `stretto sites` prints for it. One row per call with such a finding.
   python3 -I cycles.py WORK OUT.csv"""
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
from provenance import code_commit  # noqa: E402
from stretto import trace as T  # noqa: E402

NODE = re.compile(r"r(\d+)#(\d+)([ic])")


def main(work, out):
    commit = code_commit()
    rows = []
    for run in sorted(os.listdir(work)):
        calls = os.path.join(work, run, "calls")
        if not os.path.isdir(calls):
            continue
        for c in sorted(os.listdir(calls), key=lambda x: int(x) if x.isdigit() else 0):
            d = os.path.join(calls, c)
            try:
                rep = json.load(open(os.path.join(d, "report.json")))
            except (OSError, ValueError):
                continue
            cyc = [f for f in rep["findings"] if f["cls"] == "2-buffering" and f["level"] == "observed"]
            if not cyc:
                continue
            where = {}
            for line in open(os.path.join(d, "sites.txt")) if os.path.exists(os.path.join(d, "sites.txt")) else ():
                p = line.split(None, 3)
                if len(p) >= 3 and p[2] == "records":
                    where[p[0]] = re.sub(r"\S*/zoltan-src-[a-z]+/", "", p[3].strip() if len(p) > 3 else "")
            t = T.load(d) if any(f.startswith("rank-") for f in os.listdir(d)) else None
            inp = open(os.path.join(d, "cmd")).read().split()[-1]
            for f in cyc:
                nodes = NODE.findall(" ".join(f.get("detail", [])))
                named = []
                for r, i, k in nodes:
                    r, i = int(r), int(i)
                    op = t.ranks[r][i].op if t is not None and i < len(t.ranks[r]) else "?"
                    lab = t.site_label(r, i) if t is not None else None
                    named.append(f"r{r}#{i}{k} {op} {where.get(lab, lab or '-')}")
                rows.append({"run": run, "call": c, "input": inp, "title": f["title"], "B": f["B"],
                             "cycle": " -> ".join(named), "commit": commit})
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["run", "call", "input", "title", "B", "cycle", "commit"], lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print(len(rows), "cycles")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
