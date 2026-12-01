"""The uniform campaign's tallies (experiments/protocol/RULE.md) from its committed tables,
experiments/protocol/results/: what experiments/tables.py composes into section E12 of
docs/results.md and into the paper's macros and table bodies.

Every count here comes from the rows that are not superseded (rows.current), with the outcome
each row was written with, except where a declared deviation of RULE.md, Section 14, says the
tables decide it:

  amendment 35  a run that Open MPI's launcher aborted in glibc's heap check after the program had
                ended normally: its kept output (results/outputs-35/, every kept output of the
                campaign that has the signature) shows the signature and the program's own normal
                end. Such a run is judged as if it had ended with status 0: S from the program's
                output (the says column), F = S for plain runs, random delays and NINJA, Stretto's
                F from its trace's analysis (the reported column, when the analysis completed). A
                replay or control so aborted is judged the same way, and the replay's verdict is
                taken again as replays.py takes it
  amendment 42  a MUST-vc run whose driver's verdict is crash or hang and that names the bug's pair
                in no report is a tool failure (adapters.mustvc on every MUST-vc row)

Each cell keeps the counts without these amendments beside it (raw), and the number of rows they
moved. A cell whose rows are all `cannot-run` (amendment 34) is "cannot run", with the reason the
rows give.
"""
import collections
import csv
import glob
import json
import math
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
P = os.path.join(ROOT, "experiments", "protocol")
RESULTS = os.path.join(P, "results")
sys.path.insert(0, P)
import rows as prow  # noqa: E402  (raises the csv module's field limit, amendment 40)
import adapters  # noqa: E402
import subjects as subjects_mod  # noqa: E402
import summary  # noqa: E402

SIGNATURE = "tcache_thread_shutdown(): unaligned tcache chunk detected"
# the program's own normal end, by subject, in the output it printed (amendment 35)
NORMAL_END = {"npbmg": r"MG Benchmark Completed"}
REVEALED = ("predicted", "observed-reported")

# the application bugs of RULE.md, Section 4, in the order of the paper's tab:cost (the new ones
# first): (subject, the paper's macro key, label)
BUGS = (("petsc", "Petsc", "HYPRE 3.2.0, PETSc's `ex2`"), ("hypre3", "HypreNew", "HYPRE 3.2.0, hypre's `ex5`"),
        ("superlu3d", "Superlu", "SuperLU_DIST 9.3.1"), ("qeelph", "Qe", "QE, `elph_prt`"),
        ("hypre", "Hypre", "HYPRE 2.10.1"), ("npbmg", "MG", "NPB MG 2.4.1"), ("dealii", "Deal", "deal.II 9.3.0-rc1"),
        ("dealii8929", "DealNbx", "deal.II, NBX"), ("cabana", "Cabana", "Cabana"), ("stempy", "Stempy", "stempy 3.3.5"),
        ("mfem332", "MfemGroup", "MFEM 3.3.2"), ("lammps", "Lammps", "LAMMPS"))
# the tools and settings of an application's main table, and of its appendix (RULE.md 1.4, 2.4)
MAIN = (("stretto", "traced", "Stretto"), ("plain", "-", "Plain"), ("delays", "D50", "Delays"),
        ("ninja", "random", "Ninja"), ("must", "1.11.2", "Must"))
APPENDIX = (("ninja", "system", "NinjaSystem"), ("ninja", "app", "NinjaApp"), ("ninja", "random-1.2s", "NinjaSlow"),
            ("ninja", "nonoise", "NinjaNoNoise"))
BLOCK = {("stretto", "traced"): "stretto-traced", ("plain", "-"): "plain", ("delays", "D50"): "delays-D50",
         ("ninja", "random"): "ninja-random", ("must", "1.11.2"): "must-1.11.2", ("ninja", "system"): "ninja-system",
         ("ninja", "app"): "ninja-app", ("ninja", "random-1.2s"): "ninja-random-1.2s", ("ninja", "nonoise"): "ninja-nonoise",
         ("plain", "serial"): "plain-serial"}


def read(block, results=RESULTS):
    """The current rows of results/<block>.csv (none if it does not exist)."""
    return prow.current(prow.read(os.path.join(results, block + ".csv")))


def stem(name):
    """A kept output's file name without .txt, as run.py's keep_output writes it."""
    return re.sub(r"[^A-Za-z0-9._=-]+", "_", name)


def run_stem(r, block):
    """The kept output of a run of results/<subject>/<block>.csv: its block's directory under
    outputs-35 (run.py keeps each block's outputs apart; a calibration run and a counted one can
    share a name) and its file name."""
    return "%s_%s" % (r["subject"], block), stem("%s-%s-%s-%s-%s-%s" % (
        r["subject"], r["config"], r["version"], r["tool"], r["setting"], r["run"]))


def replay_stem(r, role):
    return "%s_replay" % r["subject"], stem("%s-%s-replay-%s-%s" % (r["subject"], r["config"], r["run"], role))


def kept_outputs(results=RESULTS):
    """{(block directory, stem): stdout} of the kept outputs that qualify under amendment 35: the
    signature anywhere in the output and the subject's normal end in what the program printed. The
    directory holds every kept output of the campaign in which glibc reported an unaligned tcache
    chunk; one with another message than the signature (malloc's own, during the run) or without a
    known normal end does not qualify."""
    out = {}
    for path in sorted(glob.glob(os.path.join(results, "outputs-35", "*", "*.txt"))):
        with open(path, errors="replace") as fh:
            text = fh.read()
        subject = os.path.basename(os.path.dirname(path)).split("_", 1)[0]
        stdout = text.split("\n--- stderr\n", 1)[0]
        end = NORMAL_END.get(subject)
        if SIGNATURE in text and end and re.search(end, stdout):
            out[(os.path.basename(os.path.dirname(path)), os.path.basename(path)[:-4])] = stdout
    return out


_SUBJECTS = {}


def subject(name):
    if not _SUBJECTS:
        _SUBJECTS.update(subjects_mod.subjects())
    return _SUBJECTS[name]


def finished(subject_name, says, stdout):
    """(ok, S) of a run judged as if it had ended with status 0 (run.py judge and symptom_of): the
    judge's verdict, and the bug's symptom if the output is wrong and the bug is a wrong result."""
    s = subject(subject_name)
    ok = says == "ok" and not (s.get("ok") and not re.search(s["ok"], stdout))
    return ok, (not ok) and bool(s.get("wrong"))


def outcome35(r, kept, block):
    """The outcome of an application row under amendment 35, or None if the amendment does not
    apply to it (a run that ended with status 0, no qualifying kept output, MUST, whose report is
    not the program's output)."""
    if r.get("result") == "FINISHED" or r.get("tool") not in ("plain", "delays", "ninja", "stretto"):
        return None
    out = kept.get(run_stem(r, block))
    if out is None:
        return None
    ok, S = finished(r["subject"], r.get("says") or "", out)
    if r["tool"] != "stretto":
        return prow.outcome(S, S)
    try:
        status = json.loads(r.get("detail") or "{}").get("status")
    except ValueError:
        status = None
    if status not in (None, "complete"):
        return None          # the analysis did not complete: the row stays a tool failure
    return prow.outcome(S, r.get("reported") == "True")


def verdict35(r, kept):
    """A replay row's verdict under amendment 35 (replays.py's rule over the runs judged as if they
    had ended with status 0), or None if neither its replay nor its control qualifies."""
    try:
        d = json.loads(r.get("detail") or "{}")
    except ValueError:
        return None
    rp, ct, changed = dict(d.get("replay") or {}), d.get("control"), False
    ct = dict(ct) if ct else None
    for role, x in (("replay", rp), ("control", ct)):
        if x and x.get("result") != "FINISHED" and replay_stem(r, role) in kept:
            x["ok"], x["symptom"] = finished(r["subject"], x.get("says") or "", kept[replay_stem(r, role)])
            x["result"] = "FINISHED"
            changed = True
    if not changed:
        return None
    control_ok = ct is not None and ct.get("result") == "FINISHED" and ct.get("ok")
    if rp.get("misapplied") or (ct and ct.get("misapplied")) or "KILLED" in (rp.get("result"), ct and ct.get("result")):
        return "inconclusive"
    if rp.get("matched") and rp.get("symptom") and control_ok:
        return "confirmed"
    if rp.get("matched") and rp.get("symptom"):
        return "inconclusive"
    return "not-confirmed"


class Cell:
    """The runs of one configuration, version, tool and setting: n, the outcome counts with and
    without the amendments, revealed (predicted + observed-reported), S, tool failures, and
    cannot-run with its reason."""

    def __init__(self, rs, amended=None):
        self.rows = rs
        self.raw = collections.Counter(r["outcome"] for r in rs)
        got = [amended(r) if amended else None for r in rs]
        self.moved = sum(1 for g, r in zip(got, rs) if g is not None and g != r["outcome"])
        self.c = collections.Counter(g if g is not None else r["outcome"] for g, r in zip(got, rs))
        self.n = len(rs)
        self.k = self.c["predicted"] + self.c["observed-reported"]
        self.k_raw = self.raw["predicted"] + self.raw["observed-reported"]
        self.S = self.c["observed-reported"] + self.c["observed-not-reported"]
        self.fail = self.c["tool-failure"]
        self.cannot = self.c["cannot-run"] == self.n and self.n > 0
        self.reason = next((r.get("failure") or "" for r in rs if r["outcome"] == "cannot-run"), "")
        self.pred, self.missed = self.c["predicted"], self.c["missed"]

    def __add__(self, other):
        x = Cell([])
        x.rows = self.rows + other.rows
        x.raw, x.c = self.raw + other.raw, self.c + other.c
        x.moved = self.moved + other.moved
        x.n, x.k, x.k_raw = self.n + other.n, self.k + other.k, self.k_raw + other.k_raw
        x.S, x.fail = self.S + other.S, self.fail + other.fail
        x.cannot = self.cannot and other.cannot
        x.reason = self.reason or other.reason
        x.pred, x.missed = self.pred + other.pred, self.missed + other.missed
        return x


def plan_tables():
    """{(subject, config): "main" or "supplementary"} from plan.csv's run.py rows."""
    out = {}
    with open(os.path.join(P, "plan.csv"), newline="") as fh:
        for p in csv.DictReader(fh):
            if p["runner"] == "run.py" and p["table"] in ("main", "supplementary"):
                out.setdefault((p["subject"], p["config"]), p["table"])
    return out


def application(name, results=RESULTS, kept=None):
    """One application subject: {(config, version, tool, setting): Cell} over its run.py blocks,
    with amendment 35."""
    kept = kept_outputs(results) if kept is None else kept
    by = collections.defaultdict(list)
    for block in sorted(set(BLOCK.values())):
        for r in read("%s/%s" % (name, block), results):
            r["_block"] = block
            by[(r["config"], r["version"], r["tool"], r["setting"])].append(r)
    return {k: Cell(v, lambda r: outcome35(r, kept, r["_block"])) for k, v in by.items()}


def replays(name, results=RESULTS, kept=None):
    """{config: (distinct alternatives replayed, Counter of verdicts, moved by amendment 35,
    the enumeration's detail)} of an application's replay block."""
    kept = kept_outputs(results) if kept is None else kept
    out = {}
    rs = read("%s/replay" % name, results)
    for config in sorted({r["config"] for r in rs}):
        mine = [r for r in rs if r["config"] == config and r["setting"] == "replay"]
        enum = next((r for r in rs if r["config"] == config and r["setting"] == "replay-enumerate"), None)
        got = [verdict35(r, kept) for r in mine]
        v = collections.Counter(g or r["outcome"] for g, r in zip(got, mine))
        moved = sum(1 for g, r in zip(got, mine) if g and g != r["outcome"])
        try:
            d = json.loads(enum["detail"]) if enum else {}
        except ValueError:
            d = {}
        out[config] = (len(mine), v, moved, d)
    return out


# ------------------------------------------------------------------ Stretto's raw findings

# The analysis's classes that each subject's classifier (subjects.py, `stretto`) draws the bug's
# findings from, as (class, level) with level None for any level: a finding of these is of the
# bug's class, whether or not the classifier then keeps it as the bug at its site. Probe subjects
# take the probe alternatives with a message (the flag flips of deal.II's NBX also without one),
# receive subjects the L1 alternatives of a receive and a send (the classes 1a to 1f), Cabana an
# L1+SP deadlock and LAMMPS a buffering finding.
PROBE = (("probe-alt", None), ("probe-flip", None))
RACE = tuple(("1" + c, "L1") for c in "abcdef")
BUG_CLASSES = {"hypre": PROBE, "hypre3": PROBE, "petsc": PROBE, "dealii": PROBE,
               "dealii8929": PROBE + (("probe-unflip", None),),
               "npbmg": RACE, "stempy": RACE, "mfem332": RACE, "superlu3d": RACE, "qeelph": RACE,
               "cabana": (("1d", "L1+SP"),), "lammps": (("2-buffering", None),)}


def raw_findings(r):
    """{"class/level": count} of a stretto-traced row's analysis (the detail column's findings,
    'class/level=count;...'), or None if the row has no analysis."""
    try:
        d = json.loads(r.get("detail") or "{}")
    except ValueError:
        return None
    f = d.get("findings")
    if f is None:
        return None
    out = {}
    for part in filter(None, f.split(";")):
        k, v = part.rsplit("=", 1)
        out[k] = out.get(k, 0) + int(v)
    return out


def of_bug_class(subject_name, kind):
    """Whether a finding kind 'class/level' is of the subject's bug's class (BUG_CLASSES)."""
    cls, level = kind.split("/", 1)
    return any(cls == c and (lv is None or lv == level) for c, lv in BUG_CLASSES[subject_name])


def named(r):
    """The findings of a stretto-traced row that its subject's classifier names as the bug."""
    try:
        return int(json.loads(r.get("detail") or "{}").get("bug") or 0)
    except ValueError:
        return 0


# the version an MPI-PRV attempt names, where it is not the bug's label in subjects.py
PRV_VERSION ={"petsc": "3.2.0", "superlu3d": "9.3.1", "qeelph": "615e40cf"}


def mpiprv(name, results=RESULTS):
    """MPI-PRV's attempts on the subject's buggy version (RULE.md 2.6): (any attempt instrumented
    the racing calls, the attempts' own verdicts, the first reason), or None without an attempt."""
    want = PRV_VERSION.get(name) or subject(name)["versions"]["bug"][0]
    rs = [r for r in read("%s/mpiprv" % name, results) if r.get("version") == want]
    if not rs:
        return None
    verdicts = [r.get("script_outcome") or "" for r in rs]
    return "supported" in verdicts, verdicts, rs[0].get("reason") or rs[0].get("result") or ""


# ------------------------------------------------------------------ the thread campaigns

def thread_cells(path, key, amended=None):
    """{key(row): Cell} of a thread campaign's table."""
    by = collections.defaultdict(list)
    for r in prow.current(prow.read(path)):
        by[key(r)].append(r)
    return {k: Cell(v, amended) for k, v in by.items()}


def uintah_key(r):
    return ("np%s %s" % (r["np"], r["args"]), r["build"])


def cell_variant(r):
    return (r.get("cell") or "", r.get("variant") or "")


def mustvc_outcome(r):
    """amendment 42: the MUST-vc row's outcome by adapters.mustvc (a cannot-run row stays one)."""
    if r.get("outcome") == "cannot-run":
        return None
    return adapters.mustvc(r, None)


def mustvc(app, results=RESULTS):
    """{(cell, variant, tool): Cell} of mustvc/<app>.csv, with amendment 42."""
    return thread_cells(os.path.join(results, "mustvc", app + ".csv"),
                        lambda r: (r.get("cell") or "", r.get("variant") or "", r.get("tool") or ""), mustvc_outcome)


def thread_replays(path):
    """A thread replay block: (alternatives, Counter of their verdicts, replays, confirmed replays)
    (amendment 24: an alternative is confirmed in a mode if one of its replays is)."""
    rs = prow.current(prow.read(path))
    alt = {}
    for r in rs:
        alt[r.get("index")] = r.get("alternative_verdict") or r["outcome"]
    return len(alt), collections.Counter(alt.values()), len(rs), sum(r["outcome"] == "confirmed" for r in rs)


def lock_replays(results=RESULTS):
    """The L1+L replays (locks/replay.csv): (findings, Counter of findings by their best verdict,
    replays, Counter of replay verdicts)."""
    rs = read("locks/replay", results)
    order = {"confirmed": 0, "realised": 1, "inconclusive": 2, "not-confirmed": 3}
    best = {}
    for r in rs:
        k = (r["program"], r["run"], r["finding"], r.get("pin", ""))
        if k not in best or order.get(r["outcome"], 9) < order.get(best[k], 9):
            best[k] = r["outcome"]
    return len(best), collections.Counter(best.values()), len(rs), collections.Counter(r["outcome"] for r in rs)


# ------------------------------------------------------------------ the suites

# (suite, MPI, block suffix, cell, macro key, label, view); view: "run" for the passes, "budget"
SUITE_CELLS = (
    ("stretto-traced", "stretto", "Stretto", "Stretto, one traced run", "run"),
    ("stretto-L2", "stretto", "StrettoLtwo", "Stretto with L2 by re-execution", "run"),
    ("must-1.11.2", "", "Must", "MUST 1.11.2", "run"),
    ("must-1.11.2-tsan", "", "MustTsan", "MUST 1.11.2 with ThreadSanitizer", "run"),
    ("delays-D50", "", "Delays", "random delays (D50), one run", "run"),
    ("ninja-random", "", "NinjaRandom", "NINJA, random mode, one run", "run"),
    ("ninja-system", "", "NinjaSystem", "NINJA, system-centric, one run", "run"),
    ("ninja-app", "", "NinjaApp", "NINJA, application-centric, one run", "run"),
    ("stretto-traced", "plain", "Plain", "plain runs (the suite scripts' untraced runs)", "run"),
    ("stretto-traced", "stretto-guard", "Guard", "Stretto with the buffer guard (appendix)", "run"),
    ("delays-D50-budget", "", "DelaysBudget", "random delays (D50), up to 30 runs", "budget"),
    ("ninja-random-budget", "", "NinjaRandomBudget", "NINJA, random mode, up to 30 runs", "budget"),
    ("ninja-system-budget", "", "NinjaSystemBudget", "NINJA, system-centric, up to 30 runs", "budget"),
    ("ninja-app-budget", "", "NinjaAppBudget", "NINJA, application-centric, up to 30 runs", "budget"))
SUITES = (("mbi", "openmpi", "MBI", "MBI"), ("mbb", "openmpi", "MBB", "MPI-BugBench"),
          ("corrbench", "openmpi", "CBO", "MPI-CorrBench, Open MPI"), ("corrbench", "mpich", "CBM", "MPI-CorrBench, MPICH"),
          ("corrbench-openmp", "openmpi", "OMPO", "MPI-CorrBench OpenMP, Open MPI"),
          ("corrbench-openmp", "mpich", "OMPM", "MPI-CorrBench OpenMP, MPICH"))


def program(r):
    """A suite program's name as the suite tables share it: CorrBench's traced runs name its source
    ('coll/ArgError-1.c'), the other tools its build ('coll__ArgError-1'), as adapters.label_of reads
    them."""
    name = r.get("name") or r.get("program") or ""
    if name.endswith((".c", ".cpp")):
        name = name.rsplit(".", 1)[0].replace("/", "__")
    return name


def erroneous(r):
    return (r.get("expect") or "") == "ERROR" or (r.get("label") or "") == "erroneous"


def pass_of(r):
    return int((r.get("protocol_job") or "|0").rsplit("|", 1)[-1] or 0)


def suite_rows(suite, mpi, block, cell, results=RESULTS):
    rs = read("%s/%s-%s" % (suite, mpi, block), results)
    if cell:
        rs = [r for r in rs if (r.get("cell") or "stretto") == cell]
    return rs


def with_findings(rs):
    """Whether a pass's rows say how many findings each run's analysis had (Stretto's)."""
    return bool(rs) and all((r.get("findings") or "").isdigit() for r in rs)


def reported(r, warnings=False):
    """Whether a row reports its program erroneous: an error-class finding that does more than record
    the run's own failure (the outcome), or with warnings counted, any finding at all."""
    return r["outcome"] in REVEALED or (warnings and int(r.get("findings") or 0) > 0)


def confusion(rs, warnings=False):
    """tp, fp, fn, tn, tool failures (on either label), F1, precision and recall of one pass's rows;
    with warnings, every finding counts as a report (reported)."""
    tp = sum(1 for r in rs if erroneous(r) and reported(r, warnings))
    fp = sum(1 for r in rs if not erroneous(r) and reported(r, warnings))
    err = sum(1 for r in rs if erroneous(r))
    fn, tn = err - tp, len(rs) - err - fp
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 1.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "fail": sum(r["outcome"] == "tool-failure" for r in rs), "f1": f1,
            "precision": tp / (tp + fp) if tp + fp else 1.0, "recall": tp / err if err else 1.0,
            "programs": len(rs)}


def passes(rs):
    """{pass: [rows]}"""
    by = collections.defaultdict(list)
    for r in rs:
        by[pass_of(r)].append(r)
    return dict(sorted(by.items()))


def ended_by_timeout(r):
    """Whether a row's run did not finish within T, by whichever column its script writes."""
    return summary.ended_by_timeout(r)


def per_program(rs):
    """{program: (erroneous, passes, passes that reveal)}"""
    out = {}
    for r in rs:
        e, n, k = out.get(program(r), (erroneous(r), 0, 0))
        out[program(r)] = (e, n + 1, k + (r["outcome"] in REVEALED))
    return out


def hosts(rs):
    """amendment 37: {host: passes} and the programs whose majority verdict differs between hosts."""
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rs:
        by[r.get("host") or ""][program(r)].append(r["outcome"] in REVEALED)
    npass = {h: len({pass_of(r) for r in rs if (r.get("host") or "") == h}) for h in by}
    flagged = []
    if len(by) > 1:
        names = set.intersection(*(set(v) for v in by.values()))
        for p in sorted(names):
            verdicts = {2 * sum(by[h][p]) > len(by[h][p]) for h in by}
            if len(verdicts) > 1:
                flagged.append(p)
    return npass, flagged


# ------------------------------------------------------------------ tests

def fisher(a, b, c, d):
    """Fisher's exact two-sided test of the 2x2 table [[a, b], [c, d]]: the probability, with the
    margins fixed, of a table no more likely than the observed one."""
    n, r1, c1 = a + b + c + d, a + b, a + c

    def p(x):
        return math.comb(r1, x) * math.comb(n - r1, c1 - x) / math.comb(n, c1)
    lo, hi = max(0, c1 - (n - r1)), min(r1, c1)
    p0 = p(a)
    return min(1.0, sum(p(x) for x in range(lo, hi + 1) if p(x) <= p0 * (1 + 1e-9)))


def number_word(n):
    """A count as a macro-name word: 4 -> Four, 32 -> ThirtyTwo, 256 -> TwoHundredFiftySix."""
    ones = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
            "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
    if n < 20:
        return ones[n]
    if n < 100:
        return tens[n // 10] + (ones[n % 10] if n % 10 else "")
    if n < 1000:
        return ones[n // 100] + "Hundred" + (number_word(n % 100) if n % 100 else "")
    return number_word(n // 1000) + "Thousand" + (number_word(n % 1000) if n % 1000 else "")


def word(text):
    """A configuration or cell name as a macro-name word: 'np4-eager0' -> 'NpFourEagerZero',
    'wide-2x2' -> 'WideTwoXTwo', 'blk12x6-mpich' -> 'BlkTwelveXSixMpich'."""
    parts = re.findall(r"[A-Za-z]+|[0-9]+", text)
    out = []
    for p in parts:
        if p.isdigit():
            out.append(number_word(int(p)))
        else:
            out.append(p[0].upper() + p[1:].lower() if p not in ("x",) else "X")
    return "".join(out)
