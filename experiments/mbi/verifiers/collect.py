#!/usr/bin/env python3
"""The verdicts of run.sh's verifier runs as one table: every program of every batch classified
by MBI's own code (MBIutils.categorize with the tool script's parse, as MBI.py -c html does),
with the version, image and code commit run.sh recorded (run.env).

Columns: name, expect, detail, np, calls (the MPI functions the program calls); tool, version,
image; outcome (the script's parse: OK, deadlock, MBI_MSG_RACE, UNIMPLEMENTED, timeout,
failure, other, ...), category (MBI's: TRUE_POS, TRUE_NEG, FALSE_POS, FALSE_NEG, timeout,
unimplemented, failure, other), class (TP, TN, FP, FN, timeout, unsupported, error; README.md),
seconds (MBI's elapsed time, compilation included), timeout, cpus, host, mbi (MBI's commit),
commit (the code commit that ran, from run.env). VERIFIERS_TOOLS names the tools (default "isp civl mpisv"). VERIFIERS_HOST names the host in the table
instead of run.env's, the name the machine reports, which is not the one it goes by.
MBI_DIR is MBI's checkout (default study/apps/MBI), whose scripts classify.

usage: collect.py [WORK [OUT]]   (default: experiments/results/mbi/verifiers, and verifiers.csv next to it)"""
import csv
import glob
import importlib
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MBI_DIR = os.environ.get("MBI_DIR", os.path.join(ROOT, "study", "apps", "MBI"))
TOOLS = tuple(os.environ.get("VERIFIERS_TOOLS", "isp civl mpisv").split())   # mopper: experiments/competitors
CLASS = {"TRUE_POS": "TP", "TRUE_NEG": "TN", "FALSE_POS": "FP", "FALSE_NEG": "FN", "timeout": "timeout",
         "unimplemented": "unsupported", "failure": "error", "other": "error"}
KEYS = ["name", "expect", "detail", "np", "calls", "tool", "version", "image", "outcome", "category", "class", "seconds",
        "timeout", "cpus", "host", "mbi", "commit"]


def run_env(path):
    """run.env: key=value lines; the batches' 'cpus=... batch=bK programs=N' lines as {bK: cpus}."""
    env, cpus = {}, {}
    for line in open(path):
        line = line.rstrip("\n")
        if line.startswith("cpus="):
            f = dict(x.split("=", 1) for x in line.split())
            cpus[f["batch"]] = f["cpus"]
        elif "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return env, cpus


def main(work, out):
    sys.path.insert(0, os.path.join(MBI_DIR, "scripts"))
    import MBIutils
    rows = []
    for tool in TOOLS:
        tdir = os.path.join(work, tool)
        if not os.path.exists(os.path.join(tdir, "run.env")):
            print(f"collect.py: no run of {tool} in {tdir}", file=sys.stderr)
            continue
        env, cpus = run_env(os.path.join(tdir, "run.env"))
        if os.path.exists(os.path.join(HERE, "tools", tool + ".py")):
            # a tool MBI does not wrap: its script is ours (run.sh copies it into MBI's scripts)
            spec = importlib.util.spec_from_file_location(f"tools.{tool}", os.path.join(HERE, "tools", tool + ".py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            script = mod.Tool()
        else:
            script = importlib.import_module(f"tools.{tool}").Tool()
        for bdir in sorted(glob.glob(os.path.join(tdir, "b*"))):
            batch = os.path.basename(bdir)
            here = os.getcwd()
            os.chdir(os.path.join(bdir, "logs", tool))
            try:
                for src in sorted(glob.glob(os.path.join(bdir, "gencodes", "*.c"))):
                    calls = " ".join(sorted(set(re.findall(r"\b(MPI_[A-Z][A-Za-z_]*)\s*\(", open(src).read()))))
                    for test in MBIutils.parse_one_code(src):
                        binary = os.path.basename(src)[:-2]
                        cat, elapsed, _, outcome = MBIutils.categorize(script, tool, f"{binary}_{test['id']}", test["expect"])
                        rows.append({"name": binary, "expect": test["expect"],
                                     "detail": "" if test["detail"] == "OK" else test["detail"],
                                     "np": re.search(r"-np (\d+)", test["cmd"]).group(1), "calls": calls, "tool": tool,
                                     "version": " ".join(env.get("version", "").split()), "image": env.get("image", "").split(" ")[-1][:19],
                                     "outcome": outcome, "category": cat, "class": CLASS[cat],
                                     "seconds": f"{float(elapsed):.2f}", "timeout": env.get("timeout", ""),
                                     "cpus": cpus.get(batch, ""), "host": os.environ.get("VERIFIERS_HOST") or env.get("host", ""), "mbi": env.get("mbi", ""),
                                     "commit": env.get("commit", "")})
            finally:
                os.chdir(here)
    rows.sort(key=lambda r: (TOOLS.index(r["tool"]), r["name"]))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=KEYS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for tool in TOOLS:
        rs = [r for r in rows if r["tool"] == tool]
        if rs:
            c = {k: sum(r["class"] == k for r in rs) for k in ("TP", "TN", "FP", "FN", "timeout", "unsupported", "error")}
            print(f"{tool:<6} {len(rs)} programs: " + ", ".join(f"{k} {v}" for k, v in c.items()))
    print("wrote", out)
    return 0


if __name__ == "__main__":
    work = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "experiments", "results", "mbi", "verifiers")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(work)), "verifiers.csv")
    sys.exit(main(os.path.abspath(work), out))
