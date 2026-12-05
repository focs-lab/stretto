#!/usr/bin/env python3
"""Which MBI programs the point-to-point addition runs, and where every other MBI program stands.

The campaign scores MBI's 115 message-race, tag-matching, probe and buffering programs
(experiments/selection.py, DEFAULT_SELECT["mbi"]). This script reads the MPI_FEATURES block and
the first verdict line of every program MBI generates (study/apps/MBI/gencodes) and puts each in
one scope:

  campaign   selected by DEFAULT_SELECT["mbi"] (the 115 of tab:rq2)
  p2p        uses point-to-point calls (P2P!basic, P2P!nonblocking or P2P!persistent: Yes), no
             one-sided calls (RMA: Lacking), and is not in the campaign: what this addition runs
  coll       collective calls only, no point-to-point and no one-sided ones
  rma        one-sided communication (RMA: Yes)
  none       none of these features

A header that declares no feature at all is read from the code: a call of a point-to-point routine
makes it p2p (two of MBI's LocalConcurrency programs declare nothing).

It also says which programs name MPI_ANY_SOURCE, MPI_ANY_TAG or a probe, so that the claim "every
wildcard and probe program of MBI is in the campaign" is checked, not argued.

Writes campaign.csv (the campaign's 115 with MBI's category and label, for summary.py),
programs.csv (the p2p scope: name, MBI's category by file prefix, the label of its first
test, np, features) and census.csv (every scope x category x label with its count, and how many of
those use a wildcard or probe) next to this file.

usage: select.py [--gencodes DIR]
"""
import argparse
import collections
import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
from selection import DEFAULT_SELECT, selects  # noqa: E402

WILD = re.compile(r"MPI_ANY_SOURCE|MPI_ANY_TAG|MPI_I?[Pp]robe")
P2P_CALL = re.compile(r"\bMPI_(?:[IBSR]?send|I?recv|[BSR]?send_init|Recv_init|Sendrecv\w*|Start)\b", re.I)


def header(path):
    feats, label, np_ = {}, "", 2
    with open(path, errors="replace") as fh:
        text = fh.read()
    for m in re.finditer(r"^\s*([A-Z][A-Z0-9]*(?:![a-z]+)?):\s*(Yes|Lacking|Incorrect)\s*$", text, re.M):
        feats[m.group(1)] = m.group(2)
    m = re.search(r"BEGIN_MBI_TESTS(.*?)END_MBI_TESTS", text, re.S)
    if m:
        n = re.search(r"-np\s+(\d+)", m.group(1))
        np_ = int(n.group(1)) if n else 2
        v = re.search(r"^\s*\|\s*(OK|ERROR:?\s*(\S*))", m.group(1), re.M)
        if v:
            label = "OK" if v.group(1).startswith("OK") else v.group(2) or "ERROR"
    if not any(v == "Yes" for v in feats.values()) and P2P_CALL.search(text):
        # a header that declares no feature although the code calls point-to-point routines
        # (LocalConcurrency_Recv_Isend_nok, LocalConcurrency_Recv_Send_init_nok): the calls decide
        feats["P2P!basic"] = "Yes"
    return feats, label, np_, bool(WILD.search(text))


def scope_of(name, feats):
    p2p = any(feats.get(k) == "Yes" for k in ("P2P!basic", "P2P!nonblocking", "P2P!persistent"))
    coll = any(feats.get(k) == "Yes" for k in feats if k.startswith("COLL"))
    if selects(DEFAULT_SELECT["mbi"], name):
        return "campaign"
    if feats.get("RMA") == "Yes":
        return "rma"
    if p2p:
        return "p2p"
    return "coll" if coll else "none"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gencodes", default=os.path.join(ROOT, "study", "apps", "MBI", "gencodes"))
    a = ap.parse_args()
    names = sorted(f[:-2] for f in os.listdir(a.gencodes) if f.endswith(".c"))
    if not names:
        print("select.py: no MBI programs under %s (third_party/fetch.sh corpora)" % a.gencodes, file=sys.stderr)
        return 1
    prog, camp, census = [], [], collections.Counter()
    wild = collections.Counter()
    for n in names:
        feats, label, np_, w = header(os.path.join(a.gencodes, n + ".c"))
        s = scope_of(n, feats)
        cat = n.split("_", 1)[0]
        census[(s, cat, label)] += 1
        wild[(s, cat, label)] += w
        if s == "campaign":
            camp.append({"name": n, "category": cat, "label": label, "expect": "OK" if label == "OK" else "ERROR", "np": np_})
        if s == "p2p":
            prog.append({"name": n, "category": cat, "label": label, "expect": "OK" if label == "OK" else "ERROR",
                         "np": np_, "p2p_basic": feats.get("P2P!basic", ""), "p2p_nonblocking": feats.get("P2P!nonblocking", ""),
                         "p2p_persistent": feats.get("P2P!persistent", ""),
                         "collectives": "Yes" if any(feats.get(k) == "Yes" for k in feats if k.startswith("COLL")) else "Lacking"})
    with open(os.path.join(HERE, "programs.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(prog[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(prog)
    with open(os.path.join(HERE, "campaign.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(camp[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(camp)
    with open(os.path.join(HERE, "census.csv"), "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["scope", "category", "label", "programs", "wildcard_or_probe"])
        for k in sorted(census):
            w.writerow(list(k) + [census[k], wild[k]])
    tot = collections.Counter()
    for (s, _, _), c in census.items():
        tot[s] += c
    print("%d programs: %s; p2p written to programs.csv" % (len(names), ", ".join("%s %d" % kv for kv in sorted(tot.items()))))
    print("wildcard or probe outside the campaign: %d" % sum(v for (s, _, _), v in wild.items() if s != "campaign"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
