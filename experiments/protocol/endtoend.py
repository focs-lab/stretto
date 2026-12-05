#!/usr/bin/env python3
"""An end-to-end cell per bug: what one traced run gives a user who triages its report and
confirms leads by forced replay (a declared addition of 5 Dec 2026, made after the campaign; the
rule below was committed before any of it was computed).

The campaign's Stretto cell counts a run as revealing when the subject's classifier names the
bug in its report (RULE.md, Section 3), which presupposes the bug. This cell does not. Per counted
traced run of a main configuration (its kept trace), on the version with the bug and on the fix:

  1. The run's report, as run.py made it (the subject's explorer setting).
  2. The triage rule T of triage.py on this run alone (n = 1, so k = 1): the predicted findings
     (every level but "observed") grouped by the site of the call whose outcome they change,
     the sites ordered by their findings, most first, then by the site's name.
  3. Down that order, for each site, the first finding in the report's order that has pins
     (replays.pins_of; a completion order has none); a site without one is passed over at no
     cost. At most K = 3 such alternatives, the first three sites that have one.
  4. Each is replayed once with its pins and once with its control's pins, under the tracer, on
     the run's version, with the configuration's calibrated T, and judged by that version's
     committed judge. Its verdict is fixreplays.py's: *changed* when every required pin matched,
     none was misapplied, the control finished correctly and the replay did not (a hang past T,
     an abort, a wrong result); like-control, not-realised and inconclusive otherwise.
  5. The user replays the alternatives in that order and stops at the first changed one. The run
     reveals iff one of its at most K replays is changed. Its cost is the replays made until
     then, and their seconds (replay and control).

On the bug's version a revealing run is a success (`changed_symptom` says whether the change was
the bug's own symptom, and `at_bug_site` whether the site was the bug's, as triage.py names it);
on the fix it is a false alarm. A replay already made with the same pins, control pins, version
and configuration is not made again: the campaign's replays of the bugs' alternatives
(results/<subject>/replay.csv with replay-alternatives-<config>.csv) and the fixes' replays
(experiments/results/fixreplays/) give their verdicts by the same rule from their rows' replay
and control (result, judge, pins matched, misapplied); the rest are replayed here (`replay`), on
the campaign's subject builds, as fixreplays.py replays.

  endtoend.py pick --traces DIR --out PICK.csv [--jobs N] [--subjects RE]
  endtoend.py missing --pick PICK.csv --out TODO.csv [--rows ROWS.csv ...] [--staged]
  endtoend.py replay --todo TODO.csv --out ROWS.csv [--subjects RE] [--configs RE] [--min-np N] [--max-np N]
  endtoend.py compact --pick PICK.csv --rows ROWS.csv ... --pick-out P.csv --rows-out R.csv
  endtoend.py summary --pick PICK.csv --rows ROWS.csv ... --outdir DIR [--commit C]

`pick` writes, per run, its ordered sites and the alternatives of step 3 with their pins;
`missing` the distinct alternatives no earlier replay covers; `replay` replays them (it resumes);
`summary` writes runs.csv (per run: replays, cost, revealing) and cells.csv (per configuration,
version and bug: revealing runs of n with the Wilson interval, replays and seconds per run)."""
import argparse
import collections
import concurrent.futures as cf
import csv
import hashlib
import json
import os
import re
import shutil
import statistics
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "analysis"))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
sys.path.insert(0, HERE)
csv.field_size_limit(1 << 30)
RESULTS = os.path.join(HERE, "results")
FIXREPLAYS = os.path.join(ROOT, "experiments", "results", "fixreplays")
TRIAGE = os.path.join(ROOT, "experiments", "results", "triage")
K = 3
PICK_FIELDS = ["subject", "config", "np", "mpi", "version", "run", "archive", "sites", "pinned_sites", "rank", "site",
               "site_findings", "cls", "level", "pin", "pins", "control_pins", "required", "commit"]


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def pins_id(pins):
    """A set of pins (a JSON list, its text, or an id already) as 'sha256:' and the first 16 hex
    digits of the SHA-256 of its canonical JSON: the tables of `compact` keep these ids in place
    of the pins, which run to megabytes on SuperLU_DIST's larger matrices."""
    if isinstance(pins, str) and pins.startswith("sha256:"):
        return pins
    text = json.dumps(json.loads(pins) if isinstance(pins, str) else pins)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:16]


def key_of(subject, config, version, pins, control_pins):
    return (subject, config, version, pins_id(pins), pins_id(control_pins))


# ------------------------------------------------------------------ pick

def pick_one(args):
    """Steps 1 to 3 for one run: its rows of PICK.csv (one per alternative, or one with rank 0
    when it has none)."""
    r, traces = args
    import generic_recheck as gr
    import replays
    import subjects as subjects_mod
    import triage
    from stretto import trace
    from stretto.report import analyze
    s = subjects_mod.subjects()[r["subject"]]
    c = s["configs"][r["config"]]
    d = tempfile.mkdtemp(prefix="endtoend-")
    try:
        with tarfile.open(gr.archive_path(traces, r)) as tf:
            tf.extractall(d, filter="data")
        sub = [os.path.join(d, x) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]
        t = trace.load(sub[0] if sub else d)
        rep = analyze(t, with_sp=s["sp"])
        by_site = collections.defaultdict(list)
        for f in rep.findings:
            if f.level not in triage.PREDICTED:
                continue
            by_site[triage.site_key(t, triage.change_point(t, f), triage.tag_of(t, f))].append(f)
        order = sorted(by_site, key=lambda h: (-len(by_site[h]), h))
        base = {"subject": r["subject"], "config": r["config"], "np": c["np"], "mpi": c["mpi"], "version": r["version"],
                "run": r["run"], "archive": r["archive"], "sites": len(order)}
        out = []
        for h in order:
            for f in by_site[h]:
                if f.cls == "waitany-order":
                    continue        # no replay mechanism for a completion order (fixreplays.py)
                got = replays.pins_of(t, f, rep)
                if got is None:
                    continue
                out.append({**base, "rank": len(out) + 1, "site": h, "site_findings": len(by_site[h]), "cls": f.cls,
                            "level": f.level, "pin": f.pin or "", "pins": json.dumps(got[0]),
                            "control_pins": json.dumps(got[1]), "required": json.dumps(got[2])})
                break
            if len(out) == K:
                break
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if not out:
        out = [{**base, "rank": 0}]
    for x in out:
        x["pinned_sites"] = len(out) if out[0]["rank"] else 0
    return out


def pick(a):
    import campaign as C
    import generic_recheck as gr
    import provenance
    commit = provenance.code_commit()
    tables = C.plan_tables()
    todo = [r for r in gr.plan(a.subjects, ["bug", "fix"], 0, ".") if tables.get((r["subject"], r["config"])) == "main"]
    todo.sort(key=lambda r: -(r["analyse_s"] or 0))
    print("%d runs" % len(todo), flush=True)
    out = []
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        for n, got in enumerate(ex.map(pick_one, [(r, a.traces) for r in todo]), 1):
            out += got
            print("[%d/%d] %s %s %s %s: %d alternatives" % (n, len(todo), got[0]["subject"], got[0]["config"],
                                                            got[0]["version"], got[0]["archive"],
                                                            sum(1 for x in got if x["rank"])), flush=True)
    order = {s: i for i, (s, _, _) in enumerate(C.BUGS)}
    out.sort(key=lambda x: (order.get(x["subject"], 99), x["config"], x["version"], int(x["run"]), int(x["rank"])))
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, PICK_FIELDS, lineterminator="\n")
        w.writeheader()
        for x in out:
            w.writerow({**{k: x.get(k, "") for k in PICK_FIELDS}, "commit": commit})
    return 0


# ------------------------------------------------------------------ earlier verdicts

def _verdict(detail):
    import fixreplays
    d = json.loads(detail)
    rp, ct = d.get("replay"), d.get("control")
    if not rp:
        return None, 0.0, False
    sec = float(rp.get("seconds") or 0) + float((ct or {}).get("seconds") or 0)
    return fixreplays.verdict_of(rp, ct), sec, bool(rp.get("symptom"))


def earlier():
    """{key_of(...): (verdict, seconds, symptom, source)} of the campaign's and the fixes' replays."""
    import rows as prow
    out = {}
    for path in sorted(os.listdir(RESULTS)):
        rp = os.path.join(RESULTS, path, "replay.csv")
        if not os.path.exists(rp):
            continue
        alts = {}
        for ap in sorted(os.listdir(os.path.join(RESULTS, path))):
            m = re.fullmatch(r"replay-alternatives-(.+)\.csv", ap)
            if m:
                for x in read_csv(os.path.join(RESULTS, path, ap)):
                    alts[(m.group(1), x["index"])] = x
        for r in prow.current(read_csv(rp)):
            if r.get("setting") != "replay" or not r.get("detail") or "config" not in r:
                continue
            x = alts.get((r["config"], r["run"]))
            if x is None:
                continue
            v, sec, sym = _verdict(r["detail"])
            if v:
                out[key_of(r["subject"], r["config"], "bug", x["pins"], x["control_pins"])] = (v, sec, sym, "campaign")
    falts = {(x["subject"], x["config"], x["index"]): x for x in read_csv(os.path.join(FIXREPLAYS, "alternatives.csv"))}
    for name in sorted(os.listdir(FIXREPLAYS)):
        if not name.startswith("replays-") or name == "replays-first.csv":
            continue
        for r in read_csv(os.path.join(FIXREPLAYS, name)):
            if r.get("superseded"):
                continue
            x = falts.get((r["subject"], r["config"], r["run"]))
            if x is None:
                continue
            v, sec, sym = _verdict(r["detail"])
            out[key_of(r["subject"], r["config"], "fix", x["pins"], x["control_pins"])] = (v, sec, sym, "fixreplays")
    return out


def own(paths):
    out = {}
    for path in paths:
        for r in read_csv(path):
            if r.get("superseded"):
                continue
            d = json.loads(r["detail"])
            a = d["alternative"]
            v, sec, sym = _verdict(r["detail"])
            out[key_of(r["subject"], r["config"], r["version"], a["pins"], a["control_pins"])] = (v, sec, sym, "endtoend")
    return out


def missing(a):
    """The alternatives no earlier replay covers. With --staged, only those the rule reaches: per
    run, down its order, the first alternative without a verdict, unless an earlier one of the run
    changed the outcome (the user stops there); run again after their replays (--rows), until none
    is left. Each alternative is listed once, under the first run that reaches it, with an index
    that names that run and rank (so that `replay` resumes across rounds)."""
    seen = {**earlier(), **own(a.rows)}
    by_run = collections.defaultdict(list)
    for x in read_csv(a.pick):
        if x["rank"] != "0":
            by_run[(x["subject"], x["config"], x["version"], x["archive"])].append(x)
    todo, keys = [], set()
    for run_key in sorted(by_run):
        for x in sorted(by_run[run_key], key=lambda x: int(x["rank"])):
            k = key_of(x["subject"], x["config"], x["version"], x["pins"], x["control_pins"])
            v = seen.get(k)
            if v is not None:
                if a.staged and v[0] == "changed":
                    break
                continue
            if k not in keys:
                keys.add(k)
                todo.append(dict(x, index="%s-r%s" % (x["archive"], x["rank"])))
            if a.staged:
                break
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, ["index"] + PICK_FIELDS, lineterminator="\n")
        w.writeheader()
        for x in todo:
            w.writerow({k: x.get(k, "") for k in ["index"] + PICK_FIELDS})
    c = collections.Counter((x["subject"], x["version"]) for x in todo)
    for k, n in sorted(c.items()):
        print("%-11s %-4s %4d to replay" % (k[0], k[1], n))
    print("%d to replay, %d alternatives with a verdict" % (len(todo), len(seen)))
    return 0


# ------------------------------------------------------------------ replay

def replay_one(alt, outputs):
    import fixreplays
    import rows
    import run as runner
    import subjects as subjects_mod
    from stretto.confirm import all_matched, run_checked
    s = subjects_mod.subjects()[alt["subject"]]
    config, version = alt["config"], alt["version"]
    c = s["configs"][config]
    T = fixreplays.timeout_of(alt["subject"], config)
    pins, ctl = json.loads(alt["pins"]), json.loads(alt["control_pins"])
    req = json.loads(alt["required"])
    required = set(tuple(x) for x in req) if req is not None else None
    exe, args = subjects_mod.program(s, config, version)
    env0 = dict(os.environ)
    os.environ.update(runner.launcher_env(c["mpi"]))
    os.environ.update(subjects_mod.env_of(s, config))
    out = {}
    try:
        for role, p in (("replay", pins), ("control", ctl)):
            if role == "control" and not p:
                out[role] = None
                continue
            wd = tempfile.mkdtemp(prefix="endtoend-")
            if s.get("base"):
                shutil.copytree(s["base"], wd, dirs_exist_ok=True, symlinks=True)
            t0 = time.monotonic()
            oom0 = runner.oom_kills()
            r = run_checked(c["np"], exe, args, p, T, c["mpi"], cwd=wd)
            r.result = runner.abort_class(r.result, c["mpi"])
            if r.result == "KILLED" and (oom0 is None or runner.oom_kills() in (None, oom0)):
                raise SystemExit("HARNESS-RERUN: the %s was killed before T, not by the job's memory limit" % role)
            el = time.monotonic() - t0
            text = r.proc.stdout + r.proc.stderr
            ok, says = runner.judge(s, version, config, text, wd)
            S, _ = runner.symptom_of(s, r.result, ok, text)
            out[role] = {"result": r.result, "seconds": round(el, 1), "ok": ok, "says": says, "symptom": S,
                         "matched": all_matched(p, r.proc.stderr, required if role == "replay" else None, r.seen),
                         "valid": r.valid, "misapplied": "; ".join(r.misapplied)[:300]}
            if (r.result != "FINISHED" or not ok) and outputs:
                ns = argparse.Namespace(outputs=outputs)
                runner.keep_output(ns, "%s-%s-%s-endtoend-%s-%s" % (alt["subject"], config, version, alt["index"], role),
                                   [exe] + args, r.proc.returncode, r.proc.stdout, r.proc.stderr, wd)
            shutil.rmtree(wd, ignore_errors=True)
    finally:
        os.environ.clear()
        os.environ.update(env0)
    rp, ct = out["replay"], out["control"]
    v = fixreplays.verdict_of(rp, ct)
    row = {"subject": alt["subject"], "config": config, "np": c["np"], "mpi": c["mpi"], "version": version,
           "label": s["versions"][version][0], "tool": "stretto", "setting": "endtoend-replay", "run": alt["index"],
           "result": rp["result"], "seconds": rp["seconds"], "says": rp["says"], "symptom": rp["symptom"],
           "reported": rp["matched"], "failure": "",
           "detail": json.dumps({"alternative": {k: alt[k] for k in ("run", "site", "cls", "level", "pin", "pins",
                                                                    "control_pins")},
                                 "replay": rp, "control": ct, "verdict": v}, sort_keys=True)}
    row.update(rows.common(T, seed="", category=v))
    return row


def replay(a):
    import rows
    done = {(r["subject"], r["config"], r["version"], r["run"]) for r in read_csv(a.out) if not r.get("superseded")}
    alts = [x for x in read_csv(a.todo) if re.search(a.subjects, x["subject"]) and re.search(a.configs, x["config"])
            and a.min_np <= int(x["np"]) <= a.max_np and (x["subject"], x["config"], x["version"], x["index"]) not in done]
    print("%d alternatives to replay" % len(alts), flush=True)
    fields = None
    for n, alt in enumerate(alts, 1):
        row = replay_one(alt, a.outputs)
        fields = fields or list(row)
        rows.append(a.out, [row], fields)
        d = json.loads(row["detail"])
        print("[%d/%d] %s %s %s %s: replay %s matched=%s, control %s -> %s" % (
            n, len(alts), alt["subject"], alt["config"], alt["version"], alt["index"], d["replay"]["result"],
            d["replay"]["matched"], d["control"] and d["control"]["result"], row["outcome"]), flush=True)
    return 0


# ------------------------------------------------------------------ compact

def compact(a):
    """PICK.csv and the replay rows as committed: each set of pins (pins, control pins, required
    matches; in a replay row's detail too) replaced by its pins_id, which `missing` and `summary`
    read as they read the pins."""
    def ids(x):
        for k in ("pins", "control_pins", "required"):
            if x.get(k):
                x[k] = pins_id(x[k])
        return x
    rows_ = [ids(dict(x)) for x in read_csv(a.pick)]
    _write(a.pick_out, rows_)
    out = []
    for path in a.rows:
        for r in read_csv(path):
            d = json.loads(r["detail"])
            ids(d["alternative"])
            out.append(dict(r, detail=json.dumps(d, sort_keys=True)))
    _write(a.rows_out, out)
    return 0


# ------------------------------------------------------------------ summary

def summary(a):
    import campaign as C
    import provenance
    sys.path.insert(0, os.path.join(ROOT, "experiments"))
    import tables
    commit = a.commit or provenance.code_commit()
    verdicts = {**earlier(), **own(a.rows)}
    bug_sites = collections.defaultdict(set)
    for r in read_csv(os.path.join(TRIAGE, "sites.csv")):
        if r["at_bug_site"] == "True":
            bug_sites[(r["subject"], r["config"], r["version"])].add(r["site"])
    label = {s: lab for s, _, lab in C.BUGS}
    order = {s: i for i, (s, _, _) in enumerate(C.BUGS)}
    by_run = collections.defaultdict(list)
    for x in read_csv(a.pick):
        by_run[(x["subject"], x["config"], x["version"], x["run"], x["archive"])].append(x)
    runs = []
    for (subject, config, version, run, archive), xs in sorted(
            by_run.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1], kv[0][2], int(kv[0][3]))):
        xs = sorted((x for x in xs if x["rank"] != "0"), key=lambda x: int(x["rank"]))
        made, sec, reveal, unknown, how = 0, 0.0, None, 0, []
        for x in xs:
            v = verdicts.get(key_of(subject, config, version, x["pins"], x["control_pins"]))
            if v is None:
                unknown += 1
                how.append("?")
                break                   # not replayed: the run's cell cannot be decided past it
            made += 1
            sec += v[1]
            how.append(v[0])
            if v[0] == "changed":
                reveal = x | {"symptom": v[2]}
                break
        runs.append({"subject": subject, "label": label.get(subject, subject), "config": config, "version": version,
                     "run": run, "archive": archive, "sites": xs[0]["sites"] if xs else by_run[(subject, config, version, run, archive)][0]["sites"],
                     "alternatives": len(xs), "replays": made, "replay_s": round(sec, 1),
                     "verdicts": ";".join(how), "undecided": bool(unknown),
                     "revealing": reveal is not None,
                     "revealing_rank": reveal["rank"] if reveal else "",
                     "changed_symptom": bool(reveal and reveal["symptom"]),
                     "at_bug_site": bool(reveal and reveal["site"] in bug_sites[(subject, config, version)]),
                     "commit": commit})
    _write(os.path.join(a.outdir, "runs.csv"), runs)
    cells = []
    groups = collections.defaultdict(list)
    for r in runs:
        groups[(r["subject"], r["config"], r["version"])].append(r)
        groups[(r["subject"], "all", r["version"])].append(r)
    for (subject, config, version), rs in sorted(groups.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1] == "all",
                                                                                 kv[0][1], kv[0][2])):
        n, k = len(rs), sum(1 for r in rs if r["revealing"])
        lo, hi = tables.wilson(k, n)
        cells.append({"subject": subject, "label": label.get(subject, subject), "config": config, "version": version,
                      "runs": n, "revealing": k, "ci_lo": round(lo, 4), "ci_hi": round(hi, 4),
                      "undecided": sum(1 for r in rs if r["undecided"]),
                      "with_alternative": sum(1 for r in rs if r["alternatives"]),
                      "revealing_symptom": sum(1 for r in rs if r["changed_symptom"]),
                      "revealing_at_bug_site": sum(1 for r in rs if r["at_bug_site"]),
                      "replays_median": statistics.median([r["replays"] for r in rs]),
                      "replays_total": sum(r["replays"] for r in rs),
                      "replay_s_median": round(statistics.median([r["replay_s"] for r in rs]), 1),
                      "replay_s_total": round(sum(r["replay_s"] for r in rs), 1), "commit": commit})
    _write(os.path.join(a.outdir, "cells.csv"), cells)
    for c in cells:
        if c["config"] == "all":
            print("%-11s %-4s revealing %3d/%-3d (symptom %3d, bug's site %3d) undecided %3d replays %4d, %8.1f s" % (
                c["subject"], c["version"], c["revealing"], c["runs"], c["revealing_symptom"], c["revealing_at_bug_site"],
                c["undecided"], c["replays_total"], c["replay_s_total"]))
    return 0


def _write(path, rows_):
    if not rows_:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows_[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows_)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("pick")
    k.add_argument("--traces", required=True)
    k.add_argument("--out", required=True)
    k.add_argument("--subjects", default=".")
    k.add_argument("--jobs", type=int, default=1)
    m = sub.add_parser("missing")
    m.add_argument("--pick", required=True)
    m.add_argument("--out", required=True)
    m.add_argument("--rows", nargs="*", default=[], help="this script's replay rows so far")
    m.add_argument("--staged", action="store_true", help="only the alternatives the rule reaches next")
    r = sub.add_parser("replay")
    r.add_argument("--todo", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--subjects", default=".")
    r.add_argument("--configs", default=".")
    r.add_argument("--max-np", type=int, default=1 << 20)
    r.add_argument("--min-np", type=int, default=0)
    r.add_argument("--outputs", default="")
    c = sub.add_parser("compact")
    c.add_argument("--pick", required=True)
    c.add_argument("--rows", nargs="*", default=[])
    c.add_argument("--pick-out", required=True)
    c.add_argument("--rows-out", required=True)
    s = sub.add_parser("summary")
    s.add_argument("--pick", required=True)
    s.add_argument("--rows", nargs="*", default=[])
    s.add_argument("--outdir", required=True)
    s.add_argument("--commit", default="")
    a = p.parse_args(argv)
    return {"pick": pick, "missing": missing, "replay": replay, "compact": compact, "summary": summary}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
