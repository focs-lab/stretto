#!/usr/bin/env python3
"""One table across every bug of the evaluation (a declared addition of 3 Dec 2026, from the
committed tables only): how the bug was found, the level and class of the finding that names
it, how often Stretto's traced runs reveal it in the uniform campaign, and what forced replays
of its alternatives gave, with the reason of every replay that did not confirm.

Sources, all committed:
  how found      docs/findings.md ("How found" of the bug tables; the thread bugs' entries), and
                 the commits that added the new cases (FOUND below quotes them)
  naming finding experiments/results/triage/named.csv (experiments/protocol/triage.py: the
                 classifier's findings on the campaign's traces of the bug) and
                 threads-traces.csv; Uintah's from experiments/protocol/results/uintah (series)
  revealed       experiments/protocol/results/<subject>/stretto-traced.csv (campaign.application,
                 with amendment 35), the main configurations of RULE.md Section 4; the thread bugs'
                 traced-openmpi.csv, the cells where the bug can strike
  replays        results/<subject>/replay.csv (campaign.replays, amendment 35) and
                 results/<app>/replay-after.csv (the thread replays' main mode); MBI's forced
                 replays are not part of the campaign: experiments/results/mbi/replays.csv (E1)

A missing number is written as "-" with the reason in the notes column, never filled in.

  experiments/evidence.py [--out experiments/results/evidence/evidence.csv] [--commit C]
"""
import argparse
import collections
import csv
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
import campaign as C  # noqa: E402

TRIAGE = os.path.join(ROOT, "experiments", "results", "triage")
OUT = os.path.join(ROOT, "experiments", "results", "evidence", "evidence.csv")

# how each bug was found: (category, what docs/findings.md or the commit that added the case says)
HISTORY, NEW, READING, OBSERVED, LABELS = ("from the project's history", "new: how first seen not recorded",
                                           "by reading first", "by Stretto's observed class, no report",
                                           "suite label")
FOUND = {
    "hypre": (HISTORY, "documented, fixed in 2.11.0"),
    "npbmg": (HISTORY, "documented, fixed in 3.2.1 (NPB changelog)"),
    "dealii": (HISTORY, "documented, fixed (PR 12363)"),
    "dealii8929": (HISTORY, "documented (issue 8929), fixed in f9ea3396"),
    "cabana": (HISTORY, "documented, fixed by PR 835"),
    "stempy": (HISTORY, "documented, fixed in 3.3.6"),
    "mfem332": (HISTORY, "documented, fixed in 3.4"),
    "lammps": (HISTORY, "documented, fixed in March 2017"),
    "hypre3": (NEW, "new, Oct 2026; commit e3d3933 adds the case as traced clean runs and replays of every "
                    "probe alternative"),
    "superlu3d": (NEW, "new, Oct 2026; 'found and verified outside the repository' (commit 5b47a44)"),
    "qeelph": (NEW, "new, Oct 2026; 'found and verified outside the repository' (commit bcec4e5)"),
    "slate": (READING, "found by reading the tag ranges of unordered tasks; predicted from clean traces once "
                       "the tracer followed tasks"),
    "dlaf": (READING, "found by reading the tags of operations posted as independent pika tasks; predicted "
                      "since milestone F"),
    "parsec": (READING, "found by reading which threads call MPI; predicted since milestone F"),
    "uintah": (OBSERVED, "observed: every trace shows two threads' concurrent MPI_Allreduce "
                         "(2-thread-collective); an earlier fix (fefdd7d) was reverted, no issue mentions it"),
    "mbi": (LABELS, "65 erroneous and 50 correct programs labelled by the suite"),
}
APPS = (("HYPRE 3.2.0 ParaSails levels", ("petsc", "hypre3")), ("SuperLU_DIST 9.3.1 3D solve", ("superlu3d",)),
        ("QE elph_prt spins", ("qeelph",)), ("HYPRE 2.10.1 ParaSails", ("hypre",)), ("NPB MG 2.4.1", ("npbmg",)),
        ("deal.II 9.3.0-rc1 RPE", ("dealii",)), ("deal.II NBX (8929)", ("dealii8929",)), ("Cabana (PR 835)", ("cabana",)),
        ("stempy 3.3.5", ("stempy",)), ("MFEM 3.3.2 groups", ("mfem332",)), ("LAMMPS (March 2017)", ("lammps",)))
THREADS = (("SLATE CALU tags", "slate"), ("DLA-Future copy tags", "dlaf"), ("PaRSEC reshape tags", "parsec"))


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def app_reason(r):
    """Why a replay row of an application did not confirm, by replays.py's rule."""
    d = json.loads(r["detail"] or "{}")
    rp, ct = d.get("replay") or {}, d.get("control") or {}
    if rp.get("misapplied") or ct.get("misapplied"):
        return "a pin fell on another operation"
    if "KILLED" in (rp.get("result"), ct.get("result")):
        return "killed at the memory limit"
    if rp.get("matched") and rp.get("symptom"):
        what = {"TIMEOUT": "hung", "FINISHED": "wrong"}.get(ct.get("result"), "failed (%s)" % ct.get("result"))
        return "control %s" % what
    if not rp.get("matched"):
        return "replay's pins not matched"
    return "replay ran correctly"


def thread_reason(r):
    """Why a thread replay did not confirm, by replay_verdicts.verdict's order."""
    if r.get("misapplied") or r.get("control_misapplied"):
        return "a lock or chain pin misapplied"
    if r.get("diverged") or r.get("control_diverged"):
        return "replay or control left the recorded order"
    if r.get("control") != "FINISHED" and r.get("control") != "APP-ERROR:1":
        return "control did not finish (%s)" % r.get("control")
    if r.get("control_matched") != "True":
        return "control's pins not matched"
    if r.get("matched") != "True":
        return "replay's pins not matched"
    return "control as wrong as the replay"


def fmt_counter(c):
    return "; ".join("%s %d" % kv for kv in c.most_common()) if c else ""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", default=OUT)
    p.add_argument("--commit", default="")
    p.add_argument("--triage", default=TRIAGE, help="the directory of triage.py's tables")
    a = p.parse_args(argv)
    import provenance
    commit = a.commit or provenance.code_commit()
    tables = C.plan_tables()
    named = read_csv(os.path.join(a.triage, "named.csv"))
    kept = C.kept_outputs()
    rows = []
    for title, subjects in APPS:
        cat, how = FOUND[subjects[-1]]
        k = n = fk = fn = 0
        cls = collections.Counter()
        replayed, verdicts, reasons, notes = 0, collections.Counter(), collections.Counter(), []
        for s in subjects:
            cells = C.application(s, kept=kept)
            for (cfg, ver, tool, setting), c in cells.items():
                if tool != "stretto" or setting != "traced" or tables.get((s, cfg)) != "main":
                    continue
                if ver == "bug":
                    k, n = k + c.k, n + c.n
                else:
                    fk, fn = fk + c.k, fn + c.n
            for r in named:
                if r["subject"] == s and r["table"] == "main":
                    cls["%s@%s" % (r["class"], r["level"])] += int(r["findings"])
            for cfg, (nrep, v, moved, d) in C.replays(s, kept=kept).items():
                if tables.get((s, cfg)) != "main":
                    continue
                replayed += nrep
                verdicts += v
                if moved:
                    notes.append("%s %s: %d replay verdicts moved by amendment 35" % (s, cfg, moved))
            for r in C.read("%s/replay" % s):
                if r.get("setting") != "replay" or tables.get((s, r["config"])) != "main":
                    continue
                v35 = C.verdict35(r, kept)
                final = v35 or r["outcome"]
                if final != "confirmed":
                    # a verdict amendment 35 kept unconfirmed is explained by the raw row, and marked
                    reasons["%s: %s%s" % (final, app_reason(r), " (amendment 35)" if v35 and v35 != r["outcome"] else "")] += 1
        if not replayed:
            notes.append("no forced replay: the finding (an observed send cycle below the eager limit) has no pin; "
                         "the eager-limit-0 row is the campaign's check" if subjects == ("lammps",) else "no replay rows")
        rows.append({"bug": title, "subjects": "+".join(subjects), "found": cat, "found_detail": how,
                     "naming_findings": fmt_counter(cls) or "-",
                     "stretto_revealed": "%d/%d" % (k, n), "stretto_fix_revealed": "%d/%d" % (fk, fn),
                     "replayed": replayed or "-", "confirmed": verdicts["confirmed"] if replayed else "-",
                     "not_confirmed": verdicts["not-confirmed"] if replayed else "-",
                     "inconclusive": verdicts["inconclusive"] if replayed else "-",
                     "reasons": fmt_counter(reasons), "replay_source": "campaign, main configurations",
                     "notes": "; ".join(notes), "commit": commit})
    # the thread bugs
    trt = read_csv(os.path.join(a.triage, "threads-traces.csv"))
    for title, app in THREADS:
        cat, how = FOUND[app]
        cells = C.thread_cells(os.path.join(C.RESULTS, app, "traced-openmpi.csv"), C.cell_variant)
        k = n = fk = fn = 0
        for (cell, variant), c in cells.items():
            if (app, cell) in CONTROLS:
                fk, fn = fk + c.k, fn + c.n          # control cells count with the fixes: no bug there
            elif variant == "plain":
                k, n = k + c.k, n + c.n
            else:
                fk, fn = fk + c.k, fn + c.n
        cls = collections.Counter()
        for r in trt:
            if r["subject"] == app and r["version"] == "plain" and r["control"] == "False":
                for part in filter(None, r["by_class"].split(";")):
                    kind, m = part.rsplit("=", 1)
                    if kind.split("/")[0] in RECEIVE and kind.endswith("/L1"):
                        cls[kind.replace("/", "@")] += int(m)
        nalt, v, nrep, rc = C.thread_replays(os.path.join(C.RESULTS, app, "replay-after.csv"))
        reasons = collections.Counter()
        by_alt = collections.defaultdict(list)
        for r in C.read("%s/replay-after" % app):
            by_alt[r["index"]].append(r)
        for idx, rs in by_alt.items():
            if rs[0].get("alternative_verdict") != "confirmed":
                reasons["%s: %s" % (rs[0].get("alternative_verdict"),
                                    collections.Counter(thread_reason(r) for r in rs).most_common(1)[0][0])] += 1
        rows.append({"bug": title, "subjects": app, "found": cat, "found_detail": how,
                     "naming_findings": fmt_counter(cls) or "-",
                     "stretto_revealed": "%d/%d" % (k, n), "stretto_fix_revealed": "%d/%d" % (fk, fn),
                     "replayed": nalt, "confirmed": v["confirmed"], "not_confirmed": v["not-confirmed"],
                     "inconclusive": v["inconclusive"] + v["realised"],
                     "reasons": fmt_counter(reasons),
                     "replay_source": "campaign, gate mode 'after', alternatives (two replays each; %d of %d replays "
                                      "confirmed)" % (rc, nrep),
                     "notes": ("realised without the symptom's check: %d" % v["realised"]) if v["realised"] else "",
                     "commit": commit})
    # Uintah: observed, no traced block in the campaign
    cat, how = FOUND["uintah"]
    plain = fixed = None
    for mpi in ("openmpi", "mpich"):
        for (cell, build), c in C.thread_cells(os.path.join(C.RESULTS, "uintah", "series-%s.csv" % mpi), C.uintah_key).items():
            # the mpi-scheduler cell runs no threads: a control (tables.py, _camp_threads)
            tgt = "plain" if build == "plain" and "mpi-scheduler" not in cell else "fixed"
            if tgt == "plain":
                plain = c if plain is None else plain + c
            else:
                fixed = c if fixed is None else fixed + c
    rows.append({"bug": "Uintah concurrent Allreduce", "subjects": "uintah", "found": cat, "found_detail": how,
                 "naming_findings": "2-thread-collective@observed",
                 "stretto_revealed": "-", "stretto_fix_revealed": "-", "replayed": "-", "confirmed": "-",
                 "not_confirmed": "-", "inconclusive": "-", "reasons": "",
                 "replay_source": "",
                 "notes": "observed, not predicted: the campaign has no traced block (RULE.md Section 4); untraced "
                          "runs show the symptom in %d of %d plain-build runs with threads, %d of %d with the fix or without threads"
                          % (plain.k, plain.n, fixed.k, fixed.n),
                 "commit": commit})
    # MBI
    cat, how = FOUND["mbi"]
    ps = C.passes(C.suite_rows("mbi", "openmpi", "stretto-traced", "stretto"))
    tp = [C.confusion(rs)["tp"] for rs in ps.values()]
    fp = [C.confusion(rs)["fp"] for rs in ps.values()]
    lev = collections.Counter()
    for rs in ps.values():
        for r in rs:
            if C.erroneous(r) and r["outcome"] in C.REVEALED:
                lev[r["outcome"]] += 1
    l2 = [C.confusion(rs)["tp"] for rs in C.passes(C.suite_rows("mbi", "openmpi", "stretto-L2", "stretto")).values()]
    e1 = read_csv(os.path.join(ROOT, "experiments", "results", "mbi", "replays.csv"))
    ev = collections.Counter(r["verdict"] for r in e1)
    er = collections.Counter("%s: control %s" % (r["verdict"], r["control"]) for r in e1 if r["verdict"] != "confirmed")
    rows.append({"bug": "MBI (65 erroneous programs)", "subjects": "mbi", "found": cat, "found_detail": how,
                 "naming_findings": "any error class; per pass: L1 prediction %d, observed %d (mean over %d passes)"
                                    % (round(lev["predicted"] / len(ps)), round(lev["observed-reported"] / len(ps)), len(ps)),
                 "stretto_revealed": "%d-%d of 65 per pass at L1; %d-%d with L2 by re-execution"
                                     % (min(tp), max(tp), min(l2), max(l2)),
                 "stretto_fix_revealed": "%d-%d false reports of 50 per pass" % (min(fp), max(fp)),
                 "replayed": len(e1), "confirmed": ev["confirmed"], "not_confirmed": ev["not-confirmed"],
                 "inconclusive": ev["inconclusive"], "reasons": fmt_counter(er),
                 "replay_source": "outside the campaign: E1, experiments/results/mbi/replays.csv (commit %s)"
                                  % (e1[0]["commit"] if e1 else "-"),
                 "notes": "n/a verdicts: %d" % ev["n/a"] if ev["n/a"] else "", "commit": commit})
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print("| bug | found | naming finding | Stretto bug / fix | replays: confirmed / not / inconclusive | reasons |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        print("| %s | %s | %s | %s / %s | %s: %s / %s / %s | %s |" % (
            r["bug"], r["found"], r["naming_findings"], r["stretto_revealed"], r["stretto_fix_revealed"], r["replayed"],
            r["confirmed"], r["not_confirmed"], r["inconclusive"], r["reasons"] or r["notes"]))
    benign(os.path.join(os.path.dirname(a.out), "benign-replays.csv"), commit)
    return 0


# Forced replays of alternatives that are not the bug, made before the campaign by the subjects'
# committed scripts (experiments/<subject>/predict.py, scout.py): what the confirmation step of a
# triage would do with a false lead. (file, version, kinds replayed, how "like its control" is read)
BENIGN = (("hypre/predict.csv", "2.10.1", ("same",), "residual"),
          ("hypre/predict-2.11.0.csv", "2.11.0 (fix)", ("same",), "residual"),
          ("hypre3/predict.csv", "3.2.0", ("same", "other"), "residual"),
          ("hypre3/predict-fix.csv", "3.2.0 with the fix", ("same", "other"), "residual"),
          ("petsc/predict.csv", "3.2.0 under PETSc ex2", ("cross-tag", "same"), "differs"),
          ("dealii/predict-9.3.0-rc1.csv", "9.3.0-rc1", ("same",), "differs"),
          ("dealii/predict-9.3.0.csv", "9.3.0 (fix)", ("same",), "differs"),
          ("superlu3d/tags-9f7c819-barrier-mpich-blk8x10-2x3x1.csv", "9f7c819 with the barrier, MPICH", ("tag",), "ok"),
          ("superlu3d/tags-9f7c819-barrier-openmpi-blk8x10-2x3x1.csv", "9f7c819 with the barrier, Open MPI", ("tag",), "ok"))


def benign(out, commit):
    """benign-replays.csv: per file, the replays of non-bug alternatives and how many ran like their
    control (finished, every pin matched, the control finished, and the same residual, the same
    output, or a correct x)."""
    rows = []
    for path, version, kinds, how in BENIGN:
        rs = [r for r in read_csv(os.path.join(ROOT, "experiments", "results", path)) if r.get("kind") in kinds]
        like = other = 0
        for r in rs:
            base = r["replay"] == "FINISHED" and r["matched"] == "True" and r["control"] == "FINISHED"
            if how == "residual":
                ok = base and r["residual"] == r["control_residual"]
            elif how == "differs":
                ok = base and r["differs_control"] == "False"
            else:
                ok = base and r["replay_ok"] == "True" and r["control_ok"] == "True"
            like += ok
            other += not ok
        rows.append({"subject": path.split("/")[0], "version": version, "file": "experiments/results/" + path,
                     "kinds": "+".join(kinds), "replays": len(rs), "like_control": like, "other": other,
                     "rows_commit": ";".join(sorted({r.get("commit", "") for r in rs})), "commit": commit})
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print("benign replays %-10s %-36s %-14s %5d, like their control %5d" % (
            r["subject"], r["version"], r["kinds"], r["replays"], r["like_control"]))


CONTROLS = {("slate", "square-2x2"), ("slate", "wide-2x2-1thread"), ("slate", "mt9-2x2"), ("slate", "partial-2x2"),
            ("dlaf", "2x2-offset-jitter"), ("dlaf", "2x1-offset-1thread"), ("parsec", "vp1-mt"),
            ("parsec", "vp2-serialized")}
RECEIVE = tuple("1" + c for c in "abcdef")

if __name__ == "__main__":
    sys.exit(main())
