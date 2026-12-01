#!/usr/bin/env python3
"""Confirm the fast check's acceptances with the generic check on the uniform campaign's kept
traces, whatever their size.

The theorems are proved for the generic check (feasible.check). The report decides steals at
blocking receives, probe alternatives and completion-order alternatives with the fast check
(stretto.fast), whose agreement with the generic check is tested, not proved, and confirms
each fast acceptance with the generic check only on traces of up to report.CROSS_CHECK_LIMIT
records (1 000). The campaign's application traces are larger. This script analyses each kept
trace of the campaign's Stretto rows (experiments/protocol/results/<subject>/stretto-traced.csv,
superseded rows left out) as run.py analysed it, with the subject's classifier and explorer
setting, and with cross_check on: the generic check judges every acceptance of the fast check,
and report.CrossCheckStats records each verdict. --rejections also has the generic check judge
every rejection of the fast check (the report keeps the fast verdict), to count those it would
accept. --bug-only confirms only the acceptances of the steals the subject's classifier names
as the bug, on traces where confirming all of them takes too long: the report is made without
cross_check, and each fast acceptance of such a steal is judged by the generic check afterwards,
at the same threshold (bug_checks).

  experiments/generic_recheck.py run --traces DIR --out FILE.jsonl [--jobs N] [--timeout S]
      [--subjects RE] [--configs RE] [--versions bug,fix] [--rejections | --bug-only] [--sample N]
  experiments/generic_recheck.py one --subject S --version V --archive A.tar.xz
      [--rejections | --bug-only]
  experiments/generic_recheck.py summary FILE.jsonl ... --traces-csv OUT --subjects-csv OUT

DIR is the campaign's KEEP_TRACES directory (its archives are
DIR/protocol/<subject>/<config>/<version>/<archive>.tar.xz). `run` analyses each trace in a
process of its own, at most --timeout seconds (default 7 200), largest traces first, and appends
one JSON line per trace to FILE.jsonl; a trace already there is skipped, so the same command
resumes. A trace whose analysis does not end in time is a line with status "unfinished", with
the checks made until then (SIGTERM from timeout makes `one` print them).
--sample N takes N traces per subject, configuration and version, drawn with
random.Random("20261201:<subject>:<config>:<version>").

`summary` writes one row per trace and one per subject and version: the items (alternatives,
probes, completion orders) the fast check accepted at some threshold, those whose every
acceptance the generic check confirmed with the same horizon, those it did not (each listed in
the trace's row, `disagreements`), the generic check's seconds on acceptances; with
--rejections, the items the fast check rejected at some threshold where the generic check
accepts, and its seconds on rejections. `bug` is the classifier's count, `same` whether the
findings and that count equal the campaign row's."""
import argparse
import csv
import glob
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "analysis"))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
sys.path.insert(0, os.path.join(ROOT, "experiments", "protocol"))
csv.field_size_limit(1 << 30)
RESULTS = os.path.join(ROOT, "experiments", "protocol", "results")
KINDS = ("steal", "probe", "order")
LISTED = 50          # disagreements listed per trace


def plan(subjects_re: str, versions, sample: int = 0, configs_re: str = "."):
    """The kept traces of the campaign's counted Stretto rows: dicts with subject, config,
    version, run, archive, records, and the row's findings and classifier count."""
    out = []
    for path in sorted(glob.glob(os.path.join(RESULTS, "*", "stretto-traced.csv"))):
        subject = os.path.basename(os.path.dirname(path))
        if not re.search(subjects_re, subject):
            continue
        groups = {}
        with open(path) as fh:
            for row in csv.DictReader(fh):
                if row["superseded"] or row["version"] not in versions or not re.search(configs_re, row["config"]):
                    continue
                d = json.loads(row["detail"]) if row["detail"] else {}
                if "archive" not in d or "records" not in d:
                    continue            # no trace, or no analysis: nothing to recheck
                groups.setdefault((row["config"], row["version"]), []).append(dict(
                    subject=subject, config=row["config"], version=row["version"], run=row["run"],
                    archive=d["archive"], records=d["records"], findings=d.get("findings", ""),
                    bug=d.get("bug"), analyse_s=d.get("analyse_s")))
        for (config, version), rows in sorted(groups.items()):
            if sample and len(rows) > sample:
                rows = random.Random(f"20261201:{subject}:{config}:{version}").sample(rows, sample)
            out.extend(rows)
    return out


def archive_path(traces: str, r: dict) -> str:
    return os.path.join(traces, "protocol", r["subject"], r["config"], r["version"], r["archive"] + ".tar.xz")


def one(a) -> int:
    """One trace: the report with every fast verdict recorded, as one JSON line on stdout."""
    from stretto import trace
    from stretto.report import CrossCheckStats, analyze
    import subjects as subjects_mod
    s = subjects_mod.subjects()[a.subject]
    d = tempfile.mkdtemp(prefix="generic-recheck-")
    try:
        with tarfile.open(a.archive) as tf:
            tf.extractall(d, filter="data")
        subdirs = [os.path.join(d, x) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]
        t = trace.load(subdirs[0] if subdirs else d)
        stats = CrossCheckStats(rejections=a.rejections)
        records = sum(len(v) for v in t.ranks.values())
        t0 = time.monotonic()

        def unfinished(signum, frame):
            # the time cap: the checks made so far, then out
            print(json.dumps({"records": records, "seconds": round(time.monotonic() - t0, 1), "status": "unfinished",
                              "rejections": a.rejections, "tally": tally(list(stats.checks))}), flush=True)
            shutil.rmtree(d, ignore_errors=True)
            os._exit(124)
        signal.signal(signal.SIGTERM, unfinished)
        rep = analyze(t, with_sp=s["sp"], cross_check=not a.bug_only, cross_stats=stats)
        cls = s["stretto"][a.version] if isinstance(s["stretto"], dict) else s["stretto"]
        found = cls(t, rep)
        bug = len(found)
        extra = {}
        if a.bug_only:
            stats, extra = bug_checks(t, stats, found)
        el = time.monotonic() - t0
    finally:
        shutil.rmtree(d, ignore_errors=True)
    counts = {}
    for f in rep.findings:
        k = "%s/%s" % (f.cls, f.level)
        counts[k] = counts.get(k, 0) + 1
    print(json.dumps({"records": sum(len(v) for v in t.ranks.values()), "seconds": round(el, 1),
                      "status": "complete" if not rep.degraded else "degraded: " + ",".join(x for x, _ in rep.degraded),
                      "findings": ";".join("%s=%d" % kv for kv in sorted(counts.items())), "bug": bug,
                      "rejections": a.rejections, "bug_only": a.bug_only, **extra, "tally": tally(stats.checks)}))
    return 0


def bug_checks(t, stats, found):
    """The fast acceptances in stats of the steals that the classifier's findings found name,
    each judged again by the fast check, for its horizon, and by the generic check at the same
    threshold: a CrossCheckStats of those checks, and how many of the findings' steals the fast
    check accepted somewhere (the others the report judged with the generic check itself)."""
    from stretto import fast
    from stretto.feasible import check
    from stretto.matching import candidates_full
    from stretto.report import CrossCheckStats
    pairs = {(f.recv, f.send) for f in found if f.recv is not None and f.send is not None and f.probe is None}
    alts = candidates_full(t, fast.Observed(t, None).reaches)[0]     # as report.analyze enumerates them
    ix = t.fast_indexes()
    obs, out, fast_pairs = {}, CrossCheckStats(), set()
    for kind, item, B, ok, _, _, _ in stats.checks:
        if kind != "steal" or not ok:
            continue
        index, what = item.split(" ", 1)
        alt = alts[int(index[1:])]
        if what != alt.describe(t):
            raise SystemExit("HARNESS-ERROR: the alternatives are not the report's (%s, %s)" % (item, alt.describe(t)))
        if (alt.recv, alt.send) not in pairs:
            continue
        fast_pairs.add((alt.recv, alt.send))
        ob = obs.get(B)
        if ob is None:
            ob = obs[B] = fast.Observed(t, B, ix)
        fv = ob.check_alternative(alt)
        t0 = time.perf_counter()
        g = check(t, alt.M, alt.changed, B, "L1")
        out.add(kind, item, B, fv, g, time.perf_counter() - t0)
    return out, {"bug_steals": len(pairs), "bug_steals_fast": len(fast_pairs)}


def run(a) -> int:
    import concurrent.futures as cf
    todo = plan(a.subjects, a.versions.split(","), a.sample, a.configs)
    done = set()
    if os.path.exists(a.out):
        with open(a.out) as fh:
            for line in fh:
                x = json.loads(line)
                done.add((x["subject"], x["config"], x["version"], x["archive"]))
    todo = [r for r in todo if (r["subject"], r["config"], r["version"], r["archive"]) not in done]
    todo.sort(key=lambda r: -r["records"])
    print(f"{len(todo)} traces to analyse ({len(done)} done)", flush=True)

    def job(r):
        cmd = [sys.executable, os.path.abspath(__file__), "one", "--subject", r["subject"], "--version", r["version"],
               "--archive", archive_path(a.traces, r)] + (["--rejections"] if a.rejections else []) + \
              (["--bug-only"] if a.bug_only else [])
        t0 = time.monotonic()
        try:
            p = subprocess.run(["/usr/bin/timeout", "-k", "10", str(a.timeout)] + cmd, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, universal_newlines=True)
            el = time.monotonic() - t0
            if p.returncode == 124 or (p.returncode in (137, -9) and el >= a.timeout):
                try:
                    res = json.loads(p.stdout.strip().splitlines()[-1])
                except (ValueError, IndexError):
                    res = {"status": "unfinished", "seconds": round(el, 1)}
            elif p.returncode != 0:
                res = {"status": "failed rc=%d: %s" % (p.returncode, (p.stderr.strip().splitlines() or [""])[-1][:300]),
                       "seconds": round(el, 1)}
            else:
                res = json.loads(p.stdout.strip().splitlines()[-1])
        except Exception as e:      # noqa: BLE001 - recorded, the other traces go on
            res = {"status": "failed: %s" % e, "seconds": round(time.monotonic() - t0, 1)}
        res["wall"] = round(time.monotonic() - t0, 1)
        return r, res

    with cf.ThreadPoolExecutor(a.jobs) as ex, open(a.out, "a") as out:
        for n, fut in enumerate(cf.as_completed([ex.submit(job, r) for r in todo]), 1):
            r, res = fut.result()
            out.write(json.dumps({**{k: r[k] for k in ("subject", "config", "version", "run", "archive")},
                                  "campaign_records": r["records"], "campaign_findings": r["findings"],
                                  "campaign_bug": r["bug"], "campaign_analyse_s": r["analyse_s"], **res}) + "\n")
            out.flush()
            print(f"[{n}/{len(todo)}] {r['subject']} {r['config']} {r['version']} {r['archive']}: "
                  f"{res['status']} {res.get('seconds')} s", flush=True)
    return 0


def tally(checks):
    """The checks of report.CrossCheckStats, per kind: the items the fast check accepted somewhere, confirmed, disagreeing (generic
    rejects / another horizon), the checks behind them, the generic seconds on acceptances;
    the items it rejected somewhere, those of them the generic check accepts, and seconds;
    then the first LISTED disagreements on acceptances and on rejections, and how many."""
    items = {}
    for kind, item, B, fast, gen, same, sec in checks:
        items.setdefault((kind, item), []).append((B, fast, gen, same, sec))
    c = {k: dict(accepted=0, confirmed=0, disagree=0, generic_rejects=0, other_horizon=0, unchecked=0,
                 checks_accepted=0, checks_disagree=0, generic_s=0.0, rejected=0, rejected_checked=0,
                 rejected_generic_accepts=0, checks_rejected=0, rejection_generic_s=0.0) for k in KINDS}
    dis, rdis = [], []
    for (kind, item), vs in items.items():
        x = c[kind]
        acc = [v for v in vs if v[1]]
        rej = [v for v in vs if not v[1]]
        if acc:
            x["accepted"] += 1
            x["checks_accepted"] += len(acc)
            x["generic_s"] += sum(v[4] for v in acc)
            bad = [v for v in acc if not v[3]]
            if any(v[2] is None for v in acc):
                x["unchecked"] += 1
            elif bad:
                x["disagree"] += 1
                x["checks_disagree"] += len(bad)
                x["generic_rejects" if any(v[2] is False for v in bad) else "other_horizon"] += 1
                dis.append({"kind": kind, "item": item, "B": ["inf" if v[0] is None else v[0] for v in bad],
                            "generic": ["rejects" if v[2] is False else "another horizon" for v in bad]})
            else:
                x["confirmed"] += 1
        if rej:
            x["rejected"] += 1
            x["checks_rejected"] += len(rej)
            x["rejection_generic_s"] += sum(v[4] for v in rej)
            if all(v[2] is not None for v in rej):
                x["rejected_checked"] += 1
            wrong = [v for v in rej if v[2]]
            if wrong:
                x["rejected_generic_accepts"] += 1
                rdis.append({"kind": kind, "item": item, "B": ["inf" if v[0] is None else v[0] for v in wrong]})
    return c, dis[:LISTED], rdis[:LISTED], len(dis), len(rdis)


TRACE_COLS = ["subject", "config", "version", "run", "archive", "records", "status", "seconds", "campaign_analyse_s",
              "findings", "bug", "campaign_bug", "same", "rejections"]
SUM_COLS = ["accepted", "confirmed", "disagree", "generic_rejects", "other_horizon", "unchecked", "checks_accepted",
            "checks_disagree", "generic_s", "rejected", "rejected_checked", "rejected_generic_accepts",
            "checks_rejected", "rejection_generic_s"]


def summary(a) -> int:
    import provenance
    commit = a.commit or provenance.code_commit()
    rows = []
    for path in a.inputs:
        with open(path) as fh:
            rows.extend(json.loads(line) for line in fh)
    trace_rows, per = [], {}
    for x in sorted(rows, key=lambda x: (x["subject"], x["version"], x["config"], int(x["run"]), x["archive"])):
        finished = "tally" in x and x["status"] != "unfinished"
        c, dis, rdis, _, _ = x["tally"] if "tally" in x else ({k: {} for k in KINDS}, [], [], 0, 0)
        tot = {k: sum(c[kd].get(k, 0) for kd in KINDS) for k in SUM_COLS}
        same = finished and x["findings"] == x["campaign_findings"] and x["bug"] == x["campaign_bug"]
        tr = {k: x.get(k, "") for k in TRACE_COLS}
        tr.update(records=x.get("records", x["campaign_records"]), same=same if finished else "",
                  rejections=x.get("rejections", ""))
        for k in SUM_COLS:
            tr[k] = round(tot[k], 2) if "tally" in x else ""
        for kd in KINDS:
            tr[f"{kd}_accepted"] = c[kd].get("accepted", "")
            tr[f"{kd}_disagree"] = c[kd].get("disagree", "")
        tr["disagreements"] = json.dumps(dis) if dis else ""
        tr["rejection_disagreements"] = json.dumps(rdis) if rdis else ""
        tr["commit"] = commit
        trace_rows.append(tr)
        g = per.setdefault((x["subject"], x["version"]), dict(subject=x["subject"], version=x["version"], traces=0,
                                                               finished=0, unfinished=0, failed=0, records_max=0,
                                                               same=0, seconds=0.0, wall=0.0,
                                                               rejection_traces=0, unfinished_accepted=0,
                                                               unfinished_confirmed=0, unfinished_disagree=0,
                                                               **{k: 0 for k in SUM_COLS}))
        g["traces"] += 1
        g["wall"] += x.get("wall", 0) or 0
        g["records_max"] = max(g["records_max"], x.get("records", x["campaign_records"]) or 0)
        if finished:
            g["finished"] += 1
            g["same"] += bool(same)
            g["seconds"] += x["seconds"]
            g["rejection_traces"] += bool(x.get("rejections"))
            for k in SUM_COLS:
                g[k] += tot[k]
        elif x["status"] == "unfinished":
            g["unfinished"] += 1
            for k in ("accepted", "confirmed", "disagree"):   # before the cap
                g["unfinished_" + k] += tot[k] if "tally" in x else 0
        else:
            g["failed"] += 1
    cols = list(trace_rows[0]) if trace_rows else []
    with open(a.traces_csv, "w", newline="") as fh:
        w = csv.DictWriter(fh, cols, lineterminator="\n")
        w.writeheader()
        w.writerows(trace_rows)
    sub_cols = ["subject", "version", "traces", "finished", "unfinished", "failed", "records_max", "same", "seconds",
                "wall", "rejection_traces"] + SUM_COLS + ["unfinished_accepted", "unfinished_confirmed",
                                                          "unfinished_disagree", "commit"]
    with open(a.subjects_csv, "w", newline="") as fh:
        w = csv.DictWriter(fh, sub_cols, lineterminator="\n")
        w.writeheader()
        for g in per.values():
            w.writerow({**{k: round(v, 1) if isinstance(v, float) else v for k, v in g.items()}, "commit": commit})
    for g in per.values():
        print(f"{g['subject']:<11} {g['version']:<4} traces {g['traces']:>4} unfinished {g['unfinished']:>3} "
              f"failed {g['failed']:>3} same {g['same']:>4} | accepted {g['accepted']:>7} confirmed {g['confirmed']:>7} "
              f"disagree {g['disagree']:>3} unchecked {g['unchecked']:>3} generic {g['generic_s']:>9.1f} s | "
              f"rejected {g['rejected']:>7} checked {g['rejected_checked']:>7} generic accepts {g['rejected_generic_accepts']:>3}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--traces", required=True, help="the campaign's KEEP_TRACES directory")
    r.add_argument("--out", required=True)
    r.add_argument("--jobs", type=int, required=True)
    r.add_argument("--timeout", type=int, default=7200)
    r.add_argument("--subjects", default=".")
    r.add_argument("--configs", default=".")
    r.add_argument("--versions", default="bug")
    r.add_argument("--rejections", action="store_true")
    r.add_argument("--bug-only", action="store_true")
    r.add_argument("--sample", type=int, default=0)
    o = sub.add_parser("one")
    o.add_argument("--subject", required=True)
    o.add_argument("--version", required=True)
    o.add_argument("--archive", required=True)
    o.add_argument("--rejections", action="store_true")
    o.add_argument("--bug-only", action="store_true")
    s = sub.add_parser("summary")
    s.add_argument("inputs", nargs="+")
    s.add_argument("--traces-csv", required=True)
    s.add_argument("--subjects-csv", required=True)
    s.add_argument("--commit", default="", help="the commit of the code that ran (default: provenance.py's)")
    a = p.parse_args(argv)
    return {"run": run, "one": one, "summary": summary}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
