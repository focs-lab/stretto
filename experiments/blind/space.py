#!/usr/bin/env python3
"""The configuration spaces of the blind-user experiment and their seeded samples (README.md beside
this file, "Pre-registration"). Everything here reads public material only: the subjects' shipped
test lists and job files, their drivers' -help/-h output (inputs/, captured on 3 Dec before any
traced run), their user guides, and the documented process-count rules.

  space.py plan --out DIR          write DIR/plan-<subject>.csv for every subject, and
                                   DIR/space.csv (the size of each subject's space)
  space.py probes --out DIR        write DIR/probe-<subject>.csv, the supplementary probes

Run from the repository root inside stretto-exp:24.04 after build.sh (the drivers' trees under
third_party/blind and the campaign's under third_party/apps must exist: the job files, the test
inputs and INPUT_PH.def are read from them).

A configuration is one row: subject, config (t01... for a shipped test, o01... for a drawn option
configuration, c01... where the whole space is enumerated), stratum, driver, mpi, np, exe and args
(JSON; relative paths are the repository's), setup (JSON: "copy" a directory into the run's
directory, "links" {name: path}, "prep" [[np, exe, args], ...] run untraced first, "edit"
{file: {variable: value}} applied to an input file, "env" {name: value}), runs (traced runs of the
configuration), choice (what was drawn) and cite (where each option and value comes from)."""
import argparse
import csv
import glob
import itertools
import json
import os
import random
import re
import shlex

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
HERE = os.path.join("experiments", "blind")
INPUTS = os.path.join(HERE, "inputs")
SEED = "blind-20261204"
BUDGET = 40            # traced runs per subject
TESTS_SHARE = 20       # of which at most this many go to shipped tests
NPS = (2, 4, 8)        # process counts of the option stratum
MAX_TEST_NP = 16       # shipped tests above this many processes are left out (and those on 1)

H3 = "third_party/blind/hypre-3.2.0/src"
H2 = "third_party/blind/hypre-2.10.1"
SLU_SRC = "third_party/blind/superlu_dist-9f7c819"
SLU = "third_party/blind/superlu-build-openmpi"
NPB = "third_party/blind/NPB2.4.1/NPB2.4-MPI"
PETSC = "third_party/apps/petsc/petsc-3.26.0"
QE = "third_party/apps/qeelph/q-e-615e40cfa30dc8ac1e95161b32d29f326c71ae65"
QE_BIN = "third_party/apps/qeelph/build-615e40c/bin"
QE_PSEUDO = "third_party/blind/qe-pseudo"

EXCLUDED_KIND = re.compile(r"print|logging|_log|statistics|debug|view|monitor|gpu|device")


def rel(p):
    return os.path.relpath(p, ROOT) if os.path.isabs(p) else p


def line_of(path, needle):
    """'path:line' of the first line of a public file holding needle (the citation)."""
    with open(os.path.join(ROOT, path), errors="replace") as fh:
        for i, line in enumerate(fh, 1):
            if needle in line:
                return "%s:%d" % (rel(path), i)
    raise SystemExit("citation not found: %r in %s" % (needle, path))


class Axis:
    """An option with its documented values: values is [(label, args)], default the label of the
    value a configuration has when the option is not given (None: not stated), cite where."""
    def __init__(self, name, values, default, cite, when=None):
        self.name, self.values, self.default, self.cite, self.when = name, values, default, cite, when

    def others(self, current=None):
        cur = self.default if current is None else current
        return [v for v in self.values if v[0] != cur]


class Driver:
    def __init__(self, name, exe, mpi, layouts, selectors=(), changes=lambda sel: [], base=(), setup=None,
                 cite=""):
        self.name, self.exe, self.mpi, self.layouts = name, exe, mpi, layouts
        self.selectors, self.changes, self.base, self.setup, self.cite = list(selectors), changes, list(base), setup, cite


# ------------------------------------------------------------------ shipped tests

def hypre_jobs(test_dir, dirs, drivers, mpi):
    """Every mpirun line of the job files of TEST_<dir> (continuation lines joined) whose driver is
    built, at 2 to MAX_TEST_NP processes, run in a copy of the test directory (runtest.sh's way)."""
    rows = []
    for d in dirs:
        for jf in sorted(glob.glob(os.path.join(ROOT, test_dir, "TEST_%s" % d, "*.jobs"))):
            with open(jf) as fh:
                text = fh.read().split("\n")
            n, buf, start = 0, "", 0
            for i, line in enumerate(text, 1):
                if not buf:
                    start = i
                buf += line
                if buf.endswith("\\"):
                    buf = buf[:-1]
                    continue
                cmd, buf = buf.strip(), ""
                if not cmd.startswith("mpirun"):
                    continue
                cmd = re.sub(r"\s*>.*$", "", cmd)
                tok = shlex.split(cmd)
                if len(tok) < 4 or tok[1] != "-np":
                    continue
                np, exe, args = int(tok[2]), tok[3], tok[4:]
                drv = os.path.basename(exe)
                if drv not in drivers or not 2 <= np <= MAX_TEST_NP:
                    continue
                rows.append(dict(stratum="tests", driver=drv, mpi=mpi, np=np, exe="./" + drv, args=args,
                                 setup={"copy": rel(os.path.dirname(jf)),
                                        "links": {x: os.path.join(test_dir, x) for x in drivers}},
                                 choice="%s/%s line %d" % (d, os.path.basename(jf), start),
                                 cite="%s:%d" % (rel(jf), start)))
                n += 1
    return rows


def superlu_tests():
    """The CTest registrations of the build (ctest --show-only=json-v1, inputs/superlu-ctest.json)."""
    with open(os.path.join(ROOT, INPUTS, "superlu-ctest.json")) as fh:
        tests = json.load(fh)["tests"]
    rows = []
    for t in tests:
        c = t["command"]
        np = int(c[c.index("-n") + 1])
        if not 2 <= np <= MAX_TEST_NP:
            continue
        exe = rel(c[c.index("-n") + 2].replace("/w/", ROOT + "/"))
        args = [rel(a.replace("/w/", ROOT + "/")) if a.startswith("/w/") else a for a in c[c.index("-n") + 3:]]
        wd = next(p["value"] for p in t["properties"] if p["name"] == "WORKING_DIRECTORY")
        rows.append(dict(stratum="tests", driver=os.path.basename(exe), mpi="openmpi", np=np, exe=exe, args=args,
                         setup={"cwd": rel(wd.replace("/w/", ROOT + "/"))}, choice=t["name"],
                         cite="%s (test %s)" % (os.path.join(INPUTS, "superlu-ctest.json"), t["name"])))
    return rows


def cabana_tests():
    """The MPI unit tests CTest registers in Cabana's build (inputs/cabana-ctest.json): each runs a
    whole GoogleTest binary at its registered process count."""
    with open(os.path.join(ROOT, INPUTS, "cabana-ctest.json")) as fh:
        tests = json.load(fh)["tests"]
    rows = []
    for t in tests:
        c = t["command"]
        if "-n" not in c:
            continue
        np = int(c[c.index("-n") + 1])
        if not 2 <= np <= MAX_TEST_NP:
            continue
        exe = rel(c[c.index("-n") + 2].replace("/w/", ROOT + "/"))
        env = {}
        for p in t.get("properties", []):
            if p["name"] == "ENVIRONMENT":
                env.update(dict(x.split("=", 1) for x in p["value"]))
        rows.append(dict(stratum="tests", driver=os.path.basename(exe), mpi="openmpi", np=np, exe=exe,
                         args=c[c.index("-n") + 3:], setup={"env": env} if env else {}, choice=t["name"],
                         cite="%s (test %s)" % (os.path.join(INPUTS, "cabana-ctest.json"), t["name"])))
    return rows


QE_UNITS = [  # (test directory, untraced pw.x inputs, traced ph.x input): the ph.x runs of the
    # test-suite's jobconfig whose pseudopotentials are all present (README, "Deviations")
    ("ph_2d", ["scf.in"], "ph.in"),
    ("ph_ahc_diam", ["diam.scf.in"], "diam.ph.in"),
    ("ph_base", ["ni.scf.in"], "ni.phX.in"),
]


def qe_setup(unit, np, layout, edit=None):
    d, scf, ph = unit
    src = os.path.join(QE, "test-suite", d)
    pools = layout[layout.index("-nk"):layout.index("-nk") + 2] if "-nk" in layout else []
    prep = [[np, os.path.join(QE_BIN, "pw.x"), pools + ["-i", s]] for s in scf]   # pw.x has no images
    s = {"copy": src, "prep": prep, "env": {"ESPRESSO_PSEUDO": "/w/" + QE_PSEUDO, "ESPRESSO_TMPDIR": "./out",
                                             "OMP_NUM_THREADS": "1"}}
    if edit:
        s["edit"] = {ph: edit}
    return s


def qe_tests():
    rows = []
    for unit in QE_UNITS:
        d, scf, ph = unit
        rows.append(dict(stratum="tests", driver="ph.x", mpi="mpich", np=4, exe=os.path.join(QE_BIN, "ph.x"),
                         args=["-i", ph], setup=qe_setup(unit, 4, []), choice="%s/%s" % (d, ph),
                         cite="%s; %s" % (line_of(os.path.join(QE, "test-suite", "jobconfig"), "[%s/]" % d),
                                          line_of(os.path.join(QE, "test-suite", "ENVIRONMENT"), "TESTCODE_NPROCS"))))
    return rows


# ------------------------------------------------------------------ option axes

def help_list(path, start, stop_re=r"^\s*-\w"):
    """The values listed under an option of a -help text: lines after `start` of the form
    'N=name' or 'N - name' (several per line), until the next option line."""
    vals, on = [], False
    with open(os.path.join(ROOT, path)) as fh:
        for line in fh:
            if not on:
                on = start in line
                continue
            if re.match(stop_re, line) or not line.strip():
                break
            vals += re.findall(r"(?:^|\s)(\d+)\s*(?:=|-\s)", line)
    return vals


def np_layouts(nps=NPS):
    return [(np, []) for np in nps]


def grids(np, dims):
    out = []
    for r in range(1, np + 1):
        for c in range(1, np + 1):
            if dims == 2 and r * c == np:
                out.append(["-r", str(r), "-c", str(c)])
            if dims == 3:
                for d in (1, 2, 4, 8):
                    if r * c * d == np:
                        out.append(["-r", str(r), "-c", str(c), "-d", str(d)])
    return out


PARASAILS_RST = "third_party/blind/hypre-3.2.0/src/docs/usr-manual/solvers-parasails.rst"
PARASAILS_TEX = "third_party/blind/hypre-2.10.1/docs/usr_solvers.tex"
FSAI_RST = "third_party/blind/hypre-3.2.0/src/docs/usr-manual/solvers-fsai.rst"


def parasails_table(doc):
    """The user guide's table of suggested ParaSails values (nlevel, thresh, filter)."""
    return {"nlevel": (["0", "1", "2"], "1", line_of(doc, "0, 1, 2")),
            "thresh": (["0", "0.1", "0.01", "-0.75", "-0.90"], "0.1", line_of(doc, "0, 0.1, 0.01")),
            "filter": (["0", "0.05", "0.001", "-0.90"], None, line_of(doc, "0, 0.05, 0.001"))}


def ij_driver(version):
    if version == "3.2.0":
        exe, helpf, doc, mpi = os.path.join(H3, "test", "ij"), os.path.join(INPUTS, "hypre-3.2.0-ij-help.txt"), PARASAILS_RST, "openmpi"
        problems = ["-laplacian", "-9pt", "-27pt", "-125pt", "-difconv", "-vardifconv", "-rotate"]
        coarsen = ["-cljp", "-cljp1", "-cgc", "-cgce", "-pmis", "-pmis1", "-hmis", "-ruge", "-ruge1p", "-ruge3",
                   "-ruge3c", "-falgout"]
        cdefault = "-hmis"
    else:
        exe, helpf, doc, mpi = os.path.join(H2, "test", "ij"), os.path.join(INPUTS, "hypre-2.10.1-ij-help.txt"), PARASAILS_TEX, "mpich"
        problems = ["-laplacian", "-9pt", "-27pt", "-difconv"]
        coarsen = ["-cljp", "-cgc", "-cgce", "-ruge", "-ruge3", "-ruge3c", "-ruge2b", "-rugerlx", "-falgout"]
        cdefault = None
    solvers = help_list(helpf, "-solver <ID>")
    sel = [Axis("-solver", [(s, ["-solver", s]) for s in solvers], None, line_of(helpf, "-solver <ID>"))]
    ps = parasails_table(doc)
    axes = [
        Axis("problem", [(p, [p]) for p in problems], "-laplacian", line_of(helpf, "-laplacian")),
        Axis("rhs", [(p, [p]) for p in ["-rhsisone", "-rhsrand", "-xisone", "-rhszero"]], "-rhsisone",
             line_of(helpf, "-rhsrand")),
        Axis("coarsening", [(p, [p]) for p in coarsen], cdefault, line_of(helpf, "-cljp ")),
        Axis("-gm", [("off", []), ("on", ["-gm"])], "off", line_of(helpf, "-gm ")),
        Axis("-rlx", [(v, ["-rlx", v]) for v in help_list(helpf, "-rlx  <val>")], None, line_of(helpf, "-rlx  <val>")),
        Axis("-lobpcg", [("off", []), ("on", ["-lobpcg"])], "off", line_of(helpf, "-lobpcg ")),
        Axis("-sai_th", [(v, ["-sai_th", v]) for v in ps["thresh"][0]], ps["thresh"][1],
             line_of(helpf, "-sai_th") + "; " + ps["thresh"][2], when={"-solver": {"8", "18"}}),
        Axis("-sai_filt", [(v, ["-sai_filt", v]) for v in ps["filter"][0]], ps["filter"][1],
             line_of(helpf, "-sai_filt") + "; " + ps["filter"][2], when={"-solver": {"8", "18"}}),
        Axis("-mxl", [(v, ["-mxl", v]) for v in ps["nlevel"][0]], ps["nlevel"][1],
             line_of(helpf, "-mxl ") + "; " + ps["nlevel"][2], when={"-solver": {"8", "18"}}),
        Axis("-solver_type", [(v, ["-solver_type", v]) for v in ("1", "2", "3")], "1",
             line_of(helpf, "-solver_type"), when={"-solver": {"20"}}),
    ]
    if version == "3.2.0":
        axes += [
            Axis("-test_scaling", [(v, ["-test_scaling", v]) for v in ("0", "1", "2", "3", "4")], "0",
                 line_of(helpf, "-test_scaling")),
            Axis("-interptype", [(v, ["-interptype", v]) for v in sorted(set(help_list(helpf, "-interptype  <val>")), key=int)],
                 "6", line_of(helpf, "-interptype  <val>")),
            Axis("-nodal", [(v, ["-nodal", v]) for v in help_list(helpf, "-nodal  <val>")], "0", line_of(helpf, "-nodal  <val>")),
            Axis("-nodal_diag", [(v, ["-nodal_diag", v]) for v in help_list(helpf, "-nodal_diag <val>")], "0",
                 line_of(helpf, "-nodal_diag <val>")),
            Axis("-fs_max_steps", [(v, ["-fs_max_steps", v]) for v in ("5", "10", "30")], "5",
                 line_of(helpf, "-fs_max_steps") + "; " + line_of(FSAI_RST, "5, 10, 30"), when={"-solver": {"31"}}),
            Axis("-fs_max_step_size", [(v, ["-fs_max_step_size", v]) for v in ("1", "3", "6")], "3",
                 line_of(helpf, "-fs_max_step_size") + "; " + line_of(FSAI_RST, "1, 3, 6"), when={"-solver": {"31"}}),
            Axis("-fs_kap_tol", [(v, ["-fs_kap_tol", v]) for v in ("0.0", "1.E-2", "1.E-3")], "1.E-3",
                 line_of(helpf, "-fs_kap_tol") + "; " + line_of(FSAI_RST, "0.0, 1.E-2, 1.E-3"), when={"-solver": {"31"}}),
        ]
    else:
        axes += [
            Axis("-nohybrid", [("off", []), ("on", ["-nohybrid"])], "off", line_of(helpf, "-nohybrid")),
            Axis("-interptype", [(v, ["-interptype", v]) for v in [str(i) for i in range(1, 12)] + ["0"]], "0",
                 line_of(helpf, "-interptype <val>")),
        ]
    return Driver("ij", exe, mpi, np_layouts(), sel, lambda s, axes=axes: [a for a in axes if active(a, s)],
                  cite=rel(helpf))


def active(axis, sel):
    return axis.when is None or all(sel.get(k) in v for k, v in axis.when.items())


def ex5_driver(version):
    base = H3 if version == "3.2.0" else H2
    helpf = os.path.join(INPUTS, "hypre-%s-ex5-help.txt" % version)
    sel = [Axis("-solver", [(s, ["-solver", s]) for s in help_list(helpf, "-solver <ID>")], None,
                line_of(helpf, "-solver <ID>"))]
    return Driver("ex5", os.path.join(base, "examples", "ex5"), "openmpi" if version == "3.2.0" else "mpich",
                  np_layouts(), sel, cite=rel(helpf))


PETSC_OPT = re.compile(r"^\s+(-pc_hypre_\w+): <now (.*?) : formerly [^>]*>:? (.*)$")


def petsc_axes(t):
    """The options of PCHYPRE type t that ex2 -pc_type hypre -pc_hypre_type t -help prints:
    enumerations (choose one of) and switches (TRUE/FALSE); numbers only where hypre's user guide
    has a table of suggested values (ParaSails's nlevel, thresh, filter); outputs left out."""
    helpf = os.path.join(INPUTS, "petsc-ex2-help-%s.txt" % t)
    ps = parasails_table(PARASAILS_RST)
    axes = []
    with open(os.path.join(ROOT, helpf)) as fh:
        for i, line in enumerate(fh, 1):
            m = PETSC_OPT.match(line)
            if not m or not m.group(1).startswith("-pc_hypre_%s_" % t) or EXCLUDED_KIND.search(m.group(1)):
                continue
            name, now, text = m.groups()
            cite = "%s:%d" % (helpf, i)
            if "(choose one of)" in text:
                vals = text.split("(choose one of)")[1].rsplit("(", 1)[0].split()
                axes.append(Axis(name, [(v, [name, v]) for v in vals], now if now in vals else None, cite))
            elif now in ("FALSE", "TRUE"):
                axes.append(Axis(name, [(v, [name, v.lower()]) for v in ("FALSE", "TRUE")], now, cite))
            else:
                key = {"-pc_hypre_parasails_nlevels": "nlevel", "-pc_hypre_parasails_thresh": "thresh",
                       "-pc_hypre_parasails_filter": "filter"}.get(name)
                if key:
                    vals, _, tcite = ps[key]
                    axes.append(Axis(name, [(v, [name, v]) for v in vals], now.rstrip("."), cite + "; " + tcite))
    return axes


def petsc_driver():
    types = []
    helpf = os.path.join(INPUTS, "petsc-ex2-help-parasails.txt")
    line = open(os.path.join(ROOT, helpf)).read().split("-pc_hypre_type:")[1].split("\n")[0]
    for v in line.split("(choose one of)")[1].rsplit("(", 1)[0].split():
        if v not in ("ams", "ads"):     # their -help run fails (exit 83): they need a discrete gradient
            types.append(v)
    sel = [Axis("-pc_hypre_type", [(v, ["-pc_hypre_type", v]) for v in types], "boomeramg",
                line_of(helpf, "-pc_hypre_type:"))]
    per = {t: petsc_axes(t) for t in types}
    exe = os.path.join(PETSC, "src", "ksp", "ksp", "tutorials", "ex2")
    return Driver("petsc-ex2", exe, "openmpi", np_layouts(), sel,
                  lambda s, per=per: per[s["-pc_hypre_type"]], base=["-pc_type", "hypre"],
                  setup={"env": {"LD_LIBRARY_PATH": "/w/%s/arch-ompi-opt/lib" % PETSC}},
                  cite=line_of(os.path.join(INPUTS, "petsc-ex2-help-boomeramg.txt"), "-pc_type <now hypre"))


SLU_README = os.path.join(SLU_SRC, "EXAMPLE", "README")


def readme_line(n):
    """The README line that describes a driver; the README names its fourth 3D program
    "pddrive3d2.c" a second time, with pddrive3d3's description (a typo, judged before any run)."""
    if n == "drive3d3":
        return line_of(SLU_README, "and similar values. (Reuse sparsity ordering and row pivoting)")
    return line_of(SLU_README, "pd%s.c" % n.split("_")[0])


def superlu_drivers():
    """The programs EXAMPLE/README describes (pddrive3d..3d3, pddrive..pddrive4 and their
    _ABglobal forms), in every precision built; the README's matrices; the grid of -h."""
    names = ["drive3d", "drive3d1", "drive3d2", "drive3d3", "drive", "drive1", "drive2", "drive3", "drive4",
             "drive_ABglobal", "drive1_ABglobal", "drive2_ABglobal", "drive3_ABglobal", "drive4_ABglobal"]
    mats = {"d": ["g20.rua", "big.rua"], "s": ["g20.rua", "big.rua"], "z": ["cg20.cua"]}
    out = []
    for p in "sdz":
        for n in names:
            prog = "p%s%s" % (p, n)
            exe = os.path.join(SLU, "EXAMPLE", prog)
            if not os.path.exists(os.path.join(ROOT, exe)):
                continue
            helpf = os.path.join(INPUTS, "superlu-help-%s.txt" % prog)
            txt = open(os.path.join(ROOT, helpf)).read() if os.path.exists(os.path.join(ROOT, helpf)) else ""
            dims = 3 if "-d <int>" in txt else (2 if "-r <int>" in txt else 0)
            layouts = [(np, g) for np in NPS for g in grids(np, dims)] if dims else np_layouts()
            sel = [Axis("matrix", [(m, [os.path.join(SLU_SRC, "EXAMPLE", m)]) for m in mats[p]], None,
                        line_of(SLU_README, "g20.rua  --") + "; " + line_of(SLU_README, "cg20.cua --"))]
            axes = []
            for i, line in enumerate(txt.split("\n"), 1):
                m = re.match(r"\s*(-\w) <int>: (.*?)\s*\(default\s+(\d+)\)", line)
                if not m or m.group(1) in ("-r", "-c", "-d") or EXCLUDED_KIND.search(m.group(2).lower()):
                    continue
                o, text, dflt = m.groups()
                if text.endswith("?"):
                    vals = ["0", "1"]
                elif re.search(r"\(0 [^,]+, 1 [^)]+\)", text):
                    vals = ["0", "1"]
                else:
                    continue
                axes.append(Axis(o, [(v, [o, v]) for v in vals], dflt, "%s:%d" % (helpf, i)))
            out.append(Driver(prog, exe, "openmpi", layouts, sel, lambda s, axes=axes: axes,
                              cite="%s; %s" % (readme_line(n), rel(helpf))))
    return out


INPUT_PH = os.path.join(QE, "PHonon", "Doc", "INPUT_PH.def")
QE_KIND_OUT = {"verbosity", "reduce_io", "recover", "low_directory_check", "lqdir"}   # output, I/O, restart


def qe_axes():
    """The LOGICAL variables and the CHARACTER variables with a list of values of namelist INPUTPH
    (INPUT_PH.def), outputs, I/O and restart left out."""
    lines = open(os.path.join(ROOT, INPUT_PH)).read().split("\n")
    axes, i, inph = [], 0, False
    while i < len(lines):
        line = lines[i]
        if re.match(r"\s*namelist INPUTPH", line):
            inph = True
        elif inph and re.match(r"\s*namelist ", line):
            break
        m = re.match(r"\s*var (\w+)\s+-type\s+(LOGICAL|CHARACTER)\b", line) if inph else None
        if m and m.group(1) not in QE_KIND_OUT:
            name, typ = m.groups()
            j, dflt, opts = i + 1, None, []
            while j < len(lines) and not re.match(r"\s*(var|vargroup|dimension|namelist)\b", lines[j]):
                d = re.match(r"\s*default\s*\{\s*(.*?)\s*\}", lines[j])
                if d and dflt is None:
                    dflt = d.group(1)
                o = re.match(r"\s*opt -val '([^']*)'", lines[j])
                if o:
                    opts.append(o.group(1))
                j += 1
            cite = "%s:%d" % (INPUT_PH, i + 1)
            if typ == "LOGICAL":
                axes.append(Axis(name, [(v, v) for v in (".false.", ".true.")],
                                 dflt if dflt in (".false.", ".true.") else None, cite))
            elif opts:
                axes.append(Axis(name, [("'%s'" % v, "'%s'" % v) for v in opts],
                                 "'%s'" % dflt.strip("'") if dflt else None, cite))
            i = j
            continue
        i += 1
    return axes


def qe_current(unit, name):
    """The value an input of the test-suite gives a variable, or None."""
    text = open(os.path.join(ROOT, QE, "test-suite", unit[0], unit[2])).read()
    m = re.search(r"\b%s\s*=\s*('[^']*'|\.\w+\.)" % re.escape(name), text, re.I)
    return m.group(1).lower() if m else None


def qe_layouts():
    out = []
    for np in NPS:
        for ni in range(1, np + 1):
            for nk in range(1, np + 1):
                if np % (ni * nk) == 0:
                    out.append((np, (["-ni", str(ni)] if ni > 1 else []) + (["-nk", str(nk)] if nk > 1 else [])))
    return out


def qe_driver():
    axes = qe_axes()
    ug = os.path.join(QE, "Doc", "user_guide.tex")
    sel = [Axis("input", [("%s/%s" % (u[0], u[2]), u) for u in QE_UNITS], None,
                line_of(os.path.join(QE, "test-suite", "jobconfig"), "[ph_base/]"))]
    return Driver("ph.x", os.path.join(QE_BIN, "ph.x"), "mpich", qe_layouts(), sel, lambda s, axes=axes: axes,
                  cite="%s; %s" % (line_of(ug, "(shorthands, respectively"), INPUT_PH))


def npb_space():
    t = os.path.join(NPB, "config", "suite.def.template")
    cite = "%s; %s" % (line_of(t, 'The class is one of "S", "W", "A", "B", and "C"'),
                       line_of(os.path.join(NPB, "Doc", "README.install"), "power-of-2"))
    rows = []
    for c in "SWABC":
        for np in NPS:
            rows.append(dict(stratum="options", driver="mg", mpi="mpich", np=np,
                             exe=os.path.join(NPB, "bin", "mg.%s.%d" % (c, np)), args=[], setup={},
                             choice="CLASS=%s" % c, cite=cite))
    return rows


# ------------------------------------------------------------------ sampling

def draw(rng, drivers, subject):
    """One option configuration: a driver, each selector, a process layout, then k in {0, 1, 2}
    options of the selection changed, each to one of its other documented values."""
    d = rng.choice(drivers)
    sel, sel_args, cites = {}, [], [d.cite] if d.cite else []
    for ax in d.selectors:
        lab, args = rng.choice(ax.values)
        sel[ax.name] = lab
        sel_args.append(args)
        cites.append(ax.cite)
    np, layout = rng.choice(d.layouts)
    k = rng.choice((0, 1, 2))
    cands = d.changes(sel)
    if subject == "qeelph":
        unit = sel_args[0]
        chosen = rng.sample(cands, min(k, len(cands)))
        edit = {}
        for ax in chosen:
            cur = qe_current(unit, ax.name)
            lab, val = rng.choice(ax.others(cur))
            edit[ax.name] = val
            cites.append(ax.cite)
        setup = qe_setup(unit, np, layout, edit)
        return dict(stratum="options", driver=d.name, mpi=d.mpi, np=np, exe=d.exe, args=layout + ["-i", unit[2]],
                    setup=setup, choice="; ".join(["input=%s" % sel["input"]] + (["layout=%s" % " ".join(layout)] if layout else [])
                                                  + ["%s=%s" % kv for kv in edit.items()]),
                    cite="; ".join(cites))
    chosen = rng.sample(cands, min(k, len(cands)))
    args = list(d.base)
    for a in sel_args:
        args += a
    changes = []
    for ax in chosen:
        lab, a = rng.choice(ax.others())
        args += a
        changes.append("%s=%s" % (ax.name, lab))
        cites.append(ax.cite)
    if d.name.startswith("p") and d.name[1] in "sdz":     # SuperLU: grid options, then the matrix last
        mat = args.pop(len(d.base))
        args = layout + args + [mat]
    else:
        args = layout + args
    return dict(stratum="options", driver=d.name, mpi=d.mpi, np=np, exe=d.exe, args=args, setup=d.setup or {},
                choice="; ".join(["%s=%s" % kv for kv in sel.items()] + (["grid=%s" % " ".join(layout)] if layout else [])
                                 + changes), cite="; ".join(cites))


def space_size(drivers, subject):
    """Configurations of the option stratum: selections x layouts x (none, one or two options
    changed)."""
    total = 0
    for d in drivers:
        for combo in itertools.product(*[ax.values for ax in d.selectors]):
            sel = {ax.name: v[0] for ax, v in zip(d.selectors, combo)}
            ns = [len(ax.others(qe_current(combo[0][1], ax.name) if subject == "qeelph" else None))
                  for ax in d.changes(sel)]
            one = sum(ns)
            two = sum(a * b for a, b in itertools.combinations(ns, 2))
            total += len(d.layouts) * (1 + one + two)
    return total


def subjects():
    return {
        "hypre3": dict(tests=lambda: hypre_jobs(os.path.join(H3, "test"),
                                                ["ij", "ams", "lobpcg", "error", "struct", "sstruct", "structmat", "sstructmat"],
                                                ["ij", "ij_assembly", "struct", "struct_migrate", "structmat", "sstruct",
                                                 "sstructmat", "ams_driver"], "openmpi"),
                       drivers=lambda: [ex5_driver("3.2.0"), ij_driver("3.2.0"), petsc_driver()]),
        "hypre": dict(tests=lambda: hypre_jobs(os.path.join(H2, "test"), ["ij", "ams", "struct", "sstruct"],
                                               ["ij", "struct", "sstruct", "ams_driver"], "mpich"),
                      drivers=lambda: [ex5_driver("2.10.1"), ij_driver("2.10.1")]),
        "superlu3d": dict(tests=superlu_tests, drivers=superlu_drivers),
        "qeelph": dict(tests=qe_tests, drivers=lambda: [qe_driver()]),
        "npbmg": dict(tests=lambda: [], drivers=lambda: [], enumerate=npb_space),
        "cabana": dict(tests=cabana_tests, drivers=lambda: [], tests_only=True),
    }


FIELDS = ["subject", "config", "stratum", "driver", "mpi", "np", "exe", "args", "setup", "runs", "choice", "cite"]


def plan(a):
    os.makedirs(a.out, exist_ok=True)
    sizes = []
    for name, s in subjects().items():
        rng = random.Random("%s:%s" % (SEED, name))
        rows = []
        if a.subjects and not re.search(a.subjects, name):
            continue
        if s.get("tests_only"):
            # no driver with documented options: the shipped tests take the whole budget
            # (amendment of 3 Dec for Cabana, README), all of them if they fit
            tests = s["tests"]()
            runs = max(1, BUDGET // len(tests)) if len(tests) <= BUDGET else 1
            picked = tests if len(tests) <= BUDGET else rng.sample(tests, BUDGET)
            for i, r in enumerate(picked, 1):
                rows.append(dict(r, config="t%02d" % i, runs=runs))
            sizes.append(dict(subject=name, tests=len(tests), options=0, drawn_tests=len(picked), drawn_options=0,
                              traced_runs=runs * len(picked)))
        elif "enumerate" in s:
            allc = s["enumerate"]()
            runs = BUDGET // len(allc)
            for i, r in enumerate(allc, 1):
                rows.append(dict(r, config="c%02d" % i, runs=runs))
            sizes.append(dict(subject=name, tests=0, options=len(allc), drawn_tests=0, drawn_options=len(allc),
                              traced_runs=runs * len(allc)))
        else:
            tests = s["tests"]()
            k = min(TESTS_SHARE, len(tests))
            picked = rng.sample(tests, k)
            for i, r in enumerate(picked, 1):
                rows.append(dict(r, config="t%02d" % i, runs=1))
            drivers = s["drivers"]()
            seen, n = set(), BUDGET - k
            tries = 0
            while len(seen) < n and tries < 100000:
                tries += 1
                r = draw(rng, drivers, name)
                key = (r["driver"], r["np"], json.dumps(r["args"]), json.dumps(r["setup"], sort_keys=True))
                if key in seen:
                    continue
                seen.add(key)
                rows.append(dict(r, config="o%02d" % len(seen), runs=1))
            sizes.append(dict(subject=name, tests=len(tests), options=space_size(drivers, name), drawn_tests=k,
                              drawn_options=len(seen), traced_runs=k + len(seen)))
        with open(os.path.join(a.out, "plan-%s.csv" % name), "w", newline="") as fh:
            w = csv.DictWriter(fh, FIELDS, lineterminator="\n")
            w.writeheader()
            for r in rows:
                w.writerow({**{k: r.get(k, "") for k in FIELDS}, "subject": name, "args": json.dumps(r["args"]),
                            "setup": json.dumps(r["setup"], sort_keys=True)})
        print(name, sizes[-1], flush=True)
    path = os.path.join(a.out, "space.csv")
    old = []
    if a.subjects and os.path.exists(path):
        with open(path, newline="") as fh:
            old = [r for r in csv.DictReader(fh) if r["subject"] not in {x["subject"] for x in sizes}]
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(sizes[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(old + sizes)
    return 0


def probes(a):
    """The supplementary probes (README, "Supplementary probes"): points inside the frozen spaces
    chosen with knowledge of the bugs, 3 traced runs each; not part of the blind verdicts."""
    ex2 = os.path.join(PETSC, "src", "ksp", "ksp", "tutorials", "ex2")
    env = {"env": {"LD_LIBRARY_PATH": "/w/%s/arch-ompi-opt/lib" % PETSC}}
    ps = ["-pc_type", "hypre", "-pc_hypre_type", "parasails"]
    ni = QE_UNITS[2]
    P = {
        "hypre3": [("p01", "petsc-ex2", "openmpi", 4, ex2, ps + ["-pc_hypre_parasails_nlevels", "2"], env,
                    "-pc_hypre_type=parasails; -pc_hypre_parasails_nlevels=2 (one change)"),
                   ("p02", "petsc-ex2", "openmpi", 4, ex2, ps + ["-pc_hypre_parasails_nlevels", "2",
                                                                 "-pc_hypre_parasails_thresh", "0.01"], env,
                    "-pc_hypre_type=parasails; -pc_hypre_parasails_nlevels=2; -pc_hypre_parasails_thresh=0.01 (two changes)"),
                   ("p03", "petsc-ex2", "openmpi", 8, ex2, ps + ["-pc_hypre_parasails_nlevels", "2",
                                                                 "-pc_hypre_parasails_thresh", "0.01"], env,
                    "the same at 8 processes")],
        "hypre": [("p01", "ij", "mpich", 4, os.path.join(H2, "test", "ij"), ["-solver", "8"], {}, "-solver=8 (no change)"),
                  ("p02", "ij", "mpich", 8, os.path.join(H2, "test", "ij"), ["-solver", "8"], {}, "-solver=8 at 8 processes")],
        "qeelph": [("p01", "ph.x", "mpich", 4, os.path.join(QE_BIN, "ph.x"), ["-nk", "4", "-i", ni[2]],
                    qe_setup(ni, 4, ["-nk", "4"], {"electron_phonon": "'prt'"}),
                    "input=ph_base/ni.phX.in; layout=-nk 4; electron_phonon='prt' (one change)"),
                   ("p02", "ph.x", "mpich", 8, os.path.join(QE_BIN, "ph.x"), ["-nk", "8", "-i", ni[2]],
                    qe_setup(ni, 8, ["-nk", "8"], {"electron_phonon": "'prt'"}),
                    "input=ph_base/ni.phX.in; layout=-nk 8; electron_phonon='prt' (one change)"),
                   # added after p01 and p02 stopped with ph.x's "El-ph needs a DeltaVscf file": its remedy,
                   # a file name the rule does not sweep, so outside the space (README)
                   ("p03", "ph.x", "mpich", 4, os.path.join(QE_BIN, "ph.x"), ["-nk", "4", "-i", ni[2]],
                    qe_setup(ni, 4, ["-nk", "4"], {"electron_phonon": "'prt'", "fildvscf": "'dvscf'"}),
                    "as p01 with fildvscf='dvscf' (outside the space)"),
                   ("p04", "ph.x", "mpich", 8, os.path.join(QE_BIN, "ph.x"), ["-nk", "8", "-i", ni[2]],
                    qe_setup(ni, 8, ["-nk", "8"], {"electron_phonon": "'prt'", "fildvscf": "'dvscf'"}),
                    "as p02 with fildvscf='dvscf' (outside the space)")],
    }
    # Cabana (added 3 Dec after its pass): the drawn test whose binary holds the bug's test case,
    # t16 (CommunicationPlan at 4 processes), whose analysis ran to the rule's 1 800 s limit
    cab = [r for r in csv.DictReader(open(os.path.join(ROOT, HERE, "plans", "plan-cabana.csv"))) if r["config"] == "t16"][0]
    P["cabana"] = [(c, cab["driver"], "openmpi", int(cab["np"]), cab["exe"], json.loads(cab["args"]),
                    json.loads(cab["setup"]), what) for c, what in
                   (("p01", "t16 analysed at L1 alone (BLIND_SP=0)"), ("p02", "t16 with 4 hours of analysis (BLIND_ATIMEOUT=14400)"))]
    for subj, rows in P.items():
        with open(os.path.join(a.out, "probe-%s.csv" % subj), "w", newline="") as fh:
            w = csv.DictWriter(fh, FIELDS, lineterminator="\n")
            w.writeheader()
            for c, drv, mpi, np, exe, args, setup, choice in rows:
                w.writerow({"subject": subj, "config": c, "stratum": "probe", "driver": drv, "mpi": mpi, "np": np,
                            "exe": exe, "args": json.dumps(args), "setup": json.dumps(setup, sort_keys=True), "runs": 1 if subj == "cabana" else 3,
                            "choice": choice, "cite": "README, Supplementary probes"})
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("plan")
    q.add_argument("--out", default=os.path.join(HERE, "plans"))
    q.add_argument("--subjects", help="a regular expression: only these subjects (the others' plans stay)")
    q = sub.add_parser("probes")
    q.add_argument("--out", default=os.path.join(HERE, "plans"))
    a = p.parse_args()
    os.chdir(ROOT)
    return {"plan": plan, "probes": probes}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
