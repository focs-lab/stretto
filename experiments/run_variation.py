#!/usr/bin/env python3
"""Which MBI programs have other findings in another corpus run, and do they vary among the ten
traced runs of experiments/results/reps/ too? The rerun of 5 Dec 2026 replayed 73 findings
where the committed corpus run had 76 (nValidMBICommitted); a program whose findings come out
differently from one traced run to the next makes such counts depend on the run, not on the
inputs or the analysis. The shape of a program's findings is (findings, classes, events of its
trace): a difference in events is a different traced run, which no analysis change makes.

usage: run_variation.py OTHER_MBI_CSV [--out CSV]
   (OTHER_MBI_CSV: another corpus run's experiments/results/mbi/mbi.csv, e.g.
   experiments/results/rerun-45402de/rerun_mbi.csv)
"""
from __future__ import annotations
import argparse
import csv
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
from provenance import code_commit  # noqa: E402

RES = os.path.join(ROOT, "experiments", "results")


def table(path):
    with open(path, newline="") as fh:
        return {r["name"]: r for r in csv.DictReader(fh)}


def shape(r):
    return (r["findings"], r["classes"], r["events"]) if r else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("other")
    ap.add_argument("--out", default=os.path.join(RES, "rerun-45402de", "mbi_variation.csv"))
    args = ap.parse_args()
    committed = table(os.path.join(RES, "mbi", "mbi.csv"))
    other = table(args.other)
    reps = [table(os.path.join(RES, "reps", f"mbi-{k}.csv")) for k in range(1, 11)]
    commit = code_commit()
    rows = []
    for name in sorted(committed):
        a, b = shape(committed[name]), shape(other.get(name))
        if a == b:
            continue
        seen = sorted({shape(t.get(name)) for t in reps if t.get(name)}, key=str)
        rows.append({"program": name, "committed": " / ".join(a), "other": " / ".join(b) if b else "",
                     "reps_shapes": " | ".join(" / ".join(s) for s in seen), "varies_in_reps": len(seen) > 1,
                     "other_shape_in_reps": b in seen, "events_differ": b is not None and a[2] != b[2], "commit": commit})
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["program", "commit"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    vary = sum(1 for r in rows if r["varies_in_reps"])
    print(f"{len(rows)} programs differ; {vary} of them vary among the ten traced runs of reps/; "
          f"{sum(1 for r in rows if r['events_differ'])} have a trace of another length; "
          f"{sum(1 for r in committed if len({shape(t.get(r)) for t in reps if t.get(r)}) > 1)} of {len(committed)} programs vary in reps/")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
