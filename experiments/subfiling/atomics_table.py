#!/usr/bin/env python3
"""The table of atomics.sh: one row per traced run of results-gcc.csv and results-tsan.csv (run.sh)
under WORK, with the build (gcc, or clang-tsan for the instrumented one), the version (pre, fix),
run.sh's columns, and, from instances-gcc.csv and instances-tsan.csv (instances.py), how many of
the run's wrong-worker alternatives lie within one I/O concentrator instance and how many across
two (the over-predictions of unrecorded synchronisation). The commit column names the analysis.
usage: atomics_table.py WORK OUT.csv"""
import csv
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
from provenance import code_commit  # noqa: E402


def main() -> int:
    work, out = sys.argv[1], sys.argv[2]
    pools = {}
    for name in ("instances-gcc.csv", "instances-tsan.csv"):
        with open(os.path.join(work, name)) as fh:
            for r in csv.DictReader(fh):
                d = os.path.normpath(r["trace"])
                same = r["same_instance"] == "True"
                within, across = pools.get(d, (0, 0))
                pools[d] = (within + same, across + (not same))
    cols = ["build", "version", "run", "test_rc", "passed", "records", "l1_data_tag", "l1_data_tag_1a",
            "within_one_pool", "across_pools", "findings_by_class", "commit"]
    rows = []
    for name in ("results-gcc.csv", "results-tsan.csv"):
        with open(os.path.join(work, name)) as fh:
            for r in csv.DictReader(fh):
                d = os.path.normpath(os.path.join(work, "runs", r["version"], f"run{r['run']}", "trace"))
                within, across = pools.get(d, (0, 0))
                tsan = r["version"].endswith("-tsan")
                rows.append({**{k: r[k] for k in ("run", "test_rc", "passed", "records", "l1_data_tag",
                                                  "l1_data_tag_1a", "findings_by_class")},
                             "build": "clang-tsan" if tsan else "gcc", "version": r["version"].replace("-tsan", ""),
                             "within_one_pool": within, "across_pools": across, "commit": code_commit()})
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} rows to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
