"""The lead of docs/findings.md ("Not yet traced"): can a listener Irecv(ANY_SOURCE) of one NBX
call, cancelled after its Ibarrier, take a message of a later call? Stretto models a receive
whose cancel succeeded as withdrawn in every alternative, so it never predicts that steal (a
steal at a withdrawn receive is one in which the cancel fails). This script asks the trace
directly: for every withdrawn receive w (rank A), the sends s to A on w's communicator that w
accepts and that are not causally after w's MPI_Cancel in the run's happens-before
(stretto.hb.Clocks: program order, the observed messages, collectives by their shape), i.e.
the messages that could be in flight while w is still posted. Such a send is of a later call
when the receive that took it in the run is one of A's posted after w's cancel (the next
call's listener), and of w's call otherwise.

Two relations: 'creations sync' (as the analysis: communicator constructors and frees, of
unknown shape, synchronise their members), and 'creations free' (they order nothing, which the
standard allows: only data dependences synchronise). For the later-call sends, <mode>_sites counts
them by the call sites of w and s and the constructors and frees (comm_*) that s's rank called
between its own previous MPI_Ibarrier on the communicator (the end of its previous NBX call)
and s.

   python3 -I cancel_race.py WORK OUT.csv    (WORK: a scan directory of run directories)"""
import collections
import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
from provenance import code_commit  # noqa: E402
from stretto import trace as T  # noqa: E402
from stretto.hb import Clocks  # noqa: E402

NAME = re.compile(r"^(?P<prog>.+)-np(?P<np>\d+)-(?P<run>\d+)$")


def calls(t):
    """(rank, comm) -> sorted record indexes of its Ibarriers."""
    ib = {}
    for c in t.colls:
        if c.name == "ibarrier":
            ib.setdefault((c.rank, c.comm), []).append(c.idx)
    for v in ib.values():
        v.sort()
    return ib


def survey(t, clocks):
    same = cross = cands = 0
    pairs = []
    taken = {sk: rk for rk, sk in t.observed.items()}
    for w in t.withdrawn():
        a = w.cancel_at()
        node = (a[0], a[1], "i")
        for s in t.sends.values():
            if s.dst != w.proc or s.comm != w.comm or not w.accepts(s) or s.cancelled:
                continue
            r0 = t.recvs.get(taken.get(s.key))
            if r0 is not None and r0.rank == w.rank and r0.completed and r0.complete_at()[1] < w.idx:
                continue                       # taken before w was posted
            cands += 1
            if clocks.before(node, s):
                continue                       # issued after the cancel: w cannot take it
            if r0 is not None and r0.rank == w.rank and r0.idx > w.cancel_idx:
                cross += 1
                pairs.append((w.key, s.key, r0.key))
            else:
                same += 1
    return cands, same, cross, pairs


def main(work, out):
    commit = code_commit()
    rows = []
    for name in sorted(os.listdir(work)):
        m = NAME.match(name)
        d = os.path.join(work, name)
        if not m or not any(f.startswith("rank-") for f in os.listdir(d)):
            continue
        t = T.load(d)
        ib = calls(t)
        creations = [c for c in t.colls if c.name.startswith("comm_")]
        row = {**m.groupdict(), "withdrawn": len(t.withdrawn()), "commit": commit}
        for mode in ("sync", "free"):
            if mode == "free":
                t.colls = [c for c in t.colls if not c.name.startswith("comm_")]
            try:
                clocks = Clocks(t)
            except ValueError as e:
                row[f"{mode}_note"] = str(e)[:80]
                continue
            cands, same, cross, pairs = survey(t, clocks)
            where = collections.Counter()
            for wk, sk, rk in pairs:
                w, s = t.recvs[wk], t.sends[sk]
                # the constructors and frees the sender called since the end of its previous call
                lo = max([i for i in ib.get((s.rank, s.comm), ()) if i < s.idx], default=-1)
                between = sorted({c.name for c in creations if c.rank == s.rank and lo < c.idx < s.idx})
                where[(t.site_label(w.rank, w.idx), t.site_label(s.rank, s.idx), "+".join(between) or "none")] += 1
            row.update({f"{mode}_accepted": cands, f"{mode}_same_call": same, f"{mode}_later_call": cross,
                        f"{mode}_example": " ".join(f"w{w}<-s{s}(taken by r{r})" for w, s, r in pairs[:3]),
                        f"{mode}_sites": " ".join(f"{a}<-{b}[{c}]={n}" for (a, b, c), n in sorted(where.items()))})
        rows.append(row)
        print(name, {k: v for k, v in row.items() if k not in ("commit",)}, flush=True)
    cols = ["prog", "np", "run", "withdrawn"] + [f"{m}_{k}" for m in ("sync", "free")
                                                  for k in ("accepted", "same_call", "later_call", "sites", "example", "note")] + ["commit"]
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
