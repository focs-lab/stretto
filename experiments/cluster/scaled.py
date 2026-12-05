"""The campaign's subjects at more ranks on the cluster (series S4 of 5 Dec 2026): configurations
added to experiments/protocol/subjects.py at run time, without editing that frozen file.

The uniform campaign (experiments/protocol/RULE.md) ran every subject at 3 to 32 ranks on one
machine. The series asked on 5 Dec 2026 runs its protocol, unchanged (N = 40 per tool and
version, T calibrated on the cluster's nodes, the replays of Section 6), on the subjects whose
inputs grow with the ranks, at 64, 128 and 256 ranks over 4 nodes. It is a declared addition:
its cells are named apart from the campaign's ("s64", "A-s64", ...) and are compared with them,
never pooled. The configurations, one per subject and process count N:

  hypre      HYPRE 2.10.1 / 2.11.0 `ij -solver 8 -pout 0` on a 3D process grid P (-P) and a grid
             of 5 x 5 x 5 points per rank (-n 5P): 125 rows a rank, the campaign's np 8 density
             (its default 10^3 grid over 8 ranks); more ranks, more neighbours with requests
  hypre3     HYPRE 3.2.0 ex5, two levels: ex5's -n is the side of the global n x n grid; n =
             round(sqrt(136 N)) keeps the campaign's np 8 density (33^2 / 8 = 136 rows a rank)
  petsc      PETSc ex2 on HYPRE 3.2.0, two levels: -m = -n = round(sqrt(288 N)), the campaign's
             48 x 48 over 8 ranks (288 rows a rank)
  npbmg      NPB MG 2.4.1 / 3.3.1 at classes A and B ("A-s64", "B-s64"; the campaign's class S),
             each judged by its class's verification norm (NPB 3.3.1's mg.f), within 1e-8
  superlu3d  SuperLU_DIST 9.3.1 / fix on blk48x64, 64 independent 48 x 48 grid operators
             written by the campaign's generator (experiments/superlu3d/blkdiag.py 48 64,
             147 456 rows), on an R x C x 1 grid (the campaign's grids have d = 1), Open MPI
  stempy     stempy 3.3.5 / 3.3.6, 32 scan positions a rank (the campaign's 256 over 8)
  mfem332    MFEM 3.3.2 / 3.4, the two meshes' sides times sqrt(N / 8) (16 16 30 7 at 8 ranks)

STRETTO_SCALED_NPS names the counts (default "64 128 256"; the two-node emulation tests 4 and
8, whose grids follow the same rules). install() adds the configurations to subjects.subjects(),
makes subjects.program take NPB MG's binary of the configuration's class, run.judge judge NPB MG
by that class's norm, and plan.must_procs count MUST's tool processes at the new counts (the
centralised layout beyond the 36 run threads, run.must_layout's rule: one tool process).
experiments/cluster/job.py calls it in every process of the protocol when STRETTO_SCALED is set.
"""
import math
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
APPS = os.path.join(ROOT, "third_party", "apps")
SUBJECTS = ("hypre", "hypre3", "petsc", "npbmg", "superlu3d", "stempy", "mfem332")
# NPB 3.3.1's verification values of the L2 norm (NPB3.3-MPI/MG/mg.f, verify), by class
MG_REFERENCE = {"S": 0.5307707005734e-04, "W": 0.6467329375339e-05, "A": 0.2433365309069e-05,
                "B": 0.1800564401355e-05, "C": 0.5706732285740e-06}
MG_CLASSES = ("A", "B")
SLU_MATRIX = ("blk48x64", 48, 64)          # blkdiag.py m k
SLU_SHA256 = "511c521372444958ce12908f44c1f8279b1cea6c50334e4893823de08e9b3171"   # blkdiag.py 48 64, seed 1
SLU_MPI = "openmpi"


def nps():
    return [int(x) for x in os.environ.get("STRETTO_SCALED_NPS", "64 128 256").split()]


def grid3(n):
    """A 3D process grid of n ranks, as even as powers of two allow (x >= y >= z)."""
    p = [1, 1, 1]
    i = 0
    while n > 1:
        if n % 2:
            raise ValueError("no grid for %d ranks" % n)
        p[i % 3] *= 2
        n //= 2
        i += 1
    return sorted(p, reverse=True)


def grid2(n):
    """An R x C grid of n ranks, R <= C, R a power of two as near sqrt(n) as divides it."""
    r = 2 ** int(math.log2(math.isqrt(n)))
    while n % r:
        r //= 2
    return r, n // r


def mg_judge(cls):
    ref = MG_REFERENCE[cls]
    norm = re.compile(r"L2 Norm is\s+(\S+)")

    def judge(stdout):
        m = norm.search(stdout)
        if not m:
            return "no norm"
        try:
            v = float(m.group(1).replace("D", "E"))
        except ValueError:
            return "norm " + m.group(1)
        return "ok" if abs(v - ref) / ref <= 1e-8 else "norm " + m.group(1)
    return judge


def configs(n):
    """{subject: {config: entry}} at n ranks."""
    px, py, pz = grid3(n)
    r, c = grid2(n)
    f = math.sqrt(n / 8)
    out = {
        "hypre": {"s%d" % n: {"np": n, "args": ["-solver", "8", "-pout", "0", "-P", str(px), str(py), str(pz),
                                                 "-n", str(5 * px), str(5 * py), str(5 * pz)]}},
        "hypre3": {"s%d" % n: {"np": n, "args": ["-solver", "8", "-sai_levels", "2", "-n", str(round(math.sqrt(136 * n)))]}},
        "petsc": {"s%d" % n: {"np": n, "args": None}},
        "npbmg": {"%s-s%d" % (k, n): {"np": n, "class": k} for k in MG_CLASSES},
        "superlu3d": {"%s-s%d-%s" % (SLU_MATRIX[0], n, SLU_MPI): {
            "np": n, "mpi": SLU_MPI,
            "args": ["-r", str(r), "-c", str(c), "-d", "1", os.path.join(APPS, "superlu3d", "mats", SLU_MATRIX[0] + ".mtx")]}},
        "stempy": {"s%d" % n: {"np": n, "args": [str(32 * n), "12", "5"]}},
        "mfem332": {"s%d" % n: {"np": n, "args": [str(round(16 * f)), str(round(16 * f)), str(round(30 * f)),
                                                   str(round(7 * f))]}},
    }
    m = round(math.sqrt(288 * n))
    import subjects as protocol_subjects
    ps = list(protocol_subjects.PS)
    ps[ps.index("-m") + 1] = ps[ps.index("-n") + 1] = str(m)
    out["petsc"]["s%d" % n]["args"] = ps
    return out


def scaled(S):
    """S (subjects.subjects()) with the configurations at every count of nps() added."""
    for n in nps():
        for name, cs in configs(n).items():
            for config, c in cs.items():
                c.setdefault("mpi", S[name]["mpi"])
                c["scaled"] = True
                S[name]["configs"][config] = c
    return S


def must_extra(n):
    """MUST's tool processes at n ranks: run.must_layout's rule, distributed at fan-in 4 where it
    fits the 36 run threads (n / 4 + 2 tool processes), else the centralised layout's one."""
    return n // 4 + 2 if n + n // 4 + 2 <= 36 else 1


_installed = []


def install(run=None):
    """Add the configurations to the campaign's modules in this process (idempotent)."""
    import plan
    import subjects as protocol_subjects
    if not _installed:
        base, program = protocol_subjects.subjects, protocol_subjects.program

        def subjects_scaled():
            return scaled(base())

        def program_scaled(s, config, version):
            exe, args = program(s, config, version)
            cls = s["configs"][config].get("class")
            if cls and s.get("name") == "npbmg":
                exe = re.sub(r"/mg\.S\.(\d+)$", r"/mg.%s.\1" % cls, exe)
            return exe, args
        protocol_subjects.subjects, protocol_subjects.program = subjects_scaled, program_scaled
        for n in nps():
            plan.MUST_EXTRA.setdefault(n, must_extra(n))
        _installed.append(True)
    if run is not None and not getattr(run, "_scaled_judge", False):
        judge = run.judge

        def judge_scaled(s, version, config, proc_out, wd):
            cls = s["configs"].get(config, {}).get("class")
            if cls and s.get("name") == "npbmg":
                s = dict(s, judge=mg_judge(cls))
            return judge(s, version, config, proc_out, wd)
        run.judge, run._scaled_judge = judge_scaled, True


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--build"]:
        # what job.sh's scaledbuild step builds, as shell assignments
        print("MG_CLASSES='%s' SCALED_NPS='%s' SLU_MATRIX='%s %d %d %s'"
              % (" ".join(MG_CLASSES), " ".join(map(str, nps())), *SLU_MATRIX, SLU_SHA256))
        sys.exit(0)
    sys.path.insert(0, os.path.join(ROOT, "experiments", "protocol"))
    install()
    import subjects as protocol_subjects
    S = protocol_subjects.subjects()
    for name in SUBJECTS:
        for config, c in S[name]["configs"].items():
            if c.get("scaled"):
                exe, args = protocol_subjects.program(S[name], config, "bug")
                print(name, config, c["np"], c["mpi"], os.path.relpath(exe, ROOT), " ".join(args))
