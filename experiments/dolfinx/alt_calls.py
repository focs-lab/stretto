"""Whether each alternative Stretto reports stays within one exchange: for a finding that gives
receive r another send s, the exchange of a send is numbered by the collectives (and
communicator constructors) its rank issued on the send's communicator before it, and s is of
another exchange than r's observed message when the numbers differ. One row per run directory
that has a trace and a report, with the counts per receive site.
   python3 -I alt_calls.py WORK OUT.csv"""
import bisect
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

NAME = re.compile(r"^(?P<prog>.+)-np(?P<np>\d+)-(?P<run>\d+)$")


def main(work, out):
    commit = code_commit()
    rows = []
    for name in sorted(os.listdir(work)):
        m = NAME.match(name)
        d = os.path.join(work, name)
        if not m or not os.path.exists(os.path.join(d, "report.json")) \
                or not any(f.startswith("rank-") for f in os.listdir(d)):
            continue
        rep = json.load(open(os.path.join(d, "report.json")))
        alts = [f for f in rep["findings"] if f.get("recv") and f.get("send")]
        t = T.load(d)
        colls = collections.defaultdict(list)
        for c in t.colls:
            colls[(c.rank, c.comm)].append(c.idx)
        for v in colls.values():
            v.sort()

        def epoch(x):
            return bisect.bisect_left(colls.get((x.rank, x.comm), []), x.idx)

        per = collections.Counter()
        for f in alts:
            r = t.recvs.get(tuple(f["recv"]))
            s = t.sends.get(tuple(f["send"]))
            o = t.sends.get(t.observed.get(r.key)) if r is not None else None
            kind = "unknown" if r is None or s is None or o is None else ("same" if epoch(s) == epoch(o) else "cross")
            per[(f.get("site") or "-", kind)] += 1
        row = {**m.groupdict(), "alternatives": len(alts),
               "same": sum(n for (_, k), n in per.items() if k == "same"),
               "cross": sum(n for (_, k), n in per.items() if k == "cross"),
               "unknown": sum(n for (_, k), n in per.items() if k == "unknown"),
               "by_site": " ".join(f"{s}:{k}={n}" for (s, k), n in sorted(per.items())), "commit": commit}
        rows.append(row)
        print(name, row["alternatives"], row["same"], row["cross"], row["unknown"], flush=True)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["prog", "np", "run", "alternatives", "same", "cross", "unknown",
                                           "by_site", "commit"], lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
