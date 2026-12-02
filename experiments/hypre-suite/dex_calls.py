"""Whether each probe alternative and flip at hypre_DataExchangeList's contact probes
(exchange_data.c:324, :413) pairs messages of one call: a call with rnum k probes contacts of tag
1000*k and ends, on each rank, when the rank has received the termination message of tag
1004*k from each of its tree neighbours (its children and, but at the root, its parent's
sweep, which comes last). So the call a record of rank r belongs to, among r's calls with that
rnum on that communicator, is the number of such termination receives r completed before the
record, divided by the number of r's tree neighbours (the distinct sources of those receives).
A finding is "same" when the probe, its observed message (for an alternative) and the proposed
message all belong to the same call, "cross" otherwise. One row per run directory that has a
trace and a report.
   python3 -I dex_calls.py WORK OUT.csv"""
import bisect
import collections
import csv
import json
import os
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
        rep = json.load(open(os.path.join(root, "report.json")))
        fs = [f for f in rep["findings"] if f.get("probe") and f.get("send")
              and f["cls"] in ("probe-alt", "probe-flip")]
        t = T.load(root)
        probes = {p.key: p for p in t.probes.values()}
        # termination receives per (rank, comm, k): their completion indices and their sources
        term = collections.defaultdict(list)
        srcs = collections.defaultdict(set)
        for v in t.recvs.values():
            if v.tag > 0 and v.tag % 1004 == 0 and v.complete_idx is not None and v.msrc is not None:
                term[(v.rank, v.comm, v.tag // 1004)].append(v.complete_idx)
                srcs[(v.rank, v.comm, v.tag // 1004)].add(v.msrc)
        for k in term:
            term[k].sort()

        def call(rank, comm, k, idx):
            key = (rank, comm, k)
            if not srcs.get(key):
                return None
            return bisect.bisect_left(term[key], idx) // len(srcs[key])

        per = collections.Counter()
        for f in fs:
            p = probes.get(tuple(f["probe"]))
            s = t.sends.get(tuple(f["send"]))
            if p is None or s is None or p.tag <= 0 or p.tag % 1000:
                per["unknown"] += 1
                continue
            k = p.tag // 1000
            cp = call(p.rank, p.comm, k, p.idx)
            cs = call(s.rank, s.comm, k, s.idx)
            co = None
            if f["cls"] == "probe-alt":
                o = t.sends.get(p.seen) if p.seen is not None else None
                co = call(o.rank, o.comm, k, o.idx) if o is not None else None
                if o is None:
                    per["unknown"] += 1
                    continue
            if cp is None or cs is None or (f["cls"] == "probe-alt" and co is None):
                per["unknown"] += 1
            elif cp == cs and (co is None or co == cp):
                per["same"] += 1
            else:
                per["cross"] += 1
        # the most calls of one rnum on one communicator (a cross-call steal needs two)
        calls = collections.Counter()
        for (rank, comm, k), v in term.items():
            calls[(comm, k)] = max(calls[(comm, k)], len(v) // len(srcs[(rank, comm, k)]))
        repeat = " ".join(f"{k}:{n}" for (c, k), n in sorted(calls.items()) if n > 1)
        rows.append({"run": os.path.relpath(root, work), "findings": len(fs), "same": per["same"],
                     "cross": per["cross"], "unknown": per["unknown"],
                     "max_calls": max(calls.values(), default=0), "repeated_rnums": repeat, "commit": commit})
        print(rows[-1]["run"], len(fs), per["same"], per["cross"], per["unknown"], repeat, flush=True)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["run", "findings", "same", "cross", "unknown", "max_calls",
                                           "repeated_rnums", "commit"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
