# Blind user: would Stretto find the races without knowing them?

A declared addition of 3 Dec 2026 (UTC+8), after the uniform campaign ([../protocol](../protocol/README.md))
and its triage rule T. Question (brief dated 4 Dec): if Stretto were run blind on these codes, would it find
the races? Each of the eleven real MPI bugs ([docs/findings.md](../../docs/findings.md)) was run in
the campaign in a configuration chosen by someone who knew the bug (HYPRE 3.2.0: ParaSails with
`nlevels` >= 2; SuperLU_DIST: a reducible matrix and the 3D solve; QE: LSDA, `electron_phonon='prt'`,
a chosen k point and >= 3 pools). Given that configuration, T reports the bug's site in 28 of 28
campaign configurations. This experiment replaces the knowing choice by a rule that uses public
material only, fixed and committed before any traced run.

## Pre-registration (committed before any traced run)

**Bias stated up front.** The rule was written on 3 Dec 2026 by an author who knows the bugs and
their triggering configurations. The guards: the rule below is generic (the same for every subject,
written before the subjects' option lists were instantiated), every option and value comes from a
public source cited in the plan's `cite` column, the sample is drawn by a fixed seed, and every
judgement call is listed under "Judgement calls" with the way it was decided. Nothing below was
changed after the plans were drawn.

### Subjects

The first five of the brief's priority list: HYPRE 3.2.0 (`hypre3`), SuperLU_DIST 9f7c819 = 9.3.1
(`superlu3d`), Quantum ESPRESSO 615e40c (`qeelph`), NPB MG 2.4.1 (`npbmg`), HYPRE 2.10.1 (`hypre`),
each at the campaign's version with the bug. The other six (deal.II 9.3.0-rc1, Cabana, stempy,
MFEM 3.3.2, LAMMPS 2017, deal.II NBX) are not in this pre-registration; if they are added, each
gets its own space committed before its runs.

Builds ([build.sh](build.sh), in `stretto-exp:24.04` on a-p13): fresh copies of the campaign's
source archives under `third_party/blind/` with the campaign's compilers and flags, plus the drivers
the campaign did not build: HYPRE 3.2.0 (Open MPI, `-O2 -g`) with its regression drivers and
`examples/ex5`; HYPRE 2.10.1 (MPICH, the campaign's flags) with the same; SuperLU_DIST in every
precision with its tests (Open MPI); NPB MG 2.4.1 classes S, W, A, B, C at 2, 4, 8 processes
(MPICH). PETSc 3.26.0's `ex2` (with its bundled HYPRE 3.2.0) and QE's `pw.x`, `ph.x` are the
campaign's builds (`third_party/apps`, hard links of a-p13's `protocol/repo43`).

### The rule

1. **Drivers.** Two strata per subject.
   - *Shipped tests*: the version's own registered test command lines, as shipped, at their own
     process count, from 2 to 16 processes (one process has no message to race). HYPRE: every
     `mpirun` line of `src/test/TEST_<dir>/*.jobs` whose driver is built (3.2.0: `ij ams lobpcg
     error struct sstruct structmat sstructmat`; 2.10.1: `ij ams struct sstruct`), run in a copy of
     the test directory as `runtest.sh` does. SuperLU_DIST: the CTest registrations
     (`inputs/superlu-ctest.json`). QE: the `ph.x` runs of the test-suite's `jobconfig` (code 2),
     at the suite's `TESTCODE_NPROCS=4`, each after its `pw.x` run. NPB MG ships no tests.
   - *Documented options*: the drivers the documentation names, with their documented options.
     HYPRE 3.2.0: `examples/ex5` and `test/ij` (their `-help`), and PETSc's KSP tutorial `ex2`
     with `-pc_type hypre` and the `PCHYPRE` options its `-help` prints (the drivers were named in
     the brief of 4 Dec). HYPRE 2.10.1: `ex5` and `ij`. SuperLU_DIST: the programs
     `EXAMPLE/README` describes (`p?drive3d`, `p?drive3d1-3`, `p?drive`, `p?drive1-4` and their
     `_ABglobal` forms) in every precision built, on the README's matrices (`g20.rua`, `big.rua`;
     `cg20.cua` for complex). QE: `ph.x` on the inputs of the test-suite stratum. NPB MG: `mg`.
2. **Values.** An option is swept when its documentation lists its values: an enumeration (a
   list in the `-help` text, PETSc's "(choose one of)", INPUT_PH's `opt -val`), a switch
   (TRUE/FALSE, a flag, a `-h` entry that is a yes/no question), or a number for which the
   version's user guide has a table of suggested values (HYPRE's ParaSails `nlevel`, `thresh`,
   `filter`; FSAI's three). Other numbers keep their defaults. Left out by kind: output, printing,
   logging, viewing, debugging, timing, files, restart and I/O, GPU. An option whose help text
   names a component (ParaSails, FSAI, the Hybrid solver) applies only when that component is
   selected.
3. **Selections and layouts.** Options that choose the solver or program (`ij`/`ex5 -solver`,
   `-pc_hypre_type`, the SuperLU program and matrix, QE's input, NPB's class) are selections, drawn
   in every configuration. Process counts {2, 4, 8}; SuperLU_DIST's grid takes every
   factorisation `-r x -c` (`x -d`, `d` a power of two, README:49) of the count; QE's layout every
   `-ni`, `-nk` with `ni * nk` dividing it (user guide, "Choosing parameters"); NPB MG's counts are
   powers of two (README.install:25).
4. **Space.** Shipped tests, plus every selection x layout with none, one or two of its swept
   options changed from the configuration's own value (the default, or the value a QE input
   gives) to another documented value. Changed options are passed explicitly; the others are not
   passed. Sizes in [plans/space.csv](plans/space.csv): HYPRE 3.2.0 846 tests and 318 564 option
   configurations, HYPRE 2.10.1 388 and 29 412, SuperLU_DIST 26 and 962, QE 3 and 34 656, NPB MG
   15 (no tests).
5. **Sample** ([space.py](space.py), seed `blind-20261204:<subject>`, labelled with the brief's date): 40 traced runs per
   subject, one per configuration. Up to 20 shipped tests drawn uniformly without replacement;
   the rest of the budget in option configurations, each drawn as: a driver uniformly, each
   selection uniformly, a layout uniformly, k uniformly from {0, 1, 2}, k distinct swept options
   uniformly, each a uniformly drawn other value; duplicates drawn again. A subject whose whole
   space has at most 40 configurations (NPB MG, 15) runs every configuration
   floor(40/size) = 2 times. The plans: [plans/plan-&lt;subject&gt;.csv](plans/) (command, setup,
   what was drawn, and the citations of every option and value).
6. **Each traced run.** In `stretto-exp:24.04` on a-p13 (CPUs 0-7,40-47 and 16-19,56-59), the
   campaign's launcher settings (each rank on its own hardware thread), `OMP_NUM_THREADS=1`, a fresh
   run directory (the test directory or input copied in, untraced preparation runs first), the
   tracer preloaded; timeout 600 s (QE 1 200 s), a trace above 1 500 MB is stopped, one above
   400 MB is not analysed. Analysis as the campaign's `run.py` did for these subjects
   (`stretto.report.analyze`, L1, no single-path explorer), 1 800 s at most.
7. **Triage rule T, unchanged** ([../protocol/triage.py](../protocol/triage.py)): per configuration
   with n traced runs, keep the predicted findings (every level but `observed`), group them by the
   site of the call whose outcome changes (`triage.site_key`; a Fortran binding's site told apart
   by the tag), report a site found in at least ceil(n/2) traces. With n = 1 that is every site with
   a predicted finding.
8. **Replay rule.** For every reported site of every configuration: one forced replay of the first
   alternative with pins at that site (traces in run order, then the report's order;
   `waitany-order` has no pin), and its control, with the campaign's harness
   (`stretto.confirm.run_checked`, as `../protocol/fixreplays.py`), timeout max(60, 5 x the traced
   run's seconds) up to 900 s. Without knowing the bug there is no judge, so a replay is judged
   against its control: *changed* when every required pin matched, none was misapplied, the control
   finished with exit status 0, and the replay did not (a hang past the timeout, a non-zero exit, a
   signal) or its standard output differs from the control's (lines naming times, dates, memory,
   hosts or the tool dropped; numbers equal within a relative 1e-6 or an absolute 1e-10, other
   words exactly); *like-control* when it matched and finished the same; *not-realised* when a
   required pin did not match; *inconclusive* when a pin was misapplied, a run killed, or the
   control did not finish with status 0. A site with no pinned alternative is "no pin".
9. **Verdicts per bug.** *Reached*: some traced run executes the bug's call site at all.
   *Found blind*: the bug's site is among T's reported sites in some configuration AND that
   configuration's replay at the site is *changed* beside a correct control. Recorded beside it,
   as diagnostics computed after the runs: whether the subject's campaign classifier names the bug
   in the trace (`named`), T's reported sites (total, distinct, how many are not the bug's: false
   leads, and how many of those a replay "confirms"), replays spent, and machine time (traced runs
   with their preparation, analyses, replays).
10. **The bug's site** (for matching after the runs; taken from the campaign's triage tables,
    `experiments/results/triage/sites.csv`):
    - HYPRE 3.2.0 and 2.10.1: `ReceiveRequest` in `distributed_ls/ParaSails/ParaSails.c` (the
      probe of the requests; any build of the version);
    - SuperLU_DIST: the L-solve receive of the 3D solve, `[sdz]ForwardSolve3d_newsolve_reusepdgstrs`;
    - QE: the receives of `elph_prt` (`PHonon/PH/elphon.f90`), the MPICH Fortran binding's receive
      with tag 4 x or 6 x the image's process count, in a run with `electron_phonon='prt'`;
    - NPB MG: the exchange receives of `mg.f` (the binding's `mpi_irecv`, any tag), the only
      receives of the program.
    Reached is decided from every record of the trace (its call site named by addr2line).
11. **Triggering configuration inside the space?** Decided after this commit, by checking the
    campaign's configuration (`experiments/protocol/subjects.py`) against rules 1-4, and written in
    the result section below.

### Judgement calls, decided before the runs

- **PETSc `ex2` is a driver of HYPRE 3.2.0**, and only its `PCHYPRE` options are swept (the subject
  is HYPRE, not PETSc). `ams` and `ads` are left out: their `-help` run already fails (exit 83,
  they need a discrete gradient that `ex2` does not give).
- **Changed options are passed, unchanged ones are not.** A user who changes `nlevels` passes
  `-pc_hypre_parasails_nlevels`; a default is not restated. (PETSc 3.26 ignores `nlevels` unless
  `thresh` is also given; this is known to the author and is the reason the call is named here.)
- **`ij -mxl`** is documented as "maximum number of levels (AMG, ParaSAILS)"; for the ParaSails
  solvers it takes the user guide's `nlevel` values. (`ij` resets it to 1 for solvers 8 and 18.)
- **QE's test inputs are limited by pseudopotentials.** Downloading the test-suite's
  pseudopotentials was refused in this session, so the QE strata use the three `ph.x` inputs whose
  pseudopotentials are present: `ph_2d` and `ph_ahc_diam` (QE's own `pseudo/`) and `ph_base`'s
  Ni case (its pseudopotential was fetched by the campaign because of the bug). The Ni case is the
  campaign's base input; it is in the space because it is a shipped test, and its presence among
  the three is owed to the bug. The other 15 `ph_*` directories are out.
- **QE's `kx`, `ky`, `kz`** (the k point `electron_phonon='prt'` prints) are not in INPUT_PH, so
  they are not swept; `-nb`, `-nt`, `-nd` are left out of the layout (the user guide advises
  against band and task groups for small cases; `-nd` needs ScaLAPACK, not built).
- **SuperLU_DIST's README** names its fourth 3D program `pddrive3d2.c` a second time with
  `pddrive3d3`'s description: a typo, `pddrive3d3` is included. `pddrive4` prints no `-h`; it runs
  with the matrix alone. `g4.rua`, in the directory but not in the README, is out.
- **NPB MG's class D** (README line 51) is left out: its documented size needs more than the
  container's 24 GB.

## Amendment: Cabana (declared 3 Dec, before any Cabana run)

The sixth subject of the brief's list, added under the same rule because its shipped tests are
cheap to run. Cabana fbbcc37f (the campaign's version with the bug), built with the campaign's
options and every unit test (`build.sh cabana`): CTest registers 132 tests, 56 of them MPI tests
at 2 or 4 processes (28 GoogleTest binaries, each at 1, 2, 4 and 40; the 1- and 40-process ones
are out by rule 1; `inputs/cabana-ctest.json`). Cabana's drivers are its unit tests, whose
options are GoogleTest's, not the library's, so there is no option stratum, and the shipped tests
take the whole budget: 40 of the 56 drawn by the same seeded rule
([plans/plan-cabana.csv](plans/plan-cabana.csv)). Each runs a whole binary, every test case in
it. Analysis as the campaign's for Cabana: L1 with the single-path explorer (`subjects.py`,
`sp=True`; `blind.py` now takes the setting from there, which leaves the five subjects above at
L1). The bug's site: `Cabana::CommunicationPlan<...>::createWithoutTopology`, the campaign's.

## Supplementary probes (declared 3 Dec, while the main runs were under way, before the probes ran)

Not part of the blind verdicts. A miss of the sample can have two causes: the space holds no
configuration that triggers the bug, or it holds some and the 40 draws missed them. To tell the
two apart for each bug, a few points of the frozen space, chosen *with* knowledge of the bug, are
run with 3 traced runs each (T then reports a site found in at least 2 of the 3), T and the
replay rule applied unchanged ([plans/probe-&lt;subject&gt;.csv](plans/), `space.py probes`):

- HYPRE 3.2.0, PETSc `ex2` with ParaSails at the driver's default size: `nlevels` 2 alone (one
  change; PETSc 3.26 ignores it without `thresh`), and `nlevels` 2 with `thresh` 0.01 (two
  changes), at 4 processes, the latter also at 8;
- HYPRE 2.10.1: `ij -solver 8` (a selection, no change) at 4 and at 8 processes;
- QE: the `ph_base` Ni input with `electron_phonon='prt'` (one change) at 4 processes with
  `-nk 4` and at 8 with `-nk 8`;
  Added 3 Dec after both stopped at once with ph.x's "El-ph needs a DeltaVscf file" (6 of 6
  runs), before the additions ran: the same two with `fildvscf='dvscf'`, the error's remedy. A
  file name is not a swept option, so these two are outside the space: they show what a user who
  follows the error message would see;
- SuperLU_DIST: no run. The bug needs a reducible matrix; [components.py](components.py) counts
  the connected components of the symmetrised pattern of the README's matrices (and `g4.rua`):
  `g20.rua`, `big.rua`, `cg20.cua` and `g4.rua` have one each, so no configuration of the space
  has the overlap the bug needs;
- NPB MG: none needed, every configuration of its space runs twice.
- Cabana (added 3 Dec after its pass, before these ran): the pass drew both registrations of the
  binary that holds the bug's test case (t39 at 2 processes, t16 at 4), and t16's analysis ran to
  the 1 800 s limit. Two settings outside the rule, one traced run each of t16: the analysis at
  L1 alone (no single-path explorer, `BLIND_SP=0`), and the campaign's L1+SP with a 4-hour limit
  (`BLIND_ATIMEOUT=14400`); T and the replay rule unchanged.

## Rechecks of the confirmations (declared 3 Dec, after the first "changed" verdicts, before any recheck)

Rule 8 judges a replay by its output against one control's. The first "changed" verdicts (HYPRE
3.2.0's `ij -lobpcg`, whose LOBPCG seeds its vectors from the clock, and one at HYPRE 2.10.1's
bug site, whose replay and control gave equal output when run again) raise the question whether
an output difference comes from the pinned alternative or from the program's own run-to-run
variation. So every "changed" replay is run again 3 times with its control, and its control 3
times against a second control (`blind.py recheck`, `rechecks.jsonl`), each pair judged as rule
8 judges a replay. The verdicts of rule 8, and with them "found blind", stay as they are; the
rechecks are reported beside them: a "changed" verdict *holds* when its replay differs from the
control in at least 2 of the 3 new pairs and no control differs from the second control (written
down when the HYPRE rechecks had run and the others had not). From now on a replay that differs records the first lines that
differ (`differing`), which the earlier ones did not keep.

## Deviations during the runs

- **A full disk.** At 07:39 UTC (a-p13's clock) a write to a-p13's shared filesystem failed with
  "No space left on device" (123 GB were free before and after; this track held under 2 GB). The
  HYPRE 2.10.1 replay pass stopped while copying a test directory, and the SuperLU_DIST pass that
  followed it in the same container ended at once with an empty log. Both were started again (the
  harness resumes; no row was lost or written twice). The 9 HYPRE 2.10.1 replays judged
  "changed" just before (configurations o02, o12, o15, consecutive in the pass) do not come back
  in their rechecks (below); the earlier replays did not keep their whole output, so the cause of
  their difference is not known.
- **Parallel workers.** The first SuperLU_DIST and Cabana passes ran one configuration at a time,
  and several analyses ran to the 1 800 s limit; both were stopped and run again as parallel
  workers over disjoint sets of configurations, each in an output directory of its own (`cabana`,
  `cabana-w2` to `-w4`, `superlu3d`, `superlu3d-w2` to `-w5`); the runs interrupted by the stop
  (SuperLU_DIST t11 and o04, Cabana t13) were traced again from the start.
- **SuperLU_DIST's bug site in other precisions.** Rule 10 names the double-precision function,
  `[sdz]ForwardSolve3d_newsolve_reusepdgstrs`; in single and complex precision the function is
  `..._reusepsgstrs` and `..._reusepzgstrs`. The matching was corrected while the runs were under
  way, and the three complex 3D configurations analysed before (o13, o14, o16) were traced again
  ([results/](results/) holds only the corrected rows; the first ones are in
  `superseded.jsonl` of their directories on a-p13, not committed).

## Result

230 traced runs of 215 configurations, 3 Dec on a-p13 in `stretto-exp:24.04`; tables in
[results/](results/) (`runs.csv` per traced run, `sites.csv` per configuration and site with
T's verdict, the replay's and the rechecks', `summary.csv` per bug; `results/probes/` the same for
the probes). Machine time, summed over the workers: 5.35 hours (traced runs with their preparation
0.44, analyses 4.15, replays 0.76), plus the rechecks and probes.

| bug | configurations (traced runs) | reached | bug's alternative predicted | T: sites (at the bug's site) | false leads: replay "changed" (holds) | replays | found blind: rule 9 (after recheck) | triggering configuration in the space |
|---|---|---|---|---|---|---|---|---|
| HYPRE 3.2.0 ParaSails levels | 40 (40) | 3 | 0 | 91 (1) | 3 (0) | 91 | no (no) | campaign's: no; others: yes, 1 in 900 option draws |
| SuperLU_DIST 9.3.1 3D solve | 40 (40) | 5 | 0 | 93 (4) | 8 (0) | 93 | yes (no) | no: no shipped matrix is reducible |
| QE elph_prt spins | 40 (40) | 0 | 0 | 0 | 0 | 0 | no (no) | no: needs a file name and an undocumented k point |
| NPB MG 2.4.1 | 15 (30) | 15 | 0 | 0 | 0 | 0 | no (no) | no: needs 16 or more processes |
| HYPRE 2.10.1 ParaSails | 40 (40) | 3 | 0 | 89 (2) | 8 (0) | 89 | yes (no) | no: needs the undocumented `ij -pout 0` |
| Cabana (PR 835) | 40 (40) | 3 of 37 analysed | 0 | 42 (0) | 0 | 0 (42 sites without a pin) | no (no) | yes: the registered 4-process test runs the bug's test case |

*Reached*: configurations whose trace has a call at the bug's site. *Bug's alternative predicted*:
configurations whose report has an alternative the campaign's classifier names (`named`). *T*:
reported sites summed over configurations, with one traced run each every site with a predicted
finding.

**Found blind.** By rule 9, two of the six: HYPRE 2.10.1 (o02, `ex5 -solver 8` at 8 processes)
and SuperLU_DIST (o06, `pddrive3d2` on `g20.rua`, 1 x 4 x 2): T reported the bug's site and the
one replay there was judged "changed". Neither holds. In both the replay finished like its
control with a correct result (o02 the same iterations and residual; o06 a relative error of
2.8e-15 against the control's 2.1e-15), and the difference was elsewhere in the printed output:
o02's does not come back in 3 rechecks (and both controls agree); o06's is a timing statistic
SuperLU_DIST prints (". distribution", -4e24 in one run, 0.03 in the other), and it comes back
between two controls as often as between replay and control (3 of 3 each). Neither trace has
any of the bug's alternatives (`named` 0), and in SuperLU_DIST no shipped matrix can have them.
After the declared recheck, no bug is found blind. In none of the 230 traced runs does the report
contain the bug's alternative.

**False leads.** T reported 315 sites over the 215 configurations (0 to 8 per configuration),
all of them other sites than the bug's except 7 (HYPRE 3.2.0 1, HYPRE 2.10.1 2, SuperLU_DIST 4):
308 false leads. One replay each: 19 were judged
"changed" (HYPRE 3.2.0 3, HYPRE 2.10.1 8, SuperLU_DIST 8), none of which holds: in every recheck
of them a control also differs from a second control (LOBPCG's clock-seeded vectors, the order
of printed lines, SuperLU_DIST's printed statistics), or the difference does not come back.
Cabana's 42 sites are completion orders of `Halo::gather`/`scatter` and test bodies, which have no
pin. So a blind user replaying one alternative per site would have been sent after 19 false
confirmations by the output comparison, and would have dismissed the bug's site each of the 7
times T showed it.

**Where the triggers are, and why the sample missed them** (decided by rules 1-4 after the
freeze; the probes run points of the space chosen with knowledge of the bug):

- *HYPRE 3.2.0.* The campaign's configurations are outside the space: `ex5_levels` is a driver
  written for the hunt (hypre's `ex5` hard-codes one level, `ij` resets `-mxl` to 1 for its
  ParaSails solvers), and PETSc's runs use `-m 48 -n 48`, which the rule leaves at the default.
  The space does contain triggering points: PETSc `ex2` with ParaSails, `nlevels` 2 and `thresh`
  changed (two changes; PETSc ignores `nlevels` without `thresh`, a separate PETSc bug). The
  sampler reaches them with probability 1/3 x 1/5 x 1/3 x 1/10 x 1/2 = 1/900 per option draw
  (1/2 700 at 8 processes, where the probe's replay hangs), about 2% over the 20 draws. The probes: `nlevels` 2 alone, 0 of 3 traces with the bug's
  alternative; with `thresh` 0.01, 3 of 3 at 4 processes (2 alternatives each) and 3 of 3 at 8
  (22 each). T reports `ReceiveRequest` in all three configurations; the one replay there finishes
  like its control at 4 processes and hangs at 8 (and again in 3 of 3 rechecks, no control
  hangs). Given the right two options at 8 processes, T finds it.
- *HYPRE 2.10.1.* The campaign runs `ij -solver 8 -pout 0`. `-pout` is not in `ij -help`, and
  without it ParaSails logs, and the logging's `Allreduce` between the two exchanges closes the
  window (experiments/hypre/run.sh); `ex5` sets the logging itself. Probe: `ij -solver 8` at 4
  and 8 processes, 0 of 6 traces with the bug's alternative; T reports `ReceiveRequest` and its
  replays finish like the control.
- *SuperLU_DIST.* The bug needs a reducible matrix; the README's matrices (and `g4.rua`) are
  irreducible ([components.py](components.py)), and the campaign's matrices (NIST's NOS2 and
  mhd3200b, generated block-diagonal ones) are not shipped. 5 configurations reach the 3D L-solve
  (`pddrive3d2`, `pddrive3d3`, `pzdrive3d`, `pzdrive3d3`); T reports its receive in 4, with
  `1f`/`1b` alternatives inside one solve's own tags.
- *QE.* `electron_phonon='prt'` is in the space, but ph.x refuses it without `fildvscf` ("El-ph
  needs a DeltaVscf file", 6 of 6 probe runs), a file name the rule does not sweep; with it added
  (outside the space), ph.x stops at the default k point ("kpoint not found", 6 of 6): the k point
  (`kx`, `ky`, `kz`) is not documented in INPUT_PH. The campaign also runs 3 processes and 3
  pools. In the sample, 21 of 40 runs stop with an error of ph.x, 17 of them at its input checks
  (each naming the conflicting variables); no run calls `elph_prt`.
- *NPB MG 2.4.1.* The documented space (classes S to C, 2, 4 and 8 processes) runs in full,
  twice: 30 traces, not one predicted finding. The campaign's configurations use 16 and 32
  processes, which the documentation allows (any power of two) but the rule does not draw.
- *Cabana.* The sample drew the binary that holds the bug's test case at both its registered
  counts. At 2 processes the plan's `createWithoutTopology` runs and nothing is predicted (the
  campaign's 3 and 4); at 4 processes the analysis with the campaign's single-path explorer ran to
  the 1 800 s limit (as in 2 other of the 40 runs). Probes on that test: at L1 alone the analysis
  takes 0.3 s and T reports two sites in `createWithoutTopology`; their replays finish (the
  `1f` alternatives do not reach the deadlock), judged "changed" only by GoogleTest's printed
  milliseconds and the order of the ranks' lines, which differ between two controls as
  often (both hold in 0 rechecks). The declared 4-hour L1+SP probe was stopped after about ten
  minutes of analysis, unfinished, to end the track: whether the explorer finds the deadlock in
  the whole binary's trace was not measured.

**What the misses have in common.** The analysis was not the limit wherever the configuration
was right: in every probe trace of a triggering configuration the report has the bug's
alternative, and at the right process count T's single replay confirms it. The misses are in the
configuration: options a public description does not offer (`-pout`, `kx`), inputs a user must
bring (a reducible matrix, a DeltaVscf file), process counts beyond the small ones (NPB MG), and
interactions of two options in a sampled space of 10^3 to 3 x 10^5 points (HYPRE 3.2.0, behind a
PETSc option bug). The two "found" verdicts of rule 9, and all 19 false confirmations, come from
judging a replay by its printed output against one control, which run-to-run variation defeats;
a replay oracle has to be a second control or the program's own check.

## Reproduce

```bash
# a-p13, a copy of the repository whose third_party/apps holds the campaign's builds (repo43)
experiments/blind/build.sh                                   # in stretto-exp:24.04, JOBS=16
python3 experiments/blind/space.py plan && python3 experiments/blind/space.py probes
for s in hypre3 hypre superlu3d qeelph npbmg cabana; do      # each in a container on our CPUs
  python3 experiments/blind/blind.py run --plan experiments/blind/plans/plan-$s.csv --out OUT/$s
  python3 experiments/blind/blind.py replay --plan experiments/blind/plans/plan-$s.csv --out OUT/$s
  python3 experiments/blind/blind.py recheck --plan experiments/blind/plans/plan-$s.csv --out OUT/$s
done                                                         # likewise probe-<subject>.csv
python3 experiments/blind/blind.py tables --dirs OUT/* --outdir experiments/blind/results --commit C
```

The rows were produced by the harness of 6c5e5d0 to 77b4e58 (later commits add the rechecks, the
record of differing lines and the corrected SuperLU_DIST matching; the analysis is the same), and
the tables' `commit` column names 77b4e58. The run directories and traces were deleted after
analysis; the raw `runs.jsonl`, `replays.jsonl`, `rechecks.jsonl` and `superseded.jsonl` (with
output tails, 120 kB compressed) are kept on a-p13 in `~/blind/blind-out-jsonl.tar.xz`, not
committed.

## Files

- [space.py](space.py): the spaces, the seeded sample and the probes; [plans/](plans/): what they
  drew, with [plans/space.csv](plans/space.csv) the spaces' sizes.
- [blind.py](blind.py): traced runs, analysis, T, replays, rechecks, tables.
- [build.sh](build.sh): the builds; [components.py](components.py): the matrices' components.
- [inputs/](inputs/): the drivers' `-help`/`-h` output and the CTest lists of SuperLU_DIST and
  Cabana, captured on 3 Dec before the traced runs (reading public material).
- [results/](results/): `runs.csv`, `sites.csv`, `summary.csv`; [results/probes/](results/probes/).
