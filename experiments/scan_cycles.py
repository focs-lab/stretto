"""The records of each observed 2-buffering cycle in a blind scan's work directory (the scan.sh of
experiments/{hypre-suite,superlu-suite,parhip,lammps-suite,mumps}): the finding's detail gives
the cycle as rank#record nodes; each record is named by its operation, its peer, tag, size and
communicator, and the site `stretto sites` prints for it. One row per run and cycle, for the runs
whose trace was kept.
   python3 -I scan_cycles.py WORK OUT.csv"""
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "analysis"))
from provenance import code_commit  # noqa: E402
from stretto import trace as T  # noqa: E402

NODE = re.compile(r"r(\d+)#(\d+)([ic])")


def describe(t, by_idx, r, i):
    s, v = by_idx.get(("s", r, i)), by_idx.get(("r", r, i))
    if s is not None:
        return f"{'send' if s.blocking else 'isend'}({s.mode})->{s.dst} tag={s.tag} {s.count * s.tsize}B comm={s.comm}"
    if v is not None:
        return f"{'recv' if v.blocking else 'irecv'}<-{v.src} tag={v.tag} comm={v.comm}"
    return t.ranks[r][i].op if i < len(t.ranks[r]) else "?"


def main(work, out):
    commit = code_commit()
    rows = []
    for root, dirs, files in os.walk(work):
        dirs.sort()
        if "report.json" not in files or not any(f.startswith("rank-") for f in files):
            continue
        try:
            rep = json.load(open(os.path.join(root, "report.json")))
        except ValueError:
            continue
        cyc = [f for f in rep["findings"] if f["cls"] == "2-buffering" and f["level"] == "observed"]
        if not cyc:
            continue
        where = {}
        if "sites.txt" in files:
            for line in open(os.path.join(root, "sites.txt")):
                p = line.split(None, 3)
                if len(p) >= 3 and p[2] == "records":
                    where[p[0]] = re.sub(r"\S*/(src|build)/[^/ ]+/", "", p[3].strip() if len(p) > 3 else "")
        t = T.load(root)
        by_idx = {("s", x.rank, x.idx): x for x in t.sends.values()}
        by_idx.update({("r", x.rank, x.idx): x for x in t.recvs.values()})
        for f in cyc:
            named = []
            seen = set()
            for r, i, k in NODE.findall(" ".join(f.get("detail", []))):
                r, i = int(r), int(i)
                if (r, i) in seen:
                    continue
                seen.add((r, i))
                lab = t.site_label(r, i)
                named.append(f"r{r}#{i} {describe(t, by_idx, r, i)} @ {where.get(lab, lab or '-')}")
            rows.append({"run": os.path.relpath(root, work), "B": f["B"], "cycle": " | ".join(named),
                         "commit": commit})
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["run", "B", "cycle", "commit"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "cycles")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
