#!/usr/bin/env python3
"""Medians of experiments/results/perf/tracer.csv (tracer_overhead.sh), one line per program,
class and process count, as a Markdown table:

  wall ratio      the launcher's wall time traced / plain, base and new tracer
  bench ratio     the benchmark's own timer traced / plain (NPB: "Time in seconds"; OSU: the
                  latency at 8 bytes)
  us/call         the tracer's cost per MPI call on a rank: NPB (bench_traced - bench_plain) /
                  calls per rank, a call being a record that is not a begin; OSU (latency_traced -
                  latency_plain) / 2, the two calls (a send and a receive) of the critical path
                  that one latency covers
  MB/rank/s       trace bytes / processes / the benchmark's timer (OSU: wall time)

usage: experiments/perf/summarise.py [tracer.csv]"""
import csv
import os
import statistics
import sys
from collections import defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "experiments", "results", "perf", "tracer.csv")
    rows = list(csv.DictReader(open(path)))
    bad = [r for r in rows if r["result"] != "FINISHED"]
    by = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["result"] == "FINISHED":
            by[(r["program"], r["class"], int(r["np"]))][r["config"]].append(r)

    def med(rs, key):
        v = [float(r[key]) for r in rs if r[key] not in ("", None)]
        return statistics.median(v) if v else None

    print("| program | np | reps | wall ratio base / new | bench ratio base / new | us/call base / new | MB/rank/s base / new | records/rank |")
    print("|---|---|---|---|---|---|---|---|")
    for (prog, cls, np), cfg in sorted(by.items(), key=lambda x: (x[0][0] == "osu", x[0][0], x[0][1], x[0][2])):
        if not all(cfg.get(c) for c in ("plain", "base", "new")):
            continue
        reps = min(len(cfg[c]) for c in ("plain", "base", "new"))
        w = {c: med(cfg[c], "wall_s") for c in cfg}
        b = {c: med(cfg[c], "bench_s") for c in cfg}
        calls = med(cfg["new"], "records") - med(cfg["new"], "begins")
        out = [f"{prog}.{cls}" if prog != "osu" else ("osu_latency" if np == 2 else "osu_multi_lat"), str(np), str(reps)]
        out.append(f"{w['base'] / w['plain']:.2f} / {w['new'] / w['plain']:.2f}")
        if b["plain"]:
            out.append(f"{b['base'] / b['plain']:.2f} / {b['new'] / b['plain']:.2f}")
        else:
            out.append("-")
        cost = []
        for c in ("base", "new"):
            if b["plain"] is None or b[c] is None:
                cost.append("-")
            elif prog == "osu":
                cost.append(f"{(b[c] - b['plain']) / 2:.2f}")
            else:
                cost.append(f"{(b[c] - b['plain']) / (calls / np) * 1e6:.2f}" if calls else "-")
        out.append(" / ".join(cost))
        rate = []
        for c in ("base", "new"):
            t = w[c] if prog == "osu" else b[c]
            rate.append(f"{med(cfg[c], 'bytes') / np / 1e6 / t:.1f}" if t else "-")
        out.append(" / ".join(rate))
        out.append(f"{med(cfg['new'], 'records') / np:.0f}")
        print("| " + " | ".join(out) + " |")
    if bad:
        print(f"\n{len(bad)} run(s) did not finish: " + ", ".join(f"{r['program']}.{r['class']}.{r['np']} {r['config']} rep {r['rep']}: {r['result']}" for r in bad))
    return 0


if __name__ == "__main__":
    sys.exit(main())
