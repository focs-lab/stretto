"""Differential fuzzing of explore(reduce=True) against reduce=False on the observation of the
reduction theorem (docs/theory/explorer-reduction.tex): kind, matching, orphans, leaked, errors,
unknown, probe results as a set, marks as a multiset, the sends issued as a set and the
collective counts. Outcome.sig is patched so that explore() deduplicates by that observation.
usage: python3 analysis/tests/fuzz_explorer_reduction.py analysis <seed> <count> [max ops per rank]
(5 Dec 2026: this version, seeds 21-26 x 1000 at 6 ops; earlier revisions without forced receives,
seeds 1-6 x 250 at 5 ops on 2-3 ranks and 11-16 x 1500 at 7;
16 491 programs compared, no difference; 279 differ in Outcome.sig(), in the order of probes or marks)."""
import random
import sys

sys.path.insert(0, sys.argv[1])

from stretto import dsl, explore as E  # noqa: E402
from stretto.dsl import ANY, Abort, Coll, If, Lazy, Probe, Recv, Send, Test, Unknown, Wait, Waitany  # noqa: E402


def ext_sig(self):
    return (self.kind, self.matching, self.orphans, self.leaked, self.errors, self.unknown,
            frozenset(self.probes), tuple(sorted(self.marks)), frozenset(self.sent), self.ncoll)


raw_sig = E.Outcome.sig
MAXOPS = int(sys.argv[4]) if len(sys.argv) > 4 else 5
NAMES = ["barrier", "bcast", "reduce", "allreduce", "scan", "gather"]


def gen(rng, nranks):
    comms = {0: list(range(nranks)), 1: [0, 1]}
    prog = {}
    nprobes = {}
    for r in range(nranks):
        ops, live, metas, k = [], [], [], 0
        for k in range(rng.randint(1, MAXOPS)):
            kind = rng.choice(["send", "send", "isend", "recv", "irecv", "irecv", "coll", "icoll", "probe",
                               "test", "abort", "unknown", "lazy", "ifmeta"])
            comm = 1 if r in comms[1] and rng.random() < 0.25 else 0
            others = [x for x in comms[comm] if x != r] or [x for x in range(nranks) if x != r]
            if kind in ("send", "isend"):
                req = f"s{k}" if kind == "isend" else None
                ops.append(Send(rng.choice(others), rng.choice([1, 2]), rng.choice([4, 64]), comm, req=req,
                                mode=rng.choice(["std", "std", "ssend", "bsend"])))
                if req:
                    live.append(req)
            elif kind in ("recv", "irecv"):
                req = f"r{k}" if kind == "irecv" else None
                into = f"m{k}" if rng.random() < 0.5 else None
                ops.append(Recv(rng.choice(others + [ANY, ANY]), rng.choice([1, 2, ANY]), rng.choice([4, 64, 64]),
                                comm, req=req, into=into))
                if req:
                    live.append(req)
                if into:
                    metas.append(into)
            elif kind in ("coll", "icoll"):
                req = f"c{k}" if kind == "icoll" else None
                ops.append(Coll(rng.choice(NAMES), comm, req=req, root=rng.choice(comms[comm])))
                if req:
                    live.append(req)
            elif kind == "probe":
                into = f"p{k}" if rng.random() < 0.6 else None
                ops.append(Probe(rng.choice(others + [ANY]), rng.choice([1, 2, ANY]), 0, rng.random() < 0.3, into))
                nprobes[r] = nprobes.get(r, 0) + 1
                if into:
                    dst = rng.choice([x for x in range(nranks) if x != r])
                    ops.append(If(lambda e, v=into: e.get(v) is not None, (Send(dst, 3),), (Send(dst, 4),)))
            elif kind == "test" and live:
                ops.append(Test(rng.choice(live)))
            elif kind == "abort" and rng.random() < 0.3:
                ops.append(Abort("check"))
            elif kind == "unknown" and rng.random() < 0.3:
                ops.append(Unknown("open"))
            elif kind == "lazy" and metas:
                v = rng.choice(metas)
                dst = rng.choice([x for x in range(nranks) if x != r])
                ops.append(Lazy(("l", r, k), lambda e, v=v, dst=dst: (Send(dst, 3 if (v in e and e[v] is not None and e[v].src == 0) else 4),)))
            elif kind == "ifmeta" and metas:
                v = rng.choice(metas)
                dst = rng.choice([x for x in range(nranks) if x != r])
                ops.append(If(lambda e, v=v: v in e and e[v] is not None and e[v].tag == 1, (Send(dst, 3),), (Coll("barrier", 0),)))
            if live and rng.random() < 0.5:
                if len(live) >= 2 and rng.random() < 0.5:
                    ops.append(Waitany(tuple(live), into=f"i{k}"))
                    live.pop(rng.randrange(len(live)))
                    dst = rng.choice([x for x in range(nranks) if x != r])
                    ops.append(If(lambda e, v=f"i{k}": e.get(v) == 0, (Send(dst, 5),), (Send(dst, 6),)))
                else:
                    ops.append(Wait(live.pop(), rng.choice([None, None, f"w{r}"])))
        for name in live:
            ops.append(Wait(name, rng.choice([None, f"w{r}"])))
        prog[r] = ops
    # force a probe now and then (its key is (rank, ordinal)); sends are guessed by key
    fp = {}
    for r, n in nprobes.items():
        for j in range(n):
            if rng.random() < 0.4:
                fp[(r, j)] = None if rng.random() < 0.5 else (rng.choice([x for x in range(nranks) if x != r]), 0)
    return prog, comms, fp


def main():
    root, seed, count = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    rng = random.Random(seed)
    stats = {"compared": 0, "cap": 0, "ext_diff": 0, "raw_diff": 0, "error": 0}
    for it in range(count):
        prog, comms, fp = gen(rng, rng.choice([2, 3, 3, 4]))
        B = rng.choice([0, 64, None])
        force = {(rng.randrange(2), 0): (rng.randrange(2, 3), 0)} if rng.random() < 0.5 else {}
        try:
            for B_ in (B,):
                E.Outcome.sig = ext_sig
                a = E.explore(prog, B_, comms=comms, force=force, force_probes=fp, max_states=150_000)
                b = E.explore(prog, B_, comms=comms, force=force, force_probes=fp, reduce=False, max_states=150_000)
                E.Outcome.sig = raw_sig
                ra = E.explore(prog, B_, comms=comms, force=force, force_probes=fp, max_states=150_000)
                rb = E.explore(prog, B_, comms=comms, force=force, force_probes=fp, reduce=False, max_states=150_000)
        except E.StateCapReached:
            stats["cap"] += 1
            E.Outcome.sig = raw_sig
            continue
        except E.ExploreError:
            stats["error"] += 1
            E.Outcome.sig = raw_sig
            continue
        stats["compared"] += 1
        A = {ext_sig(o) for o in a.outcomes}
        Bset = {ext_sig(o) for o in b.outcomes}
        if A != Bset:
            stats["ext_diff"] += 1
            print("EXT DIFF", it, B, fp, prog, "\n only reduced:", A - Bset, "\n only unreduced:", Bset - A, flush=True)
        if ra.sigs() != rb.sigs():
            stats["raw_diff"] += 1
    print(seed, stats, flush=True)


if __name__ == "__main__":
    main()
