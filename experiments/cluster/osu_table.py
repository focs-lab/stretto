#!/usr/bin/env python3
"""The tables of an OSU case's runs (experiments/cluster/overhead.sh, osuruns) as one CSV: a row
per run and message size, with the run's tool, number, how it ended and its trace's size from
job.py run's runs.csv, and OSU's columns (latency in us; bandwidth in MB/s; message rate in
messages/s) as OSU prints them.

usage: osu_table.py --out CSV --case NAME --bench B --where W <the case's directory in OUT>"""
import argparse
import csv
import os
import re
import sys


def table(text):
    """[(size, [values...])] of OSU's output, and its column names (after "# Size")."""
    cols, out = [], []
    for line in text.splitlines():
        if line.startswith("# Size"):
            cols = [c.strip() for c in re.split(r"\s{2,}", line[len("# Size"):].strip()) if c.strip()]
            continue
        f = line.split()
        if f and re.fullmatch(r"\d+", f[0]) and all(re.fullmatch(r"[0-9.eE+-]+", x) for x in f[1:]) and len(f) > 1:
            out.append((int(f[0]), f[1:]))
    return cols, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--bench", required=True)
    ap.add_argument("--where", required=True)
    ap.add_argument("dir")
    a = ap.parse_args()
    with open(os.path.join(a.dir, "runs.csv")) as fh:
        runs = list(csv.DictReader(fh))
    rows = []
    for r in runs:
        path = os.path.join(a.dir, r["tool"], "run%02d" % int(r["run"]), "stdout")
        text = open(path, errors="replace").read() if os.path.exists(path) else ""
        cols, tab = table(text)
        base = {"case": a.case, "bench": a.bench, "where": a.where, "np": r["np"], "mpi": r["mpi"], "tool": r["tool"],
                "run": r["run"], "result": r["result"], "seconds": r["seconds"], "trace_bytes": r.get("trace_bytes", ""),
                "trace_records": r.get("trace_records", ""), "nodes": r["nodes"], "ppn": r["ppn"], "bind": r["bind"],
                "job": r["job"], "host": r["host"], "commit": r["commit"]}
        if not tab:
            rows.append(dict(base, size="", metric="", value=""))
        for size, vals in tab:
            for k, v in enumerate(vals):
                rows.append(dict(base, size=size, metric=cols[k] if k < len(cols) else "col%d" % (k + 1), value=v))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["case"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print("%s: %d rows from %d runs" % (a.out, len(rows), len(runs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
