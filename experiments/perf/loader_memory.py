#!/usr/bin/env python3
"""Where the trace loader's memory goes (stretto.trace.load), on one trace directory: the
resident set after each stage of load() (the parsed records of every rank, the folded and
split records, the built trace), its peak, and what the loaded trace holds, by kind of object
(sizes by sys.getsizeof, the containers' own and their keys and values that are not shared).

  python3 experiments/perf/loader_memory.py <trace dir> [--json FILE]

Run with the analysis on PYTHONPATH. Prints one line per stage and one per kind of object."""
import argparse
import gc
import json
import os
import sys
import time
from collections import defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "analysis"))
from stretto import trace as T  # noqa: E402


def rss():
    """(resident, peak resident) in MB, from /proc/self/status."""
    out = {}
    with open("/proc/self/status") as fh:
        for line in fh:
            k, _, v = line.partition(":")
            if k in ("VmRSS", "VmHWM"):
                out[k] = int(v.split()[0]) / 1024
    return out["VmRSS"], out["VmHWM"]


def deep(x, seen) -> int:
    """Bytes of x and of what it holds that nothing counted before holds (seen: ids)."""
    if id(x) in seen or x is None or isinstance(x, (bool, int)) and -5 <= x <= 256:
        return 0
    seen.add(id(x))
    n = sys.getsizeof(x)
    if isinstance(x, dict):
        for k, v in x.items():
            n += deep(k, seen) + deep(v, seen)
    elif isinstance(x, (list, tuple, set, frozenset)):
        for v in x:
            n += deep(v, seen)
    elif hasattr(x, "__slots__"):
        for s in x.__slots__:
            n += deep(getattr(x, s, None), seen)
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tracedir")
    ap.add_argument("--json", help="also write the numbers here")
    a = ap.parse_args()
    stages = []

    def stage(name):
        gc.collect()
        r, p = rss()
        stages.append((name, round(r), round(p), round(time.perf_counter() - t0, 1)))
        print(f"{name:<34} rss {r:9.0f} MB  peak {p:9.0f} MB  {stages[-1][3]:8.1f} s", flush=True)

    t0 = time.perf_counter()
    stage("start")
    t = T.load(a.tracedir)
    stage("loaded (stretto.trace.load)")
    nrec = sum(len(v) for v in t.ranks.values())
    seen = set()
    kinds = defaultdict(lambda: [0, 0])
    for rank, recs in t.ranks.items():
        seen.add(id(recs))
        kinds["record lists"][0] += 1
        kinds["record lists"][1] += sys.getsizeof(recs)
        for rec in recs:
            seen.add(id(rec))
            kinds["Rec"][0] += 1
            kinds["Rec"][1] += sys.getsizeof(rec) + deep(rec.op, seen)
            if rec.raw is not None:
                k = f"Rec.raw ({rec.op})"
                kinds[k][0] += 1
                kinds[k][1] += deep(rec.raw, seen)
    for name in ("sends", "recvs", "probes"):
        d = getattr(t, name)
        kinds[f"Trace.{name} (dict and keys)"][0] += len(d)
        kinds[f"Trace.{name} (dict and keys)"][1] += sys.getsizeof(d) + sum(deep(k, seen) for k in d)
        for v in d.values():
            kinds[type(v).__name__][0] += 1
            kinds[type(v).__name__][1] += deep(v, seen)
    kinds["Coll"][0] += len(t.colls)
    kinds["Coll"][1] += sum(deep(c, seen) for c in t.colls)
    kinds["Trace.observed"][0] += len(t.observed)
    kinds["Trace.observed"][1] += deep(t.observed, seen)
    rest = 0
    for k, v in vars(t).items():
        if k not in ("ranks", "sends", "recvs", "probes", "colls", "observed"):
            rest += deep(v, seen)
    kinds["the rest of Trace"][1] += rest
    total = sum(v[1] for v in kinds.values())
    print(f"records {nrec}, objects counted {total / 1e6:.0f} MB, {total / max(nrec, 1):.0f} bytes per record")
    for k, (n, b) in sorted(kinds.items(), key=lambda x: -x[1][1]):
        print(f"  {k:<36} {n:>10} {b / 1e6:10.1f} MB {b / max(nrec, 1):8.0f} B/record")
    if a.json:
        with open(a.json, "w") as fh:
            json.dump({"tracedir": a.tracedir, "records": nrec, "stages": stages,
                       "kinds": {k: v for k, v in kinds.items()}}, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
