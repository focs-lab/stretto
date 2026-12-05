#!/usr/bin/env python3
"""Medians of experiments/results/perf/tracer.csv (tracer_overhead.sh), one line per program,
class and process count, as a Markdown table:

  wall ratio      the launcher's wall time traced / plain, base and new tracer (it includes about
                  4.3 s of the launcher's start-up)
  bench ratio     the benchmark's own timer traced / plain (NPB: "Time in seconds", printed in
                  hundredths, so only where the plain run's is at least MIN_BENCH s; OSU: the
                  latency at 8 bytes)
  us/call         the tracer's cost per MPI call on a rank: OSU (latency_traced - latency_plain)
                  / 2, the two calls (a send and a receive) on the critical path of one latency;
                  NPB (bench_traced - bench_plain) / calls per rank, a call being a record that is
                  not a begin, only where a rank makes at least MIN_CALLS calls in at least
                  MIN_BENCH s (below that the timer's hundredths and the noise exceed the cost)
  MB/rank/s       trace bytes / processes / the benchmark's timer (OSU: the wall time), where
                  the timer reads at least MIN_BENCH s

Rows that did not finish, and runs whose output was lost (no timer: the disk filled on 5 Dec,
README.md), are left out; a line's reps is the fewest runs left of its three settings.

usage: experiments/perf/summarise.py [tracer.csv ...]   (default: tracer.csv and tracer-reps45.csv
       of experiments/results/perf)"""
import csv
import os
import statistics
import sys
from collections import defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MIN_BENCH = 0.5
MIN_CALLS = 50_000


def main() -> int:
    res = os.path.join(ROOT, "experiments", "results", "perf")
    paths = sys.argv[1:] or [p for p in (os.path.join(res, "tracer.csv"), os.path.join(res, "tracer-reps45.csv"))
                             if os.path.exists(p)]
    rows = []
    for path in paths:
        with open(path) as fh:
            rows += list(csv.DictReader(fh))
    bad = [r for r in rows if r["result"] != "FINISHED" or r["bench_s"] == ""]
    by = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["result"] == "FINISHED" and r["bench_s"] != "":
            by[(r["program"], r["class"], int(r["np"]))][r["config"]].append(r)

    def med(rs, key):
        v = [float(r[key]) for r in rs if r[key] not in ("", None)]
        return statistics.median(v) if v else None

    print("| program | np | reps | wall ratio base / new | bench ratio base / new | us/call base / new | MB/rank/s base / new | calls/rank |")
    print("|---|---|---|---|---|---|---|---|")
    for (prog, cls, np), cfg in sorted(by.items(), key=lambda x: (x[0][0] == "osu", x[0][0], x[0][1], x[0][2])):
        if not all(cfg.get(c) for c in ("plain", "base", "new")):
            continue
        osu = prog == "osu"
        reps = min(len(cfg[c]) for c in ("plain", "base", "new"))
        w = {c: med(cfg[c], "wall_s") for c in cfg}
        b = {c: med(cfg[c], "bench_s") for c in cfg}
        calls = (med(cfg["new"], "records") - med(cfg["new"], "begins")) / np
        timed = osu or (b["plain"] is not None and b["plain"] >= MIN_BENCH)
        out = [f"{prog}.{cls}" if not osu else ("osu_latency" if np == 2 else "osu_multi_lat"), str(np), str(reps),
               f"{w['base'] / w['plain']:.2f} / {w['new'] / w['plain']:.2f}"]
        out.append(f"{b['base'] / b['plain']:.2f} / {b['new'] / b['plain']:.2f}" if timed else "-")
        if osu:
            out.append(f"{(b['base'] - b['plain']) / 2:.2f} / {(b['new'] - b['plain']) / 2:.2f}")
        elif timed and calls >= MIN_CALLS:
            out.append(" / ".join(f"{(b[c] - b['plain']) / calls * 1e6:.2f}" for c in ("base", "new")))
        else:
            out.append("-")
        if osu:
            out.append(" / ".join(f"{med(cfg[c], 'bytes') / np / 1e6 / w[c]:.1f}" for c in ("base", "new")))
        elif timed:
            out.append(" / ".join(f"{med(cfg[c], 'bytes') / np / 1e6 / b[c]:.1f}" for c in ("base", "new")))
        else:
            out.append("-")
        out.append(f"{calls:.0f}")
        print("| " + " | ".join(out) + " |")
    if bad:
        print(f"\n{len(bad)} run(s) left out (not finished, or no timer): " + ", ".join(f"{r['program']}.{r['class']}.{r['np']} {r['config']} rep {r['rep']}: {r['result']}" for r in bad[:3])
              + (", ..." if len(bad) > 3 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
