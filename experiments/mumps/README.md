# MUMPS 5.9.2: the example drivers

A blind scan of 3 Dec 2026, a declared addition after the uniform campaign (the fifth of the
day's scans, after hypre's, SuperLU_DIST's, ParHIP's and LAMMPS's suites were started;
[docs/findings.md](../../docs/findings.md)): the shipped example
drivers are traced and analysed first, the findings committed (the pre-registration), and only
then is MUMPS's communication code read. The reason to look here: MUMPS is a multifrontal solver
whose factorization is driven by asynchronous messages taken with `MPI_Iprobe(MPI_ANY_SOURCE,
MPI_ANY_TAG)`; the screen of 26 Oct read MUMPS 5.8.1 and called its dispatcher intended, but
never traced it.

MUMPS 5.9.2 (the release of Nov 2026, `MUMPS_5.9.2.tar.gz` from mumps-solver.org, sha256
652d28a9...0ff19 as the download page gives it), parallel version, all four arithmetics, Ubuntu's
ScaLAPACK and METIS, PORD, no OpenMP, gfortran and gcc 13, MPICH 4.2.0 (`build.sh`, image of
`Dockerfile`: MUMPS is Fortran, and Open MPI's Fortran bindings bypass the tracer). Runs are
started by Open MPI's `mpirun` (Ubuntu's MPICH is built with PMIx; its hydra starts singletons).
Ran on apollo, CPUs 4-11,36-43, in place of a-p13, whose disk was full that day.

What was read before the pre-registration: `examples/README` (the commands), the input format of
`examples/input_simpletest_*` and the `READ`/`WRITE` lines of `examples/dsimpletest.F`,
`Make.inc/Makefile.debian.PAR` (the build template), and what the analysis and `stretto sites`
print. Nothing of `src/`.

## Blind scan (pre-registration)

**What ran.** `scan.sh` (`RUNS=3`), 3 Dec 01:13-01:22 +08: the cases of [cases.tsv](cases.tsv),
each traced three times and analysed at L1 (`--no-order --no-sp`): `c_example` and
`multiple_arithmetics_example` at 3 ranks and `?simpletest` at 2 ranks on the shipped inputs (the
commands of `examples/README`), and `dsimpletest` and `zsimpletest` on two larger inputs of the
same format at 2, 3 and 4 ranks. Deviation, declared: the shipped inputs have 5 unknowns, so the
larger inputs are generated (`gen_input.py`: the 5-point operator of a 20 x 20 and a 40 x 40 grid
with an unsymmetric term, right-hand side `A * ones`); the drivers are unchanged. 54 runs. Tables:
[scan-mpich-runs.csv](scan-mpich-runs.csv) (per run), [scan-mpich-sites.csv](scan-mpich-sites.csv)
(per run, site, class and tags), [cycles-mpich.csv](cycles-mpich.csv) (`../scan_cycles.py`: the
records of every observed `2-buffering` cycle), [alt-calls-mpich.csv](alt-calls-mpich.csv)
(`../dolfinx/alt_calls.py`: whether each alternative stays between two collectives). The traces
were analysed at 07216fc; the tables were made with the scripts of this commit.

**The runs.** All 54 exit 0; the 51 runs of `?simpletest` and `c_example` print their solution
(the generated inputs: all ones to 1e-14); `multiple_arithmetics_example` sends no point-to-point
message. Every call site of the Fortran drivers' library is the same few addresses in MPICH's
Fortran bindings (`libmpichfort.so.12`), so findings are named by their message tags.

**Findings.** 30 reports complete, 24 degraded only by `--no-order`:

| # | Finding | Runs (of 54) | Per run |
|---|---|---|---|
| M1 | probe alternatives (`probe-alt`) of the `MPI_Iprobe(ANY_SOURCE, ANY_TAG)` loop: another sender's message of tags 3, 11, 14, 21 or 27 | 27 | 5-42 |
| M2 | flag flips (`probe-flip`, `probe-unflip`) at the same probes, tags 2, 3, 11, 14, 21, 27 | 51 | 4-116 |
| M3 | receive alternatives (`1f`) of tags 13 and 54 (named-tag receives from any source), and of a wildcard receive taking tag 3 | 24 | 2-8 |
| M4 | observed `2-buffering`: the observed run deadlocks below an eager limit of 4 bytes (18 runs), 332 bytes (2) or 3 404 bytes (1) | 21: `c_example` 3 of 3, and 3 of 3 of each of `?simpletest` on the grids at 3 ranks (40 x 40) and 4 ranks (both) | 1 |

Every M4 cycle has the same shape (`cycles-mpich.csv`): two ranks each wait (`MPI_Wait`) for an
earlier `MPI_Isend` of 4 bytes (tag 21 in `c_example`, 14 or 11 and 14 in the grid runs, on the
solver's communicator) to be received, before they reach the probe and receive that would take
the other's message. All 651 receive and probe alternatives that observe a message stay between
the same two collectives; 1 363 are flag flips, which `alt_calls.py` does not place.

**Questions for the reading.** M4: which routine waits on its 4-byte `MPI_Isend` before it
receives, and does the run hang when the library buffers nothing (an untraced run with Open MPI's
eager limit forced to 0 payload bytes); does a wait that keeps receiving, or a receive posted
first, remove that? M1-M3: does the dispatcher take any message in any order (each handled by its
tag and source), and do the tag-13 and tag-54 receives store what they get by source?

## Verdicts (after the pre-registration, 678a080)

Read from 01:40 +08: `src/mumps_tags.h`, `src/mumps_comm_buffer_common.F` (`MUMPS_BUF_SEND_1INT`,
`BUF_LOOK`, `MUMPS_BUF_FREEREQUESTS`), `src/dbcast_int.F`, the receive loops of the solve
(`dsol_bwd_aux.F:1020-1060`, `dsol_fwd_aux.F:1080-1100`), `DMUMPS_BACKSLV_TRAITER_MESSAGE`
(`dsol_bwd_aux.F:1150-1200`) and the gather and scatter loops of `dsol_c.F` (1460-1500,
2195-2260). The tags of the findings are those of the solve: 3 `NOEUD` (reused by the backward
solve), 11 `ContVec`, 13 `GatherSol`, 14 `RACINE_SOLVE`, 21 `TERMBWD`, 27 `UPDATE_LOAD`, 54
`ScatterRhsI`.

| # | Verdict | Why |
|---|---|---|
| M4 | **false alarm, the tool's known one** (docs/findings.md, defects: StarPU-MPI's polling loop) | every node of the 21 cycles that `cycles-mpich.csv` lists as a wait is a successful `MPI_Test` (76 of 76, record by record), not a wait: before each send, `BUF_LOOK` (`mumps_comm_buffer_common.F:336`) frees the buffer slots of completed sends with `MPI_TEST` (`MUMPS_BUF_FREEREQUESTS`, :241, :257). Without buffering the test returns false, the slot stays taken, and the rank goes on to its probe and receive. Untraced, Open MPI's eager limit forced to 0 payload bytes (`eager.sh`, [eager-openmpi.csv](eager-openmpi.csv), the Open MPI build of `build.sh`): 50 of 50 runs of the five cases with a cycle and 10 of 10 of one without pass with the right solution, and 60 of 60 at the defaults |
| M1, M2 | harmless by design | the solve's loops probe `(ANY_SOURCE, ANY_TAG)`, receive the probed message by its status's source and tag, and dispatch on the tag; every message names its node and rows in its contents. A rank leaves the backward solve when it has counted a `TERMBWD` from every other rank (`NBFINF`, :1186-1187); a rank sends `TERMBWD` after its last `NOEUD`, and messages of one sender on one communicator do not overtake, so no `NOEUD` is left behind. The 166 cross-tag alternatives (a probe that saw tag 3 could see a 21, or 11 against 14) are of the same phase |
| M3 | harmless by design | the master's `GatherSol` receives (`dsol_c.F:1474`) unpack the row indices each message carries and count the rows; the `ScatterRhsI` receives (:2210, :2239) answer the status's source (`PROC_WHO_ASKS`) |

**Forced replays** (`replay.sh`, [replay-mpich.csv](replay-mpich.csv)): 10 sampled alternatives,
flips included, of each of four traces (`c_example`, `dsimpletest` 20 x 20 at 3 ranks and
40 x 40 at 4, `zsimpletest` 20 x 20 at 4). 20 of 40 replays applied their pins and finished with
the control's solution, byte for byte; 19 ended with the replay library's misapplied-pin exit
(86), 18 of them with their control too, and one finished without its pin applied. The
library names a wildcard probe by its ordinal among the rank's wildcard probes, and MUMPS's
polling loops make that count differ from run to run (the same limit as VTK's two drain loops,
docs/findings.md, "Not yet traced"): inconclusive, not a failure.

No bug found. What the tool did: M4 was the scan's only finding that claimed a consequence, and
it is the documented false alarm of a cycle through successful tests; the rest are order-free
dispatch, as the 26 Oct screen had said by reading.

## Files

`Dockerfile`, `build.sh` (`MPI=openmpi` for the untraced build, `VARIANT`/`PATCH` for a patched
copy), `gen_input.py`, `cases.tsv`, `scan.sh`, `eager.sh`, `replay.sh` with `mumps-input.sh`,
and the tables named above.
