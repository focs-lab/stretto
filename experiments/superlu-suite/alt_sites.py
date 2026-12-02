"""For each receive alternative of a scan's runs (classes 1f, 1b), the call sites of the receive, of
the message it observed and of the message the alternative gives it, as `stretto sites` names
them; one row per run and triple of sites, with the count. A receive loop that takes a message
sent at a site of another phase stands out here even where the phases share their tags.
   python3 -I alt_sites.py WORK OUT.csv"""
import collections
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
        fs = [f for f in rep["findings"] if f["cls"] in ("1f", "1b") and f.get("recv") and f.get("send")]
        if not fs:
            continue
        where = {}
        for line in open(os.path.join(root, "sites.txt")) if "sites.txt" in files else ():
            p = line.split(None, 3)
            if len(p) >= 3 and p[2] == "records":
                loc = p[3].strip() if len(p) > 3 else ""
                where[p[0]] = re.sub(r"\S*/superlu_dist/", "", loc.split(" at ")[-1])
        t = T.load(root)

        def site(rank, idx):
            lab = t.site_label(rank, idx)
            return where.get(lab, lab or "-")

        per = collections.Counter()
        for f in fs:
            r = t.recvs.get(tuple(f["recv"]))
            s = t.sends.get(tuple(f["send"]))
            o = t.sends.get(t.observed.get(r.key)) if r is not None else None
            if r is None or s is None or o is None:
                per[("?", "?", "?", f["cls"])] += 1
                continue
            per[(site(r.rank, r.idx), site(o.rank, o.idx), site(s.rank, s.idx), f["cls"])] += 1
        for (rs, os_, ss, cls), n in sorted(per.items()):
            rows.append({"run": os.path.relpath(root, work), "recv_site": rs, "observed_send_site": os_,
                         "alt_send_site": ss, "cls": cls, "count": n, "commit": commit})
        print(os.path.relpath(root, work), len(fs), flush=True)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["run", "recv_site", "observed_send_site", "alt_send_site", "cls",
                                           "count", "commit"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
