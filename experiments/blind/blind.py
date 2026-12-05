#!/usr/bin/env python3
"""The blind-user experiment's harness (README.md beside this file): traced runs of the plans,
their analysis, the triage rule T, the forced replays of T's sites, and the tables.

  blind.py run --plan PLAN.csv --out DIR [--configs RE]
      every configuration of the plan, its traced runs one at a time, each analysed in a process
      of its own; DIR/runs.jsonl gets a line per traced run (resumes: a run already there is
      skipped)
  blind.py analyse --trace TRACE --row JSON
      (internal) one trace: findings grouped by site, site names, reached, named, the first
      pinned alternative at each site; prints one JSON line
  blind.py replay --plan PLAN.csv --out DIR [--configs RE]
      T per configuration over DIR/runs.jsonl, and one replay with its control for every reported
      site (README, rule 8); DIR/replays.jsonl (resumes)
  blind.py recheck --plan PLAN.csv --out DIR [--repeats 3]
      every "changed" replay again, and its control against a second control (a diagnostic);
      DIR/rechecks.jsonl
  blind.py tables --dirs DIR... --outdir experiments/blind/results --commit C
      runs.csv, sites.csv, replays.csv, summary.csv

Run inside stretto-exp:24.04 from the repository root (mounted at /w) with MACHINE set; the
tracer and replay library built (build.sh tools)."""
import argparse
import collections
import csv
import glob
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
for p in ("analysis", "experiments", os.path.join("experiments", "protocol")):
    sys.path.insert(0, os.path.join(ROOT, p))
csv.field_size_limit(1 << 30)

TIMEOUT = {"qeelph": 1200}
DEFAULT_TIMEOUT = 600
KILLMB, MAXMB = 1500, 400
# the analysis budget (rule 6); BLIND_ATIMEOUT and BLIND_SP (0 or 1) change it and the explorer
# setting for the supplementary Cabana probes only (README), never for the pre-registered runs
ATIMEOUT = int(os.environ.get("BLIND_ATIMEOUT", "1800"))
PREDICTED = ("L1", "L1+SP", "L1+L", "L2")

# The bug's site (README, rule 10): a function name (addr2line) and a file, or for the Fortran
# subjects a predicate over the site key.
BUG_FN = {
    "hypre3": (re.compile(r"^ReceiveRequest$"), "ParaSails/ParaSails.c"),
    "hypre": (re.compile(r"^ReceiveRequest$"), "ParaSails/ParaSails.c"),
    # every precision: [sdz]ForwardSolve3d_newsolve_reusep[sdz]gstrs in SRC/<precision>/p[sdz]gstrs3d.c
    # (the pre-registration's rule 10 wrote the double name for all three; corrected 3 Dec, README)
    "superlu3d": (re.compile(r"^[sdz]ForwardSolve3d_newsolve_reusep[sdz]gstrs"), "gstrs3d.c"),
    "cabana": (re.compile(r"CommunicationPlan<.*>::createWithoutTopology"), ""),
}
FORTRAN_RECV = re.compile(r"libmpichfort\.so[^+]*\+0x[0-9a-f]+")


def absolute(p):
    if isinstance(p, str) and (p.startswith("third_party/") or p.startswith("experiments/")):
        return os.path.join(ROOT, p)
    return p


def read_plan(path, configs=None):
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["np"] = int(r["np"])
        r["runs"] = int(r["runs"])
        r["args"] = json.loads(r["args"])
        r["setup"] = json.loads(r["setup"])
    return [r for r in rows if not configs or re.search(configs, r["config"])]


def timeout_of(row):
    return TIMEOUT.get(row["subject"], DEFAULT_TIMEOUT)


# ------------------------------------------------------------------ run directories

def edit_input(path, changes):
    """Set namelist variables of a QE input: an assignment already there is replaced, a new one
    goes after the namelist's first line."""
    with open(path) as fh:
        text = fh.read()
    for var, val in changes.items():
        pat = re.compile(r"(?im)^(\s*)%s\s*=\s*[^,\n]*" % re.escape(var))
        if pat.search(text):
            text = pat.sub(lambda m: "%s%s=%s" % (m.group(1), var, val), text, count=1)
        else:
            text = re.sub(r"(?im)^(\s*&inputph\s*\n)", lambda m: m.group(1) + "  %s=%s,\n" % (var, val), text, count=1)
    with open(path, "w") as fh:
        fh.write(text)


def launch_env(row):
    import run as runner
    env = dict(runner.launcher_env(row["mpi"]))
    env["OMP_NUM_THREADS"] = "1"
    env.update(row["setup"].get("env", {}))
    return env


def plain_run(np, exe, args, mpi, cwd, timeout, env):
    from stretto.confirm import launcher, launcher_env as lenv
    mpirun, style = launcher(mpi)
    cmd = ["/usr/bin/timeout", "-k", "5", str(timeout), mpirun, "-np", str(np)]
    for k, v in env.items():
        cmd += lenv(style, k, v)
    cmd += [absolute(exe)] + [absolute(a) for a in args]
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL,
                          env={**os.environ, **env, "OMPI_MCA_rmaps_base_oversubscribe": "1"})


def prepare(row, wd):
    """The run's directory: the setup's copy and links, its edits, its untraced preparation runs.
    Returns the seconds the preparation took."""
    s = row["setup"]
    if s.get("copy"):
        shutil.copytree(absolute(s["copy"]), wd, dirs_exist_ok=True, symlinks=True)
    for name, target in s.get("links", {}).items():
        dst = os.path.join(wd, name)
        if not os.path.lexists(dst):
            os.symlink(absolute(target), dst)
    for f, changes in s.get("edit", {}).items():
        edit_input(os.path.join(wd, f), changes)
    pseudo = s.get("env", {}).get("ESPRESSO_PSEUDO")
    if pseudo:      # the test-suite's inputs name ../../pseudo, the suite's place in the QE tree
        for f in glob.glob(os.path.join(wd, "*.in")):
            with open(f) as fh:
                text = fh.read()
            with open(f, "w") as fh:
                fh.write(re.sub(r"pseudo_dir\s*=\s*'[^']*'", "pseudo_dir='%s'" % pseudo, text))
    t0 = time.monotonic()
    for np, exe, args in s.get("prep", []):
        r = plain_run(np, exe, args, row["mpi"], wd, timeout_of(row), launch_env(row))
        with open(os.path.join(wd, "prep.log"), "a") as fh:
            fh.write("$ %s %s\nrc=%d\n%s\n%s\n" % (exe, " ".join(args), r.returncode, r.stdout[-4000:], r.stderr[-4000:]))
    return time.monotonic() - t0


def cwd_of(row, wd):
    return absolute(row["setup"]["cwd"]) if row["setup"].get("cwd") else wd


# ------------------------------------------------------------------ traced runs

def traced_run(row, wd, tdir):
    """One traced run with a trace-size guard; (result, rc, seconds, stdout, stderr)."""
    from stretto.confirm import classify_rc, launcher, launcher_env as lenv, need_preload, tracer_lib
    tracer = tracer_lib(row["mpi"])
    need_preload(tracer)
    mpirun, style = launcher(row["mpi"])
    env = launch_env(row)
    T = timeout_of(row)
    cmd = ["/usr/bin/timeout", "-k", "5", str(T), mpirun, "-np", str(row["np"])]
    for k, v in {**env, "LD_PRELOAD": tracer, "STRETTO_TRACE_DIR": tdir}.items():
        cmd += lenv(style, k, v)
    cmd += [absolute(row["exe"])] + [absolute(a) for a in row["args"]]
    out, err = open(os.path.join(wd, ".stdout"), "w+"), open(os.path.join(wd, ".stderr"), "w+")
    t0 = time.monotonic()
    p = subprocess.Popen(cmd, cwd=cwd_of(row, wd), stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                         env={**os.environ, **env, "OMPI_MCA_rmaps_base_oversubscribe": "1"}, start_new_session=True)
    killed = False
    while p.poll() is None:
        time.sleep(1)
        if du_mb(tdir) > KILLMB:
            os.killpg(p.pid, signal.SIGKILL)
            killed = True
    el = time.monotonic() - t0
    out.seek(0), err.seek(0)
    so, se = out.read(), err.read()
    out.close(), err.close()
    res = "TRACE-LIMIT" if killed else classify_rc(p.returncode, se, el, T)
    return res, p.returncode, el, so, se


def du_mb(d):
    n = 0
    for dp, _, fs in os.walk(d):
        for f in fs:
            try:
                n += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return n // (1 << 20)


def run(a):
    rows = read_plan(a.plan, a.configs)
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "runs.jsonl")
    done = set()
    if os.path.exists(path):
        with open(path) as fh:
            done = {(x["config"], x["run"]) for x in map(json.loads, fh)}
    for row in rows:
        for k in range(1, row["runs"] + 1):
            if (row["config"], k) in done:
                continue
            wd = tempfile.mkdtemp(prefix="blind-%s-%s-" % (row["subject"], row["config"]), dir=a.out)
            tdir = os.path.join(wd, ".trace")
            os.makedirs(tdir)
            prep_s = prepare(row, wd)
            res, rc, el, so, se = traced_run(row, wd, tdir)
            mb = du_mb(tdir)
            x = {"subject": row["subject"], "config": row["config"], "run": k, "np": row["np"], "mpi": row["mpi"],
                 "result": res, "rc": rc, "seconds": round(el, 1), "prep_seconds": round(prep_s, 1), "trace_mb": mb,
                 "stdout_tail": so[-1500:], "stderr_tail": se[-1500:], "host": os.environ.get("MACHINE", "unset")}
            have = bool(glob.glob(os.path.join(tdir, "rank-*")))
            if not have:
                x["status"] = "no trace"
            elif mb > MAXMB:
                x["status"] = "trace above %d MB" % MAXMB
            else:
                t0 = time.monotonic()
                p = subprocess.run(["/usr/bin/timeout", "-k", "10", str(ATIMEOUT), sys.executable, os.path.abspath(__file__),
                                    "analyse", "--trace", tdir, "--row", json.dumps(row)],
                                   capture_output=True, text=True, errors="replace")
                x["analyse_seconds"] = round(time.monotonic() - t0, 1)
                if p.returncode == 0:
                    x.update(json.loads(p.stdout.strip().splitlines()[-1]))
                elif p.returncode in (124, 137):
                    x["status"] = "analysis unfinished"
                else:
                    x["status"] = "analysis failed: " + (p.stderr.strip().splitlines() or [""])[-1][:300]
            shutil.rmtree(wd, ignore_errors=True)
            with open(path, "a") as fh:
                fh.write(json.dumps(x) + "\n")
            print("%s %s r%d: %s %.0f s, %d MB, %s, sites %d, reached %s" % (
                row["subject"], row["config"], k, res, el, mb, x.get("status"), len(x.get("sites", {})),
                x.get("reached")), flush=True)
    return 0


# ------------------------------------------------------------------ one trace

def names_of(keys):
    """{site key: (function, location)} by addr2line, as triage.symbolize."""
    by_obj = collections.defaultdict(set)
    for k in keys:
        obj, off = k.split(" tag=")[0].rsplit("+", 1)
        by_obj[obj].add(int(off, 16))
    names = {}
    for obj, offs in by_obj.items():
        offs = sorted(offs)
        got = {}
        if os.path.exists(obj):
            for i in range(0, len(offs), 500):
                chunk = offs[i:i + 500]
                out = subprocess.run(["addr2line", "-f", "-C", "-e", obj] + [hex(o - 1) for o in chunk],
                                     stdout=subprocess.PIPE, text=True).stdout.split("\n")
                for j, o in enumerate(chunk):
                    fn, loc = out[2 * j], out[2 * j + 1]
                    got[o] = ("" if fn == "??" else fn, "" if loc.startswith("??") else loc.split(" (")[0])
        for o in offs:
            names["%s+%#x" % (obj, o)] = got.get(o, ("", ""))
    out = {}
    for k in keys:
        out[k] = names.get(k.split(" tag=")[0], ("", ""))
    return out


def at_bug_site(subject, key, fn, loc, nimage=0, prt=False):
    """Whether a site is the bug's (README, rule 10); nimage is the image's process count (QE)."""
    import triage
    if subject in BUG_FN:
        rx, f = BUG_FN[subject]
        return bool(rx.search(triage.short(fn) if subject != "cabana" else fn)) and (f in loc or not loc)
    if subject == "npbmg":
        return bool(FORTRAN_RECV.search(key)) and "irecv" in fn.lower()
    if subject == "qeelph":
        m = re.search(r" tag=(\d+)$", key)
        return bool(prt and m and FORTRAN_RECV.search(key) and "recv" in fn.lower()
                    and int(m.group(1)) in (4 * nimage, 6 * nimage))
    return False


def image_size(row):
    a = row["args"]
    ni = int(a[a.index("-ni") + 1]) if "-ni" in a else 1
    return row["np"] // ni


def classifier(subject):
    import subjects as S
    s = S.subjects()[subject]
    c = s["stretto"]
    return c["bug"] if isinstance(c, dict) else c


def analyse(a):
    import replays
    import triage
    from stretto import trace
    from stretto.report import analyze
    row = json.loads(a.row)
    subject = row["subject"]
    t = trace.load(a.trace)
    t0 = time.monotonic()
    import subjects as S
    sp = S.subjects()[subject]["sp"] if "BLIND_SP" not in os.environ else os.environ["BLIND_SP"] == "1"
    rep = analyze(t, with_sp=sp)     # the campaign's setting (Cabana: L1+SP)
    el = time.monotonic() - t0
    prt = "'prt'" in json.dumps(row["setup"].get("edit", {})) or "electron_phonon='prt'" in json.dumps(row["setup"])
    counts = collections.Counter("%s/%s" % (f.cls, f.level) for f in rep.findings)
    sites = collections.defaultdict(collections.Counter)
    picks = {}
    for f in rep.findings:
        if f.level == "observed":
            continue
        h = triage.site_key(t, triage.change_point(t, f), triage.tag_of(t, f))
        sites[h]["%s/%s" % (f.cls, f.level)] += 1
        if h not in picks and f.cls != "waitany-order":
            got = replays.pins_of(t, f, rep)
            if got is not None:
                picks[h] = {"cls": f.cls, "level": f.level, "pins": got[0], "control_pins": got[1], "required": got[2]}
    # every call site of the run, for "reached"; a Fortran binding's receives with their tags
    all_keys = set()
    for r, recs in t.ranks.items():
        for rec in recs:
            s = t.site_of(r, rec.idx)
            if s is not None:
                all_keys.add("%s+%#x" % s)
    for rv in t.recvs.values():
        s = t.site_of(rv.rank, rv.idx)
        if s is not None and FORTRAN_RECV.search(s[0] + "+"):
            all_keys.add("%s+%#x tag=%d" % (s[0], s[1], rv.tag if rv.tag >= 0 else (rv.mtag or -1)))
    names = names_of(set(sites) | all_keys)
    ni = image_size(row)
    reached = [k for k in all_keys if at_bug_site(subject, k, *names[k], nimage=ni, prt=prt)]
    try:
        named = len(classifier(subject)(t, rep))
    except Exception as e:      # a classifier written for the campaign's driver may not apply
        named = "n/a: %s" % type(e).__name__
    out = {"status": "complete" if not rep.degraded else "degraded: " + ",".join(x for x, _ in rep.degraded),
           "analysis_seconds": round(el, 1), "records": sum(len(v) for v in t.ranks.values()),
           "findings": ";".join("%s=%d" % kv for kv in sorted(counts.items())),
           "sites": {h: {"classes": dict(c), "function": names.get(h, ("", ""))[0], "location": names.get(h, ("", ""))[1],
                         "bug_site": at_bug_site(subject, h, *names.get(h, ("", "")), nimage=ni, prt=prt)}
                     for h, c in sites.items()},
           "reached": bool(reached), "reached_sites": sorted(reached)[:5], "named": named, "picks": picks}
    print(json.dumps(out))
    return 0


# ------------------------------------------------------------------ T and replays

def load_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return [json.loads(x) for x in fh if x.strip()]


def t_sites(runs):
    """{config: [(site, traces)]} reported by T, most traces first."""
    by = collections.defaultdict(list)
    for x in runs:
        by[x["config"]].append(x)
    out = {}
    for c, xs in by.items():
        n = len(xs)
        k = math.ceil(n / 2)
        cnt = collections.Counter(h for x in xs for h in x.get("sites", {}))
        out[c] = sorted([(h, m) for h, m in cnt.items() if m >= k], key=lambda hm: (-hm[1], hm[0]))
    return out


DROP = re.compile(r"(?i)time|wall|second|\bsecs?\b|cpu|date|mflop|mop/s|elapsed|host|\bpid\b|memory|\bmb\b|\bgb\b|"
                  r"stretto|started|terminated|starts on|ends on|version|running|^\s*$")
NUM = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)([eEdD][-+]?\d+)?$")


def differing(x, y, n=12):
    """The first n normalised lines of two outputs that same_output tells apart (for the record)."""
    a = [ln for ln in x.splitlines() if not DROP.search(ln)]
    b = [ln for ln in y.splitlines() if not DROP.search(ln)]
    out = [[u, v] for u, v in zip(a, b) if not same_output(u, v)][:n]
    if len(a) != len(b):
        out.append(["%d lines" % len(a), "%d lines" % len(b)])
    return out


def same_output(x, y):
    a = [ln.split() for ln in x.splitlines() if not DROP.search(ln)]
    b = [ln.split() for ln in y.splitlines() if not DROP.search(ln)]
    if len(a) != len(b):
        return False
    for la, lb in zip(a, b):
        if len(la) != len(lb):
            return False
        for u, v in zip(la, lb):
            if u == v:
                continue
            u2, v2 = u.rstrip(",;:)").lstrip("(="), v.rstrip(",;:)").lstrip("(=")
            if NUM.match(u2) and NUM.match(v2):
                p, q = float(u2.replace("D", "E").replace("d", "e")), float(v2.replace("D", "E").replace("d", "e"))
                if abs(p - q) <= 1e-10 or abs(p - q) <= 1e-6 * max(abs(p), abs(q)):
                    continue
            return False
    return True


def verdict_of(rp, ct):
    if rp["misapplied"] or ct["misapplied"] or "KILLED" in (rp["result"], ct["result"]):
        return "inconclusive"
    if ct["result"] != "FINISHED":
        return "inconclusive"
    if not rp["matched"]:
        return "not-realised"
    if rp["result"] != "FINISHED":
        return "changed"
    return "like-control" if rp["same_output"] else "changed"


def replay(a):
    from stretto.confirm import all_matched, run_checked
    rows = {r["config"]: r for r in read_plan(a.plan, a.configs)}
    runs = [x for x in load_jsonl(os.path.join(a.out, "runs.jsonl")) if x["config"] in rows]
    path = os.path.join(a.out, "replays.jsonl")
    done = {(x["config"], x["site"]) for x in load_jsonl(path)}
    for config, sites in sorted(t_sites(runs).items()):
        row = rows[config]
        xs = sorted([x for x in runs if x["config"] == config], key=lambda x: x["run"])
        traced_s = max(x["seconds"] for x in xs)
        T = int(min(900, max(60, 5 * traced_s)))
        for h, m in sites:
            if (config, h) in done:
                continue
            pick = next((x["picks"][h] for x in xs if h in x.get("picks", {})), None)
            info = next(x["sites"][h] for x in xs if h in x.get("sites", {}))
            y = {"subject": row["subject"], "config": config, "site": h, "traces": m, "of": len(xs),
                 "function": info["function"], "location": info["location"], "bug_site": info["bug_site"],
                 "host": os.environ.get("MACHINE", "unset"), "timeout": T}
            if pick is None:
                y["verdict"] = "no pin"
            else:
                req = set(tuple(r) for r in pick["required"]) if pick["required"] is not None else None
                out = {}
                env0 = dict(os.environ)
                os.environ.update(launch_env(row))
                try:
                    for role, p in (("replay", pick["pins"]), ("control", pick["control_pins"])):
                        wd = tempfile.mkdtemp(prefix="blindrp-", dir=a.out)
                        prepare(row, wd)
                        t0 = time.monotonic()
                        r = run_checked(row["np"], absolute(row["exe"]), [absolute(x) for x in row["args"]], p, T,
                                        row["mpi"], cwd=cwd_of(row, wd))
                        out[role] = {"result": r.result, "rc": r.proc.returncode, "seconds": round(time.monotonic() - t0, 1),
                                     "matched": all_matched(p, r.proc.stderr, req if role == "replay" else None, r.seen),
                                     "misapplied": "; ".join(r.misapplied)[:300], "valid": r.valid,
                                     "stdout": r.proc.stdout, "stderr_tail": r.proc.stderr[-800:]}
                        shutil.rmtree(wd, ignore_errors=True)
                finally:
                    os.environ.clear()
                    os.environ.update(env0)
                rp, ct = out["replay"], out["control"]
                rp["same_output"] = same_output(rp["stdout"], ct["stdout"])
                if not rp["same_output"]:
                    rp["differing"] = differing(rp["stdout"], ct["stdout"])
                y["verdict"] = verdict_of(rp, ct)
                y["alternative"] = {k: pick[k] for k in ("cls", "level")}
                for role in ("replay", "control"):
                    o = out[role]
                    o["stdout_tail"] = o.pop("stdout")[-1500:]
                y["replay"], y["control"] = rp, ct
            with open(path, "a") as fh:
                fh.write(json.dumps(y) + "\n")
            print("%s %s %s (%s): %s" % (row["subject"], config, info["function"] or h, "bug" if info["bug_site"] else "-",
                                         y["verdict"]), flush=True)
    return 0


def recheck(a):
    """For every replay whose verdict is "changed": the same replay and its control again REPEATS
    times, and the control against a second control as often, each pair judged as rule 8 judges a
    replay. A diagnostic of the confirmations (declared in README, "Rechecks"); the verdicts of
    replays.jsonl stay as they are."""
    from stretto.confirm import all_matched, run_checked
    rows = {r["config"]: r for r in read_plan(a.plan, a.configs)}
    runs = [x for x in load_jsonl(os.path.join(a.out, "runs.jsonl")) if x["config"] in rows]
    path = os.path.join(a.out, "rechecks.jsonl")
    done = {(x["config"], x["site"]) for x in load_jsonl(path)}
    for y in load_jsonl(os.path.join(a.out, "replays.jsonl")):
        if y.get("verdict") != "changed" or y["config"] not in rows or (y["config"], y["site"]) in done:
            continue
        row = rows[y["config"]]
        pick = next(x["picks"][y["site"]] for x in sorted(runs, key=lambda x: x["run"])
                    if x["config"] == y["config"] and y["site"] in x.get("picks", {}))
        req = set(tuple(r) for r in pick["required"]) if pick["required"] is not None else None
        env0 = dict(os.environ)
        os.environ.update(launch_env(row))
        res = {"replay-control": [], "control-control": []}
        try:
            for k in range(a.repeats):
                for kind, first in (("replay-control", pick["pins"]), ("control-control", pick["control_pins"])):
                    out = {}
                    for role, p in (("first", first), ("control", pick["control_pins"])):
                        wd = tempfile.mkdtemp(prefix="blindrc-", dir=a.out)
                        prepare(row, wd)
                        r = run_checked(row["np"], absolute(row["exe"]), [absolute(x) for x in row["args"]], p, y["timeout"],
                                        row["mpi"], cwd=cwd_of(row, wd))
                        out[role] = {"result": r.result, "matched": all_matched(p, r.proc.stderr, req if p is pick["pins"] else None, r.seen),
                                     "misapplied": "; ".join(r.misapplied)[:300], "stdout": r.proc.stdout}
                        shutil.rmtree(wd, ignore_errors=True)
                    f, c = out["first"], out["control"]
                    f["same_output"] = same_output(f["stdout"], c["stdout"])
                    res[kind].append({"verdict": verdict_of(f, c), "differing": [] if f["same_output"] else differing(f["stdout"], c["stdout"], 4)})
        finally:
            os.environ.clear()
            os.environ.update(env0)
        z = {"subject": y["subject"], "config": y["config"], "site": y["site"], "function": y["function"],
             "bug_site": y["bug_site"], **res}
        with open(path, "a") as fh:
            fh.write(json.dumps(z) + "\n")
        print("%s %s %s: replay-control %s; control-control %s" % (
            y["subject"], y["config"], y["function"], [v["verdict"] for v in res["replay-control"]],
            [v["verdict"] for v in res["control-control"]]), flush=True)
    return 0


# ------------------------------------------------------------------ tables

def tables(a):
    os.makedirs(a.outdir, exist_ok=True)
    plans = {}
    for f in glob.glob(os.path.join(ROOT, "experiments", "blind", "plans", "p*-*.csv")):
        for r in read_plan(f):
            plans[(r["subject"], r["config"])] = r
    runs, reps, rcs = [], [], {}
    for d in a.dirs:
        runs += load_jsonl(os.path.join(d, "runs.jsonl"))
        reps += load_jsonl(os.path.join(d, "replays.jsonl"))
        for z in load_jsonl(os.path.join(d, "rechecks.jsonl")):
            rcs[(z["subject"], z["config"], z["site"])] = z

    def holds(y):
        """A "changed" replay that the recheck repeats: changed in at least 2 of its 3 pairs with
        a control, while no control differs from a second control (README, "Rechecks")."""
        z = rcs.get((y["subject"], y["config"], y["site"]))
        if y.get("verdict") != "changed" or z is None:
            return None
        rc = sum(v["verdict"] == "changed" for v in z["replay-control"])
        cc = sum(v["verdict"] == "changed" for v in z["control-control"])
        return rc >= 2 and cc == 0

    def recheck_text(y):
        z = rcs.get((y["subject"], y["config"], y["site"]))
        if z is None:
            return ""
        return "replay %d/%d, control %d/%d" % (
            sum(v["verdict"] == "changed" for v in z["replay-control"]), len(z["replay-control"]),
            sum(v["verdict"] == "changed" for v in z["control-control"]), len(z["control-control"]))
    C = a.commit
    rfields = ["subject", "config", "run", "stratum", "driver", "np", "choice", "result", "seconds", "prep_seconds",
               "trace_mb", "status", "analyse_seconds", "records", "findings", "sites", "bug_site_reported", "reached",
               "named", "host", "commit"]
    with open(os.path.join(a.outdir, "runs.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, rfields, lineterminator="\n")
        w.writeheader()
        for x in sorted(runs, key=lambda x: (x["subject"], x["config"], x["run"])):
            p = plans[(x["subject"], x["config"])]
            w.writerow({"subject": x["subject"], "config": x["config"], "run": x["run"], "stratum": p["stratum"],
                        "driver": p["driver"], "np": x["np"], "choice": p["choice"], "result": x["result"],
                        "seconds": x["seconds"], "prep_seconds": x["prep_seconds"], "trace_mb": x["trace_mb"],
                        "status": x.get("status", ""), "analyse_seconds": x.get("analyse_seconds", ""),
                        "records": x.get("records", ""), "findings": x.get("findings", ""),
                        "sites": len(x.get("sites", {})),
                        "bug_site_reported": any(s["bug_site"] for s in x.get("sites", {}).values()),
                        "reached": x.get("reached", ""), "named": x.get("named", ""), "host": x["host"], "commit": C})
    tsets = {}
    for subj in sorted({x["subject"] for x in runs}):
        tsets.update({(subj, c): v for c, v in t_sites([x for x in runs if x["subject"] == subj]).items()})
    rp = {(y["subject"], y["config"], y["site"]): y for y in reps}
    sfields = ["subject", "config", "site", "function", "location", "classes", "traces", "of", "bug_site",
               "reported_by_T", "verdict", "alternative", "replay_result", "replay_seconds", "control_result",
               "control_seconds", "recheck_changed", "holds", "commit"]
    with open(os.path.join(a.outdir, "sites.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, sfields, lineterminator="\n")
        w.writeheader()
        for (subj, c), sites in sorted(tsets.items()):
            xs = [x for x in runs if x["subject"] == subj and x["config"] == c]
            allsites = collections.Counter(h for x in xs for h in x.get("sites", {}))
            rep_set = {h for h, _ in sites}
            for h, m in sorted(allsites.items(), key=lambda hm: (-hm[1], hm[0])):
                info = next(x["sites"][h] for x in xs if h in x.get("sites", {}))
                cls = collections.Counter()
                for x in xs:
                    cls.update(x.get("sites", {}).get(h, {}).get("classes", {}))
                y = rp.get((subj, c, h), {})
                w.writerow({"subject": subj, "config": c, "site": h, "function": info["function"],
                            "location": info["location"], "classes": ";".join("%s=%d" % kv for kv in sorted(cls.items())),
                            "traces": m, "of": len(xs), "bug_site": info["bug_site"], "reported_by_T": h in rep_set,
                            "verdict": y.get("verdict", ""),
                            "alternative": "%s/%s" % (y["alternative"]["cls"], y["alternative"]["level"]) if y.get("alternative") else "",
                            "replay_result": (y.get("replay") or {}).get("result", ""),
                            "replay_seconds": (y.get("replay") or {}).get("seconds", ""),
                            "control_result": (y.get("control") or {}).get("result", ""),
                            "control_seconds": (y.get("control") or {}).get("seconds", ""),
                            "recheck_changed": recheck_text(y) if y else "", "holds": "" if not y or holds(y) is None else holds(y),
                            "commit": C})
    # per bug
    fields = ["subject", "configs", "traced_runs", "finished", "analysed", "reached_configs", "named_configs",
              "T_sites", "T_distinct_functions", "T_bug_site_configs", "false_leads", "false_leads_changed",
              "false_leads_changed_holding", "replays", "bug_site_replays_changed", "found_blind",
              "bug_site_changed_holding", "found_after_recheck", "traced_hours", "analysis_hours", "replay_hours",
              "commit"]
    with open(os.path.join(a.outdir, "summary.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fields, lineterminator="\n")
        w.writeheader()
        for subj in sorted({x["subject"] for x in runs}):
            xs = [x for x in runs if x["subject"] == subj]
            ys = [y for y in reps if y["subject"] == subj]
            ts = [(c, h) for (s, c), v in tsets.items() if s == subj for h, _ in v]
            bug = {(y["config"], y["site"]) for y in ys if y["bug_site"]}
            tbug = {c for (c, h) in ts if any(x["sites"].get(h, {}).get("bug_site") for x in xs if x["config"] == c)}
            fl = [y for y in ys if not y["bug_site"]]
            named_cfg = {x["config"] for x in xs if isinstance(x.get("named"), int) and x["named"] > 0}
            changed_bug = [y for y in ys if y["bug_site"] and y["verdict"] == "changed"]
            fns = {next(x["sites"][h]["function"] for x in xs if h in x.get("sites", {})) or h for _, h in ts}
            rsec = sum((y.get("replay") or {}).get("seconds", 0) + (y.get("control") or {}).get("seconds", 0) for y in ys)
            w.writerow({"subject": subj, "configs": len({x["config"] for x in xs}), "traced_runs": len(xs),
                        "finished": sum(x["result"] == "FINISHED" for x in xs),
                        "analysed": sum("sites" in x for x in xs),
                        "reached_configs": len({x["config"] for x in xs if x.get("reached")}),
                        "named_configs": len(named_cfg), "T_sites": len(ts), "T_distinct_functions": len(fns),
                        "T_bug_site_configs": len(tbug), "false_leads": len([1 for c, h in ts if (c, h) not in bug]),
                        "false_leads_changed": sum(y["verdict"] == "changed" for y in fl),
                        "false_leads_changed_holding": sum(bool(holds(y)) for y in fl),
                        "bug_site_changed_holding": sum(bool(holds(y)) for y in changed_bug),
                        "found_after_recheck": any(holds(y) for y in changed_bug),
                        "replays": sum(1 for y in ys if y["verdict"] != "no pin"),
                        "bug_site_replays_changed": len(changed_bug), "found_blind": bool(changed_bug),
                        "traced_hours": round(sum(x["seconds"] + x["prep_seconds"] for x in xs) / 3600, 2),
                        "analysis_hours": round(sum(x.get("analyse_seconds") or 0 for x in xs) / 3600, 2),
                        "replay_hours": round(rsec / 3600, 2), "commit": C})
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("run")
    q.add_argument("--plan", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--configs")
    q = sub.add_parser("analyse")
    q.add_argument("--trace", required=True)
    q.add_argument("--row", required=True)
    q = sub.add_parser("replay")
    q.add_argument("--plan", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--configs")
    q = sub.add_parser("recheck")
    q.add_argument("--plan", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--configs")
    q.add_argument("--repeats", type=int, default=3)
    q = sub.add_parser("tables")
    q.add_argument("--dirs", nargs="+", required=True)
    q.add_argument("--outdir", default=os.path.join(ROOT, "experiments", "blind", "results"))
    q.add_argument("--commit", required=True)
    a = p.parse_args()
    os.chdir(ROOT)
    return {"run": run, "analyse": analyse, "replay": replay, "recheck": recheck, "tables": tables}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
