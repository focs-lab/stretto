#!/usr/bin/env python3
"""The L2 claims of one version of the analysis on MBI traces, for comparing two versions on the
same traces (report_diff.py compares `stretto analyze`, which has no twin).

For every program of a run_mbi.py table whose directory under --work holds a trace: with --mode
twin, the hand-written twin of E7 (experiments/mbi/twins.py), for the programs that have one;
with --mode rerun, the program re-executed rank by rank (run_mbi.py --rerun: the directory must
hold the built executable `main` and a trace recorded with payloads). With --mode idioms, every
trace directory NN_name under --work (analysis/tests/golden/<mpi>) whose idiom NN has a twin in
analysis/tests/idioms_dsl.py, with that twin (--table is then ignored). Writes one JSON object per
line: the program and, sorted, its L2 and L1+SP findings (class, level, title, thresholds) and
the L2 judgement lines of its L1 findings ("L2 at B=...": dismissed, undetermined or a claim).
The analysis is imported from --code, so two runs with two --code directories compare the
versions; diff the outputs.

usage: l2_diff.py --code <analysis dir> [--table <run_mbi table>] --work <dir> --mode twin|rerun|idioms --out <jsonl>
"""
import argparse
import csv
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True)
    ap.add_argument("--table", default=None)
    ap.add_argument("--work", required=True)
    ap.add_argument("--mode", choices=("twin", "rerun", "idioms"), required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rerun-timeout", type=float, default=20)
    ap.add_argument("--rerun-max-runs", type=int, default=2000)
    a = ap.parse_args()
    sys.path[:0] = [os.path.abspath(a.code), os.path.join(ROOT, "experiments", "mbi"),
                    os.path.join(os.path.abspath(a.code), "tests")]
    from stretto import report, rerun, trace
    import twins

    if a.mode == "idioms":
        import idioms_dsl
        rows = [{"name": d, "np": "0"} for d in sorted(os.listdir(a.work))
                if d[:2].isdigit() and int(d[:2]) in idioms_dsl.ALL]
    else:
        with open(a.table) as fh:
            rows = list(csv.DictReader(fh))
    with open(a.out, "w") as out:
        for r in rows:
            d = os.path.join(a.work, r["name"])
            td = d if a.mode == "idioms" else os.path.join(d, "trace")
            if not os.path.isdir(td):
                continue
            t = trace.load(td)
            if a.mode == "idioms":
                twin = idioms_dsl.ALL[int(r["name"][:2])]()
                label = None
            elif a.mode == "twin":
                tag = next(iter(t.sends.values())).tag if t.sends else 0
                twin = twins.twin_for(r["name"], int(r["np"]), tag)
                if twin is None:
                    continue
                label = None
            else:
                exe = os.path.join(d, "main")
                if not os.path.exists(exe):
                    continue
                runner = rerun.ShimRunner(exe, [], np=int(r["np"]), mpi="openmpi", timeout=a.rerun_timeout)
                twin = rerun.Oracle(t, runner, max_runs=a.rerun_max_runs).program()
                label = "re-execution"
            try:
                rep = report.analyze(t, twin=twin, **({"twin_label": label} if label else {}))
            except Exception as e:  # noqa: BLE001
                out.write(json.dumps({"program": r["name"], "error": f"{type(e).__name__}: {e}"}) + "\n")
                continue
            findings = sorted({(f.cls, f.level, f.title, str(f.B)) for f in rep.findings if f.level in ("L2", "L1+SP")})
            judged = sorted({d2 for f in rep.findings if f.level == "L1" for d2 in f.detail if d2.startswith("L2 at B=")})
            out.write(json.dumps({"program": r["name"], "findings": findings, "l2_judgements": judged}) + "\n")
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
