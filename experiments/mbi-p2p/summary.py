#!/usr/bin/env python3
"""Per MBI error label, what each tool finds per pass: the point-to-point addition's 220 programs
(results/mbi-p2p/) beside the campaign's 115 (experiments/protocol/results/mbi/), counted as the
campaign counts its suites (experiments/campaign.py: a program is found in a pass when its row's
outcome is predicted or observed-reported; a correct program so reported is a false report).

per_category() gives the rows; experiments/tables.py (section E12e) reads them too. Run as a
script, it writes per_category.csv next to this file: scope, label, scope of the label in the
paper's terms (SCOPE), programs, tool, passes, found (on label OK: false reports) as mean, min and
max over the passes, tool failures, and the commits of the rows; and prints a Markdown table.

usage: summary.py
"""
import collections
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
import campaign as C  # noqa: E402

TOOLS = (("stretto-traced", "stretto", "Stretto"), ("must-1.11.2", "", "MUST 1.11.2"), ("delays-D50", "", "delays D50"))
SCOPES = (("campaign", os.path.join(ROOT, "experiments", "protocol", "results"), "mbi", "campaign.csv"),
          ("p2p", os.path.join(HERE, "results"), "mbi-p2p", "programs.csv"))
# MBI's error labels in the paper's terms: what decides the error (README.md, "Scope")
SCOPE = {
    "MessageRace": "matching: which send a wildcard receive takes",
    "TagMatching": "matching: a tag that no send carries",
    "BufferingHazard": "matching under bounded buffering (the threshold)",
    "CallMatching": "matching: an order of calls whose matches block each other",
    "CommunicatorMatching": "matching: a communicator that no send uses",
    "IHCallMatching": "input: the calls depend on the program's argument",
    "DatatypeMatching": "type signature: the match is right, its datatypes differ",
    "InvalidBuffer": "argument: a local check of one call",
    "InvalidCommunicator": "argument: a local check of one call",
    "InvalidDatatype": "argument: a local check of one call",
    "InvalidSrcDest": "argument: a local check of one call",
    "InvalidTag": "argument: a local check of one call",
    "LocalConcurrency": "local buffer access before completion (the buffer guard's cell)",
    "MissingStart": "request lifecycle",
    "MissingWait": "request lifecycle",
    "RequestLeak": "request lifecycle",
    "OK": "correct programs (false reports)",
}


def labels(table):
    with open(os.path.join(HERE, table), newline="") as fh:
        return {r["name"]: r["label"] for r in csv.DictReader(fh)}


def per_category():
    """[{scope, label, meaning, programs, tool, passes, found_mean, found_min, found_max, tool_failures,
    commit}], with per[] (the count of each pass) kept as 'per'."""
    out = []
    for scope, results, suite, table in SCOPES:
        lab = labels(table)
        size = collections.Counter(lab.values())
        for block, cell, tool in TOOLS:
            rs = C.suite_rows(suite, "openmpi", block, cell, results=results)
            if not rs:
                continue
            ps = C.passes(rs)
            for label in sorted(size, key=lambda x: (x == "OK", x)):
                per, fails = [], 0
                for _, prs in ps.items():
                    mine = [r for r in prs if lab.get(C.program(r)) == label]
                    per.append(sum(1 for r in mine if r["outcome"] in C.REVEALED))
                    fails += sum(1 for r in mine if r["outcome"] == "tool-failure")
                out.append({"scope": scope, "label": label, "meaning": SCOPE.get(label, ""), "programs": size[label],
                            "tool": tool, "passes": len(ps), "found_mean": "%.1f" % (sum(per) / len(per)),
                            "found_min": min(per), "found_max": max(per), "tool_failures": fails,
                            "commit": " ".join(sorted({(r.get("commit") or "")[:12] for r in rs})), "per": per})
    return out


def markdown(out):
    tools = [t for _, _, t in TOOLS]
    lines = ["| scope | MBI label | programs | " + " | ".join(tools) + " | what decides it |",
             "|---|---|---|" + "---|" * len(tools) + "---|"]
    keys = []
    for r in out:
        if (r["scope"], r["label"]) not in keys:
            keys.append((r["scope"], r["label"]))
    for s, l in keys:
        cells = []
        for t in tools:
            r = next((x for x in out if (x["scope"], x["label"], x["tool"]) == (s, l, t)), None)
            if r is None:
                cells.append("not run")
                continue
            rng = "" if r["found_min"] == r["found_max"] else " (%s-%s)" % (r["found_min"], r["found_max"])
            cells.append("%s%s%s" % (r["found_mean"].rstrip("0").rstrip("."), rng,
                                     ", %d failures" % r["tool_failures"] if r["tool_failures"] else ""))
        n = next(x["programs"] for x in out if (x["scope"], x["label"]) == (s, l))
        lines.append("| %s | %s | %d | %s | %s |" % (s, "correct (false reports)" if l == "OK" else l, n, " | ".join(cells),
                                                     SCOPE.get(l, "")))
    return "\n".join(lines)


def main():
    out = per_category()
    with open(os.path.join(HERE, "per_category.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[k for k in out[0] if k != "per"], extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    print(markdown(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
