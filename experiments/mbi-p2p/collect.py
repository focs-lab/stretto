#!/usr/bin/env python3
"""The passes' annotated rows (run.sh writes <state>/rows/<block>-<pass>.csv) into the block tables
results/mbi-p2p/openmpi-<block>.csv, in pass order, with the union of the passes' columns. The rows
may come from several machines' state directories (Stretto's and the delays' passes ran on apollo,
MUST's on a-p13: README.md); each row keeps its own host.

usage: collect.py ROWS_DIR [ROWS_DIR ...]
"""
import csv
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "protocol"))
import rows  # noqa: E402  (raises the csv module's field limit)

BLOCKS = ("stretto-traced", "delays-D50", "must-1.11.2")


def main(dirs):
    out = os.path.join(HERE, "results", "mbi-p2p")
    os.makedirs(out, exist_ok=True)
    for b in BLOCKS:
        fs = sorted((f for d in dirs for f in glob.glob(os.path.join(d, "%s-*.csv" % b))),
                    key=lambda f: int(f.rsplit("-", 1)[1][:-4]))
        rs = [r for f in fs for r in rows.read(f)]
        if not rs:
            continue
        fields = []
        for r in rs:
            fields += [c for c in r if c not in fields]
        with open(os.path.join(out, "openmpi-%s.csv" % b), "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields, restval="", lineterminator="\n")
            w.writeheader()
            w.writerows(rs)
        print(b, len(fs), "passes", len(rs), "rows", "hosts", sorted({r.get("host", "") for r in rs}))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
