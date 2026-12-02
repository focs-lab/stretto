#!/usr/bin/env python3
"""Forced replays of the fixed versions' alternatives (a declared addition of 3 Dec 2026, after
the campaign; README.md beside this file, "Forced replays on the fixes"). The campaign replayed
only the alternatives its classifiers name on the versions with the bug (replays.py). Whether a
forced replay tells a bug from its fix needs the fixes' alternatives replayed as well: the leads
a user would follow there. The sampling and the verdict rule below were committed before any
replay ran.

Which alternatives, per main configuration of a fixed version (RULE.md Section 4), from the kept
traces of its counted Stretto rows, analysed again as run.py did (triage.py):
  T sites    for each site the triage rule T reports on the fix (results/triage/sites.csv,
             reported_by_T), the first alternative at that site, in run order and then in the
             report's order, that has pins (stretto.confirm: the pins of its horizon and its
             control); a site none of whose alternatives has pins is listed with "no pin";
  bug class  the findings of the bug's class (campaign.BUG_CLASSES) at the bug's function
             (sites.csv, at_bug_site) over all the configuration's fix traces, shuffled by
             random.Random(SEED:subject:config) with SEED = 20261203, their pins computed in
             that order until 10 distinct sets of pins are found or none is left. (Amended on
             3 Dec before any replay: the first version drew 10 of the distinct pin sets of every
             such finding, and computing them did not end in 50 minutes on SuperLU_DIST's
             mhd3200b, about 88 000 findings. A pin set shared by several findings is now more
             likely to be drawn.)
An alternative in both sets is replayed once. The versions with the bug are not replayed again:
the campaign's replay rows (results/<subject>/replay.csv) are their counterpart.

Each alternative is replayed once with its pins and once with its control's pins under the
tracer (stretto.confirm.run_checked), on the fixed program, with the T of the configuration's
Stretto calibration (results/<subject>/timeouts.csv), judged by the subject's committed judge for
the fixed version (run.py judge). The verdict:
  like-control   every required pin matched, no pin misapplied, the replay finished with a
                 correct result, and the control finished with a correct result
  changed        every required pin matched, no pin misapplied, the replay did not finish with
                 a correct result (a hang past T, an abort, a wrong result), and the control
                 finished with a correct result: on a fix, a lead the replay would confirm
  not-realised   no pin misapplied but some required pin not matched, the control correct: the
                 alternative did not happen
  inconclusive   a pin misapplied, a run killed, or the control did not finish correctly

  fixreplays.py pick --traces DIR --out ALTS.csv [--subjects RE] [--jobs N]
  fixreplays.py replay --alts ALTS.csv --out ROWS.csv [--subjects RE] [--configs RE] [--max-np N]
  fixreplays.py summary ROWS.csv --alts ALTS.csv --out SUMMARY.csv

`pick` writes the alternatives with their pins; `replay` runs the ones of ALTS.csv not yet in
ROWS.csv (it resumes), one at a time, each in the container it runs in (CPUs and memory are the
container's), and appends a row each; `summary` writes one row per bug with the fix's verdicts
beside the campaign's replay verdicts on the bug's version.
"""
import argparse
import collections
import csv
import json
import os
import random
import re
import shutil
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
TRIAGE = os.path.join(ROOT, "experiments", "results", "triage")
SEED = "20261203"
SAMPLE = 10
ALT_FIELDS = ["subject", "config", "np", "mpi", "index", "source", "run", "site", "function", "cls", "level", "pin",
              "pins", "control_pins", "required", "pool", "sampled", "seed", "commit"]


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


# ------------------------------------------------------------------ pick

def plan(subjects_re):
    """{(subject, config): {"T": set of sites, "bugfn": set of sites, "names": {site: function}}} of the
    fixed versions' main configurations, from triage's sites.csv."""
    out = {}
    for r in read_csv(os.path.join(TRIAGE, "sites.csv")):
        if r["version"] != "fix" or not re.search(subjects_re, r["subject"]):
            continue
        e = out.setdefault((r["subject"], r["config"]), {"T": set(), "bugfn": set(), "names": {}})
        if r["reported_by_T"] == "True":
            e["T"].add(r["site"])
        if r["at_bug_site"] == "True":
            e["bugfn"].add(r["site"])
        e["names"][r["site"]] = r["function"]
    import campaign as C
    tables = C.plan_tables()
    with_class = {(r["subject"], r["config"]) for r in read_csv(os.path.join(TRIAGE, "fixclass.csv"))
                  if int(r["with_bug_class"])}
    for k, v in out.items():
        v["class"] = k in with_class        # some fix trace has a finding of the bug's class
    return {k: v for k, v in out.items() if tables.get(k) == "main"}


def pick_one(args):
    """The alternatives of one configuration's fix (see the module's docstring)."""
    subject, config, todo, traces = args
    import campaign as C
    import generic_recheck as gr
    import replays
    import subjects as subjects_mod
    import triage
    from stretto import trace
    from stretto.report import analyze
    s = subjects_mod.subjects()[subject]
    rows_ = [r for r in gr.plan("^%s$" % subject, ["fix"], 0, "^%s$" % re.escape(config))]
    rows_.sort(key=lambda r: int(r["run"]))
    def analysed(r):
        d = tempfile.mkdtemp(prefix="fixreplays-")
        try:
            with tarfile.open(gr.archive_path(traces, r)) as tf:
                tf.extractall(d, filter="data")
            sub = [os.path.join(d, x) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]
            t = trace.load(sub[0] if sub else d)
        finally:
            shutil.rmtree(d, ignore_errors=True)
        return t, analyze(t, with_sp=s["sp"])

    def alt_of(r, t, rep, f, h):
        if f.cls == "waitany-order":
            # the report's own words: "no replay mechanism for completion order: not confirmable by
            # pin"; replays.pins_of would lend it the pin of another finding without a receive
            return None, None
        got = replays.pins_of(t, f, rep)
        if got is None:
            return None, None
        return tuple(got[0]), {"run": r["archive"], "site": h, "function": todo["names"].get(h, ""), "cls": f.cls,
                               "level": f.level, "pin": f.pin or "", "pins": json.dumps(got[0]),
                               "control_pins": json.dumps(got[1]), "required": json.dumps(got[2])}

    # pass 1: every trace in run order; the first alternative with pins at each T site, and the
    # findings of the bug's class at the bug's function as (trace, index in the report, site)
    t_alt, cands = {}, []
    for r in rows_:
        if not todo["class"] and all(h in t_alt for h in todo["T"]):
            break
        t, rep = analysed(r)
        for i, f in enumerate(rep.findings):
            if f.level == "observed":
                continue
            h = triage.site_key(t, triage.change_point(t, f), triage.tag_of(t, f))
            if h in todo["T"] and h not in t_alt:
                key, alt = alt_of(r, t, rep, f, h)
                if key is not None:
                    t_alt[h] = (key, alt)
            if todo["class"] and h in todo["bugfn"] and C.of_bug_class(subject, "%s/%s" % (f.cls, f.level)):
                cands.append((r["archive"], i, h))
    # pass 2: the candidates in a seeded random order, their pins computed in that order until
    # SAMPLE distinct sets of pins (the amendment of the module's docstring)
    order = list(range(len(cands)))
    random.Random("%s:%s:%s" % (SEED, subject, config)).shuffle(order)
    by_run = {r["archive"]: r for r in rows_}
    pool, pos = {}, 0
    while len(pool) < SAMPLE and pos < len(order):
        batch = order[pos:pos + (SAMPLE - len(pool))]
        pos += len(batch)
        for archive in sorted({cands[j][0] for j in batch}):
            r = by_run[archive]
            t, rep = analysed(r)
            for j in batch:
                if cands[j][0] == archive:
                    key, alt = alt_of(r, t, rep, rep.findings[cands[j][1]], cands[j][2])
                    if key is not None and key not in pool:
                        pool[key] = alt
    sampled = len(cands) > SAMPLE
    out, by_key = [], {}
    for h in sorted(todo["T"]):
        if h in t_alt:
            key, alt = t_alt[h]
            by_key[key] = dict(alt, source="T")
        else:
            out.append({"run": "", "site": h, "function": todo["names"].get(h, ""), "cls": "", "level": "",
                        "pin": "", "pins": "", "control_pins": "", "required": "", "source": "T, no pin"})
    for key, alt in pool.items():
        if key in by_key:
            by_key[key]["source"] = "T+class"
        else:
            by_key[key] = dict(alt, source="class")
    out = list(by_key.values()) + out
    c = s["configs"][config]
    for i, x in enumerate(out, 1):
        x.update(subject=subject, config=config, np=c["np"], mpi=c["mpi"], index=i, pool=len(cands), sampled=sampled,
                 seed=SEED if sampled else "")
    return out


def pick(a):
    import concurrent.futures as cf
    import provenance
    commit = provenance.code_commit()
    todo = plan(a.subjects)
    jobs = [(s, c, v, a.traces) for (s, c), v in sorted(todo.items()) if v["T"] or v["bugfn"]]
    rows_ = []
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        for got in ex.map(pick_one, jobs):
            rows_ += got
            if got:
                print("%s %s: %d alternatives (pool %s)" % (got[0]["subject"], got[0]["config"], len(got), got[0]["pool"]),
                      flush=True)
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, ALT_FIELDS, lineterminator="\n")
        w.writeheader()
        for r in rows_:
            w.writerow({**{k: r.get(k, "") for k in ALT_FIELDS}, "commit": commit})
    return 0


# ------------------------------------------------------------------ replay

def timeout_of(subject, config):
    for r in read_csv(os.path.join(RESULTS, subject, "timeouts.csv")):
        if r["config"] == config and r["tool"] == "stretto" and r["setting"] == "traced":
            return int(float(r["T"]))
    raise SystemExit("HARNESS-ERROR: no Stretto timeout for %s %s" % (subject, config))


def verdict_of(rp, ct):
    """The verdict of the module's docstring."""
    control_ok = ct is not None and ct["result"] == "FINISHED" and ct["ok"]
    if rp["misapplied"] or (ct and ct["misapplied"]) or "KILLED" in (rp["result"], ct and ct["result"]):
        return "inconclusive"
    if not control_ok:
        return "inconclusive"
    if not rp["matched"]:
        return "not-realised"
    if rp["result"] == "FINISHED" and rp["ok"]:
        return "like-control"
    return "changed"


def replay_one(alt, outputs):
    import rows
    import run as runner
    import subjects as subjects_mod
    from stretto.confirm import all_matched, run_checked
    s = subjects_mod.subjects()[alt["subject"]]
    config = alt["config"]
    c = s["configs"][config]
    T = timeout_of(alt["subject"], config)
    pins, ctl = json.loads(alt["pins"]), json.loads(alt["control_pins"])
    req = json.loads(alt["required"])
    required = set(tuple(x) for x in req) if req is not None else None
    exe, args = subjects_mod.program(s, config, "fix")
    env0 = dict(os.environ)
    os.environ.update(runner.launcher_env(c["mpi"]))
    os.environ.update(subjects_mod.env_of(s, config))
    out = {}
    try:
        for role, p in (("replay", pins), ("control", ctl)):
            if role == "control" and not p:
                out[role] = None
                continue
            wd = tempfile.mkdtemp(prefix="fixreplay-")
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
            ok, says = runner.judge(s, "fix", config, text, wd)
            S, _ = runner.symptom_of(s, r.result, ok, text)
            out[role] = {"result": r.result, "seconds": round(el, 1), "ok": ok, "says": says, "symptom": S,
                         "matched": all_matched(p, r.proc.stderr, required if role == "replay" else None, r.seen),
                         "valid": r.valid, "misapplied": "; ".join(r.misapplied)[:300]}
            if (r.result != "FINISHED" or not ok) and outputs:
                ns = argparse.Namespace(outputs=outputs)
                runner.keep_output(ns, "%s-%s-fixreplay-%s-%s" % (alt["subject"], config, alt["index"], role),
                                   [exe] + args, r.proc.returncode, r.proc.stdout, r.proc.stderr, wd)
            shutil.rmtree(wd, ignore_errors=True)
    finally:
        os.environ.clear()
        os.environ.update(env0)
    rp, ct = out["replay"], out["control"]
    v = verdict_of(rp, ct)
    row = {"subject": alt["subject"], "config": config, "np": c["np"], "mpi": c["mpi"], "version": "fix",
           "label": s["versions"]["fix"][0], "tool": "stretto", "setting": "fix-replay", "run": alt["index"],
           "result": rp["result"], "seconds": rp["seconds"], "says": rp["says"], "symptom": rp["symptom"],
           "reported": rp["matched"], "failure": "",
           "detail": json.dumps({"alternative": {k: alt[k] for k in ("source", "run", "site", "cls", "level", "pin")},
                                 "replay": rp, "control": ct, "verdict": v}, sort_keys=True)}
    row.update(rows.common(T, seed=alt["seed"], category=v))
    return row


def replay(a):
    import rows
    done = {(r["subject"], r["config"], r["run"]) for r in read_csv(a.out) if not r.get("superseded")}
    alts = [x for x in read_csv(a.alts) if x["pins"] and re.search(a.subjects, x["subject"])
            and re.search(a.configs, x["config"]) and a.min_np <= int(x["np"]) <= a.max_np
            and (x["subject"], x["config"], x["index"]) not in done]
    print("%d alternatives to replay" % len(alts), flush=True)
    fields = None
    for n, alt in enumerate(alts, 1):
        row = replay_one(alt, a.outputs)
        fields = fields or list(row)
        rows.append(a.out, [row], fields)
        d = json.loads(row["detail"])
        print("[%d/%d] %s %s %s (%s): replay %s matched=%s, control %s -> %s" % (
            n, len(alts), alt["subject"], alt["config"], alt["index"], alt["source"], d["replay"]["result"],
            d["replay"]["matched"], d["control"] and d["control"]["result"], row["outcome"]), flush=True)
    return 0


# ------------------------------------------------------------------ summary

def summary(a):
    import campaign as C
    import provenance
    commit = a.commit or provenance.code_commit()
    alts = read_csv(a.alts)
    rows_ = [r for path in a.rows for r in read_csv(path)]
    label = {s: lab for s, _, lab in C.BUGS}
    tables = C.plan_tables()
    kept = C.kept_outputs()
    out = []
    for subject, _, lab in C.BUGS:
        mine = [r for r in rows_ if r["subject"] == subject and not r.get("superseded")]
        mine_alts = [x for x in alts if x["subject"] == subject]
        v = collections.Counter(r["outcome"] for r in mine)
        by_src = collections.Counter()
        for r in mine:
            src = json.loads(r["detail"])["alternative"]["source"]
            by_src["%s:%s" % (src, r["outcome"])] += 1
        bug = collections.Counter()
        nbug = 0
        for cfg, (nrep, vv, moved, d) in C.replays(subject, kept=kept).items():
            if tables.get((subject, cfg)) == "main":
                bug += vv
                nbug += nrep
        out.append({"subject": subject, "label": lab, "fix_alternatives": len([x for x in mine_alts if x["pins"]]),
                    "fix_no_pin": len([x for x in mine_alts if not x["pins"]]), "fix_replayed": len(mine),
                    "fix_like_control": v["like-control"], "fix_changed": v["changed"],
                    "fix_not_realised": v["not-realised"], "fix_inconclusive": v["inconclusive"],
                    "fix_by_source": ";".join("%s=%d" % kv for kv in sorted(by_src.items())),
                    "bug_replayed": nbug, "bug_confirmed": bug["confirmed"], "bug_not_confirmed": bug["not-confirmed"],
                    "bug_inconclusive": bug["inconclusive"], "commit": commit})
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(out[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    for r in out:
        print("%-11s fix: %3s alternatives (%s no pin), replayed %3s: like control %3s, changed %2s, not realised %2s, "
              "inconclusive %2s | bug: %3s replayed, %3s confirmed" % (
                  r["subject"], r["fix_alternatives"], r["fix_no_pin"], r["fix_replayed"], r["fix_like_control"],
                  r["fix_changed"], r["fix_not_realised"], r["fix_inconclusive"], r["bug_replayed"], r["bug_confirmed"]))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("pick")
    k.add_argument("--traces", required=True)
    k.add_argument("--out", required=True)
    k.add_argument("--subjects", default=".")
    k.add_argument("--jobs", type=int, default=1)
    r = sub.add_parser("replay")
    r.add_argument("--alts", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--subjects", default=".")
    r.add_argument("--configs", default=".")
    r.add_argument("--max-np", type=int, default=1 << 20)
    r.add_argument("--min-np", type=int, default=0)
    r.add_argument("--outputs", default="")
    s = sub.add_parser("summary")
    s.add_argument("rows", nargs="+")
    s.add_argument("--alts", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--commit", default="")
    a = p.parse_args(argv)
    return {"pick": pick, "replay": replay, "summary": summary}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
