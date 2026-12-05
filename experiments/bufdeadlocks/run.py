#!/usr/bin/env python3
"""MUST 1.11.2 and plain runs on the buffering deadlocks of the blind scans (a declared addition
of 5 Dec 2026, after the scans): does MUST report them from runs at the default eager limits,
where no run hangs, and do plain runs hang at a forced eager limit?

For each case of cases.tsv (one shipped case per code), RUNS times:
  must      the case under mustrun (MUST 1.11.2 of experiments/protocol/must, against Open MPI
            4.1.6, distributed layout at fan-in 4 as the campaign's experiments/protocol/run.py),
            at the default eager limits, JSON report; MUST assumes that a standard send may block,
            so a cycle of sends that only buffering completes is a deadlock to it (run.py, the
            campaign's LAMMPS rows). Verdicts: `deadlock` when the report has MUST_ERROR_DEADLOCK,
            `at_site` when one of that error's calls (the call it is from or a call it refers to)
            has the bug's site (the case's regular expression) in its stack, and the report's
            errors and warnings as error_id(call)*count
  plain     the case untraced under Open MPI's mpirun at each forced eager limit of the case
            (payload bytes, TCP on the loopback, the 56-byte header added, as the scans'
            eager.sh): `hang` when it does not end within TIMEOUT, `pass` on exit status 0,
            `fail` otherwise
Each run starts in a fresh copy of the case's directory (the input edited where the case says),
its ranks (and MUST's tool processes) unbound on the container's cpuset, as the scans' runs.

  run.py CASES.tsv OUT.csv [--runs N] [--subjects RE] [--modes must,plain] [--timeout S]
      [--must-timeout S] [--keep DIR]

OUT.csv gets one row per run (it resumes: a row already there is not run again), each with the
commit of this code; --keep keeps each MUST report and each failing run's output there."""
import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
LAUNCHER = "/usr/bin/mpirun.openmpi"
MUSTRUN = "/opt/must/openmpi/bin/mustrun"
FIELDS = ["subject", "np", "mode", "eager", "run", "result", "rc", "seconds", "deadlock", "at_site", "must",
          "host", "cpus", "timeout", "commit"]
# what the scans' eager.sh set for every run, and each code's own environment
ENV = {"OMPI_MCA_rmaps_base_oversubscribe": "1", "OMPI_MCA_btl_vader_single_copy_mechanism": "none",
       "OMP_NUM_THREADS": "1"}
# unbound, as the scans' eager.sh ran (--bind-to none), for MUST's processes too
BINDING = {"OMPI_MCA_hwloc_base_binding_policy": "none"}
SUBJECT_ENV = {"starpu": {"LD_LIBRARY_PATH": "/h/build/spu-openmpi-plain/src/.libs:/h/build/spu-openmpi-plain/mpi/src/.libs",
                          "STARPU_NCPU": "2", "STARPU_MPI_NOBIND": "1", "STARPU_WORKERS_NOBIND": "1",
                          "STARPU_SILENT": "1"}}


def cases(path):
    out = []
    with open(path) as fh:
        for line in fh:
            if not line.strip() or line.startswith("#"):
                continue
            subject, np, copy, cmd, infile, edit, eagers, site = line.rstrip("\n").split("\t")
            out.append({"subject": subject, "np": int(np), "copy": copy, "cmd": cmd.split(), "infile": infile,
                        "edit": edit, "eagers": eagers.split(","), "site": site})
    return out


def workdir(c):
    d = tempfile.mkdtemp(prefix="bufdl-")
    if c["copy"] == "-":
        return d, d
    w = os.path.join(d, os.path.basename(c["copy"]))
    shutil.copytree(c["copy"], w, symlinks=True)
    if c["infile"] != "-":
        subprocess.run(["sed", "-i", "-E", "-e", c["edit"], os.path.join(w, c["infile"])], check=True)
    return d, w


def must_verdict(path, site):
    """(deadlock, at_site, error_id(call)*count) of MUST's JSON report; (None, None, "no-report")
    without one."""
    try:
        with open(path) as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None, None, "no-report"
    msgs = d.get("messages", d if isinstance(d, list) else [])
    counts, dead, at = {}, False, False
    for m in msgs:
        kind = str(m.get("type", "")).lower()
        if not kind.startswith(("error", "warning")):
            continue
        call = (m.get("from") or {}).get("call", "") or "?"
        key = "%s(%s)" % (m.get("error_id", "?"), call)
        counts[key] = counts.get(key, 0) + 1
        if "DEADLOCK" in str(m.get("error_id", "")) and kind.startswith("error"):
            dead = True
            for e in [m.get("from") or {}] + list(m.get("references") or []):
                if re.search(site, json.dumps(e.get("stacktrace") or [])):
                    at = True
            # a deadlock report's text names the calls of the cycle too
            if re.search(site, json.dumps(m)):
                at = True
    return dead, at, ";".join("%s*%d" % kv for kv in sorted(counts.items()))


def one(c, mode, eager, run, a, cpus, commit, host):
    d, w = workdir(c)
    env = dict(os.environ, **ENV, **BINDING, **SUBJECT_ENV.get(c["subject"], {}))
    if c["subject"] == "starpu":
        env["STARPU_HOME"] = w
    if mode == "must":
        cache = os.path.join(a.state, "must-cache")
        os.makedirs(cache, exist_ok=True)
        env["XDG_CACHE_HOME"] = cache
        cmd = [MUSTRUN, "-np", str(c["np"]), "--must:mpiexec", LAUNCHER, "--must:distributed", "--must:fanin", "4",
               "--must:output", "json"] + c["cmd"]
        limit = a.must_timeout
    else:
        mca = []
        if eager != "default":
            e = int(eager) + 56
            mca = ["--mca", "btl", "self,tcp", "--mca", "btl_tcp_if_include", "lo", "--mca", "btl_tcp_eager_limit",
                   str(e), "--mca", "btl_self_eager_limit", str(e)]
        cmd = [LAUNCHER, "-np", str(c["np"])] + mca + c["cmd"]
        limit = a.timeout
    t0 = time.monotonic()
    p = subprocess.run(["/usr/bin/timeout", "-k", "10", str(limit)] + cmd, cwd=w, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    el = time.monotonic() - t0
    text = p.stdout.decode("utf-8", "replace")
    rc = p.returncode
    if rc == 124 or (rc in (137, -9) and el >= limit):
        result = "hang"
    elif mode == "must" and "MUST detected a deadlock" in text:
        result = "must-deadlock"       # MUST stopped the run at the deadlock it reports
    elif mode == "must" and re.search(r"^\[MUST\] Execution finished", text, re.M) and \
            not re.search(r"BAD TERMINATION|exited on signal|caught signal nr (?!15\b)\d+", text):
        result = "pass"                # mustrun's exit status is that of MUST's findings (run.py must_result)
    elif rc == 0:
        result = "pass"
    else:
        result = "fail"
    dead, at, must = (None, None, "")
    if mode == "must":
        dead, at, must = must_verdict(os.path.join(w, "MUST_Output.json"), c["site"])
    stem = "%s-%s-%s-%d" % (c["subject"], mode, eager, run)
    if a.keep:
        os.makedirs(a.keep, exist_ok=True)
        if mode == "must" and os.path.exists(os.path.join(w, "MUST_Output.json")):
            shutil.copy(os.path.join(w, "MUST_Output.json"), os.path.join(a.keep, stem + ".must.json"))
        if result != "pass" or mode == "must":
            with open(os.path.join(a.keep, stem + ".out"), "w") as fh:
                fh.write(text[-200000:])
    shutil.rmtree(d, ignore_errors=True)
    return {"subject": c["subject"], "np": c["np"], "mode": mode, "eager": eager, "run": run, "result": result,
            "rc": rc, "seconds": round(el, 1), "deadlock": "" if dead is None else dead,
            "at_site": "" if at is None else at, "must": must, "host": host, "cpus": cpus, "timeout": limit,
            "commit": commit}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("cases")
    p.add_argument("out")
    p.add_argument("--runs", type=int, default=10)
    p.add_argument("--subjects", default=".")
    p.add_argument("--modes", default="must,plain")
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--must-timeout", type=int, default=900)
    p.add_argument("--state", default="/h/state")
    p.add_argument("--keep", default="")
    a = p.parse_args(argv)
    import provenance
    commit = os.environ.get("STRETTO_COMMIT") or provenance.code_commit()
    host = os.environ.get("MACHINE") or os.uname().nodename
    cpus = ",".join(str(x) for x in sorted(os.sched_getaffinity(0)))
    done = set()
    if os.path.exists(a.out):
        with open(a.out, newline="") as fh:
            done = {(r["subject"], r["mode"], r["eager"], r["run"]) for r in csv.DictReader(fh)}
    else:
        with open(a.out, "w", newline="") as fh:
            csv.DictWriter(fh, FIELDS, lineterminator="\n").writeheader()
    modes = a.modes.split(",")
    for run in range(1, a.runs + 1):
        for c in cases(a.cases):
            if not re.search(a.subjects, c["subject"]):
                continue
            todo = ([("must", "default")] if "must" in modes else []) + \
                   ([("plain", e) for e in c["eagers"]] if "plain" in modes else [])
            for mode, eager in todo:
                if (c["subject"], mode, eager, str(run)) in done:
                    continue
                row = one(c, mode, eager, run, a, cpus, commit, host)
                with open(a.out, "a", newline="") as fh:
                    csv.DictWriter(fh, FIELDS, lineterminator="\n").writerow(row)
                print("%s %s eager=%s run %d: %s in %.1f s%s" % (
                    c["subject"], mode, eager, run, row["result"], row["seconds"],
                    "" if mode != "must" else " deadlock=%s at_site=%s %s" % (row["deadlock"], row["at_site"],
                                                                              row["must"][:120])), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
