"""Re-check of the observed 2-buffering class after successful polls left the guaranteed edges
(docs/model.md section 4, 3 Dec 2026): for each run directory of a scan whose trace was kept, the
report of the scan (the new analysis, report.json) and that of a base copy of the analysis on the
same trace (`python3 -m stretto analyze --json` with the same options, the base's analysis
directory on PYTHONPATH). One row per run: the 2-buffering findings of each (their bounds),
whether the other findings are equal (class, level, title, B), and whether the new report notes
the threshold from which the run is realisable "when its probes and successful tests report
what they reported".
   python3 -I poll_recheck.py --base BASE/analysis --opts="--no-order --no-sp" --jobs N OUT.csv WORK ..."""
import argparse
import concurrent.futures as cf
import csv
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from provenance import code_commit  # noqa: E402


def trace_dir(d):
    for c in (d, os.path.join(d, "trace")):
        if os.path.isdir(c) and any(f.startswith("rank-") for f in os.listdir(c)):
            return c
    return None


def key(f):
    return (f["cls"], f["level"], f["title"], f.get("B"))


def judge(base, opts, d, timeout):
    t = trace_dir(d)
    env = dict(os.environ, PYTHONPATH=base, STRETTO_COMMIT="recheck")
    try:
        p = subprocess.run([sys.executable, "-m", "stretto", "analyze", "--json", *opts.split(), t], env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        old = json.loads(p.stdout)
    except (subprocess.TimeoutExpired, ValueError) as e:
        return d, None, str(e)[:80]
    return d, old, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--opts", default="--no-order --no-sp")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("out")
    ap.add_argument("work", nargs="+")
    a = ap.parse_args()
    commit = code_commit()
    dirs = []
    for w in a.work:
        for name in sorted(os.listdir(w)):
            d = os.path.join(w, name)
            if os.path.exists(os.path.join(d, "report.json")) and trace_dir(d):
                dirs.append(d)
    rows = []
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        for d, old, err in ex.map(judge, [a.base] * len(dirs), [a.opts] * len(dirs), dirs, [a.timeout] * len(dirs)):
            try:
                new = json.load(open(os.path.join(d, "report.json")))
            except ValueError:
                new = None
            row = {"work": os.path.basename(os.path.dirname(d)), "run": os.path.basename(d), "error": err}
            if old is not None and new is not None:
                ob = [f.get("B") for f in old["findings"] if f["cls"] == "2-buffering"]
                nb = [f.get("B") for f in new["findings"] if f["cls"] == "2-buffering"]
                rest_old = sorted(key(f) for f in old["findings"] if f["cls"] != "2-buffering")
                rest_new = sorted(key(f) for f in new["findings"] if f["cls"] != "2-buffering")
                row.update(base_2buffering=" ".join(ob), new_2buffering=" ".join(nb),
                           others_equal=rest_old == rest_new,
                           note="yes" if any("successful tests report" in n and "realisable only from" in n
                                             for n in new.get("notes", [])) else "no")
            rows.append({**row, "commit": commit})
            print(row, flush=True)
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["work", "run", "base_2buffering", "new_2buffering", "others_equal", "note",
                                           "error", "commit"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
