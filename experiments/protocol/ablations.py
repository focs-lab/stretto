#!/usr/bin/env python3
"""Ablations of the analysis on the uniform campaign's kept traces (a declared addition of 5 Dec
2026, made after the campaign; no program is run again): which part of the analysis each bug's
naming finding needs, and what leaving the part out costs.

Every kept trace of a main configuration (experiments/protocol/results/<subject>/stretto-traced.csv,
superseded rows left out) is analysed again as run.py analysed it, with the subject's explorer
setting and classifier (`campaign`), and then under each ablation; the classifier counts the
findings that name the bug in each report, as RULE.md, Section 3 counts F:

  campaign   analyze(t, with_sp=<the subject's setting>): the campaign's own report
  l1         level L1 only: the report without SP (analyze(t, with_sp=False)), its findings at
             level L1 kept and every other level (observed, L1+SP) left out
  nosp       without the single-path explorer: analyze(t, with_sp=False), every level kept. Only
             Cabana's setting has SP, so for the other subjects this is the campaign's report
  b0, binf   without thresholds: the eager threshold B fixed at 0 (every standard send waits for
             its receive) or at infinity (every send buffered). A finding survives when the range
             of thresholds its report states (Finding.B) holds the fixed B; the campaign's report
             judges every finding's profile over the trace's breakpoints, so this is the report an
             analysis at that one threshold makes. A finding that states no range (none depends on
             B) survives both
  noreads    without read bounds: the campaign's analysis takes none (run.py passes no `reads`,
             and no first-read map exists for the applications), so this is the campaign's report;
             the row says so rather than being left out
  generic    the generic check (feasible.check) instead of the indexed one: analyze(t, with_sp=...,
             generic=True), on a seeded sample of traces per configuration and version (it is
             slower), each within --generic-timeout seconds

  ablations.py run --traces DIR --out FILE.jsonl --jobs N [--timeout S] [--subjects RE]
      [--configs RE] [--versions bug,fix] [--generic-sample N] [--generic-timeout S]
  ablations.py one --subject S --version V --archive A.tar.xz [--generic]
  ablations.py summary FILE.jsonl ... --outdir DIR [--commit C]

DIR is the campaign's KEEP_TRACES directory (DIR/protocol/<subject>/<config>/<version>/<archive>.tar.xz).
`run` resumes: a trace and mode already in FILE.jsonl are skipped. `summary` writes traces.csv
(one row per trace and ablation: the classifier's count, the predicted findings, the seconds)
and summary.csv (per bug, version and ablation: traces, traces whose report names the bug,
predicted findings and seconds per trace), each row with the commit of this code."""
import argparse
import collections
import concurrent.futures as cf
import csv
import dataclasses
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "analysis"))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
sys.path.insert(0, os.path.join(ROOT, "experiments", "protocol"))
csv.field_size_limit(1 << 30)

MODES = ("campaign", "l1", "nosp", "b0", "binf", "noreads", "generic")
PREDICTED = ("L1", "L1+SP", "L1+L", "L2")


def holds_at(B: str, at):
    """Whether a finding's stated range of thresholds B (Finding.B: "any B", "B >= 64", "B < 4",
    "B in 0,64,inf", "B=0,128", "only with infinite buffering", "never", or "") holds the
    threshold at (an int, or None for infinity); None when B is not in a known form."""
    s = (B or "").strip()
    if not s:
        return True
    if s == "never":
        return False
    if s == "any B":
        return True
    if s == "only with infinite buffering":
        return at is None
    m = re.fullmatch(r"B >= (\d+)", s)
    if m:
        return at is None or at >= int(m.group(1))
    m = re.fullmatch(r"B < (.+)", s)
    if m:
        if at is None:
            return False
        return at < int(m.group(1)) if m.group(1).isdigit() else True    # "the largest message"
    m = re.fullmatch(r"B(?: in |=)(.+)", s)
    if m:
        vals = [v.strip() for v in m.group(1).split(",")]
        if all(v == "inf" or v.isdigit() for v in vals):
            return ("inf" if at is None else str(at)) in vals
    return None


def _report(rep, keep):
    return dataclasses.replace(rep, findings=[f for f in rep.findings if keep(f)])


def _row(t, rep, cls, seconds):
    found = cls(t, rep)
    return {"named": len(found), "predicted": sum(1 for f in rep.findings if f.level in PREDICTED),
            "findings": len(rep.findings), "seconds": round(seconds, 2),
            "named_levels": ";".join("%s=%d" % kv for kv in sorted(collections.Counter(
                "%s/%s" % (f.cls, f.level) for f in found).items())),
            "status": "complete" if not rep.degraded else "degraded: " + ",".join(x for x, _ in rep.degraded)}


def one(a) -> int:
    """One trace: a JSON line with a row per ablation (or the generic check's alone)."""
    from stretto import trace
    from stretto.report import analyze
    import subjects as subjects_mod
    s = subjects_mod.subjects()[a.subject]
    cls = s["stretto"][a.version] if isinstance(s["stretto"], dict) else s["stretto"]
    d = tempfile.mkdtemp(prefix="ablations-")
    try:
        with tarfile.open(a.archive) as tf:
            tf.extractall(d, filter="data")
        subdirs = [os.path.join(d, x) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]
        t = trace.load(subdirs[0] if subdirs else d)
        out = {"records": sum(len(v) for v in t.ranks.values()), "sp": bool(s["sp"])}
        if a.generic:
            t0 = time.monotonic()
            rep = analyze(t, with_sp=s["sp"], generic=True)
            out["modes"] = {"generic": _row(t, rep, cls, time.monotonic() - t0)}
        else:
            t0 = time.monotonic()
            base = analyze(t, with_sp=s["sp"])
            base_s = time.monotonic() - t0
            if s["sp"]:
                t0 = time.monotonic()
                nosp = analyze(t, with_sp=False)
                nosp_s = time.monotonic() - t0
            else:
                nosp, nosp_s = base, base_s
            unknown = sorted({f.B for f in base.findings if holds_at(f.B, 0) is None})
            modes = {"campaign": _row(t, base, cls, base_s),
                     "l1": _row(t, _report(nosp, lambda f: f.level == "L1"), cls, nosp_s),
                     "nosp": _row(t, nosp, cls, nosp_s),
                     "b0": _row(t, _report(base, lambda f: holds_at(f.B, 0) is not False), cls, base_s),
                     "binf": _row(t, _report(base, lambda f: holds_at(f.B, None) is not False), cls, base_s),
                     "noreads": _row(t, base, cls, base_s)}
            out["modes"] = modes
            out["unknown_B"] = unknown
            out["findings_by_class"] = ";".join("%s=%d" % kv for kv in sorted(collections.Counter(
                "%s/%s" % (f.cls, f.level) for f in base.findings).items()))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(out))
    return 0


def run(a) -> int:
    import generic_recheck as gr
    import campaign as C
    tables = C.plan_tables()
    todo = [r for r in gr.plan(a.subjects, a.versions.split(","), 0, a.configs)
            if tables.get((r["subject"], r["config"])) == "main"]
    jobs = [(r, False) for r in todo]
    if a.generic_sample:
        cells = collections.defaultdict(list)
        for r in todo:
            cells[(r["subject"], r["config"], r["version"])].append(r)
        for (subject, config, version), rs in sorted(cells.items()):
            rs = sorted(rs, key=lambda r: int(r["run"]))
            if len(rs) > a.generic_sample:
                rs = random.Random(f"20261205:{subject}:{config}:{version}").sample(rs, a.generic_sample)
            jobs += [(r, True) for r in rs]
    done = set()
    if os.path.exists(a.out):
        with open(a.out) as fh:
            for line in fh:
                x = json.loads(line)
                done.add((x["subject"], x["config"], x["version"], x["archive"], x["generic"]))
    jobs = [(r, g) for r, g in jobs if (r["subject"], r["config"], r["version"], r["archive"], g) not in done]
    jobs.sort(key=lambda j: (j[1], -(j[0]["analyse_s"] or 0)))
    print(f"{len(jobs)} analyses to make ({len(done)} done)", flush=True)

    def job(r, generic):
        cmd = [sys.executable, os.path.abspath(__file__), "one", "--subject", r["subject"], "--version", r["version"],
               "--archive", gr.archive_path(a.traces, r)] + (["--generic"] if generic else [])
        limit = a.generic_timeout if generic else a.timeout
        t0 = time.monotonic()
        p = subprocess.run(["/usr/bin/timeout", "-k", "10", str(limit)] + cmd, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True)
        if p.returncode == 0:
            res = json.loads(p.stdout.strip().splitlines()[-1])
        elif p.returncode in (124, 137):
            res = {"status": "unfinished", "limit": limit}
        else:
            res = {"status": "failed rc=%d: %s" % (p.returncode, (p.stderr.strip().splitlines() or [""])[-1][:300])}
        res["wall"] = round(time.monotonic() - t0, 1)
        return r, generic, res

    with cf.ThreadPoolExecutor(a.jobs) as ex, open(a.out, "a") as out:
        for n, fut in enumerate(cf.as_completed([ex.submit(job, r, g) for r, g in jobs]), 1):
            r, g, res = fut.result()
            out.write(json.dumps({**{k: r[k] for k in ("subject", "config", "version", "run", "archive")},
                                  "generic": g, "campaign_findings": r["findings"], "campaign_bug": r["bug"],
                                  "campaign_analyse_s": r["analyse_s"], **res}) + "\n")
            out.flush()
            print(f"[{n}/{len(jobs)}] {r['subject']} {r['config']} {r['version']} {r['archive']}"
                  f"{' generic' if g else ''}: {res.get('status', 'ok')} {res.get('wall')} s", flush=True)
    return 0


def _median(xs):
    return round(statistics.median(xs), 2) if xs else ""


def summary(a) -> int:
    import campaign as C
    import provenance
    commit = a.commit or provenance.code_commit()
    label = {s: lab for s, _, lab in C.BUGS}
    order = {s: i for i, (s, _, _) in enumerate(C.BUGS)}
    lines = []
    for path in a.inputs:
        with open(path) as fh:
            lines.extend(json.loads(x) for x in fh)
    tr = []
    for x in sorted(lines, key=lambda x: (order.get(x["subject"], 99), x["config"], x["version"], int(x["run"]), x["generic"])):
        modes = x.get("modes") or {}
        want = ("generic",) if x["generic"] else MODES[:-1]
        for m in want:
            r = modes.get(m)
            tr.append({"subject": x["subject"], "config": x["config"], "version": x["version"], "run": x["run"],
                       "archive": x["archive"], "ablation": m, "records": x.get("records", ""),
                       "status": r["status"] if r else x.get("status", "missing"),
                       "named": r["named"] if r else "", "named_levels": r["named_levels"] if r else "",
                       "predicted": r["predicted"] if r else "", "findings": r["findings"] if r else "",
                       "seconds": r["seconds"] if r else "",
                       "campaign_bug": x["campaign_bug"],
                       "same": (m != "campaign" or (r is not None and r["named"] == x["campaign_bug"]
                                                    and x.get("findings_by_class") == x["campaign_findings"])),
                       "unknown_B": ";".join(x.get("unknown_B") or []), "commit": commit})
    _write(os.path.join(a.outdir, "traces.csv"), tr)
    cells = collections.defaultdict(list)
    for r in tr:
        cells[(r["subject"], r["version"], r["ablation"])].append(r)
    sm = []
    for (subject, version, m), rs in sorted(cells.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1],
                                                                           MODES.index(kv[0][2]))):
        ok = [r for r in rs if r["named"] != ""]
        sm.append({"subject": subject, "label": label.get(subject, subject), "version": version, "ablation": m,
                   "configs": len({r["config"] for r in rs}), "traces": len(rs), "analysed": len(ok),
                   "unfinished": sum(1 for r in rs if r["status"] == "unfinished"),
                   "named_traces": sum(1 for r in ok if int(r["named"]) > 0),
                   "named_median": _median([int(r["named"]) for r in ok]),
                   "predicted_median": _median([int(r["predicted"]) for r in ok]),
                   "seconds_median": _median([float(r["seconds"]) for r in ok]),
                   "seconds_total": round(sum(float(r["seconds"]) for r in ok), 1),
                   "named_levels": ";".join(sorted({lv.split("=")[0] for r in ok for lv in r["named_levels"].split(";") if lv})),
                   "commit": commit})
    _write(os.path.join(a.outdir, "summary.csv"), sm)
    for r in sm:
        if r["version"] == "bug":
            print("%-11s %-8s %3s/%-3s named in %3s  findings %6s  %8s s" % (
                r["subject"], r["ablation"], r["analysed"], r["traces"], r["named_traces"], r["predicted_median"],
                r["seconds_median"]))
    return 0


def _write(path, rows):
    if not rows:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--traces", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--jobs", type=int, required=True)
    r.add_argument("--timeout", type=int, default=7200)
    r.add_argument("--subjects", default=".")
    r.add_argument("--configs", default=".")
    r.add_argument("--versions", default="bug,fix")
    r.add_argument("--generic-sample", type=int, default=0, help="traces per configuration and version for the generic check")
    r.add_argument("--generic-timeout", type=int, default=1800)
    o = sub.add_parser("one")
    o.add_argument("--subject", required=True)
    o.add_argument("--version", required=True)
    o.add_argument("--archive", required=True)
    o.add_argument("--generic", action="store_true")
    s = sub.add_parser("summary")
    s.add_argument("inputs", nargs="+")
    s.add_argument("--outdir", required=True)
    s.add_argument("--commit", default="")
    a = p.parse_args(argv)
    return {"run": run, "one": one, "summary": summary}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
