# The uniform campaign: harness

[RULE.md](RULE.md) fixes the protocol, with its amendments of 24 and 25 Nov 2026 (Sections 10 to
14, amendments 14 to 42); this directory is the harness that runs it. Nothing here is a result
yet: `results/` is written by the campaign itself.

Frozen commit: b4946e30c054 (the merge of the disk guard and the driver into main, 25 Nov 2026; it replaces 6185733e1da1, frozen earlier the same day, from which nothing ran). Every row's `commit` is this hash, except these: amendment 38's blocks (185be4d57f97), the replays run after amendment 40 (4eda63f1b18a), and `npbmg/replay` (amendment 41) and amendment 36's blocks (ea6e64a2ef40).

Declared deviations (RULE.md, Section 14, 25 to 29 Nov 2026, during the counted phase):

- Amendment 35. On NPB MG at 32 ranks under MPICH, Open MPI's launcher sometimes aborts in
  glibc's heap check after the program has ended normally. Those rows are reclassified by
  `tables.py` from their kept outputs. The raw rows are unchanged. The kept outputs it reads are
  `results/outputs-35/`: the 63 outputs of the campaign in which glibc reported an unaligned
  tcache chunk. 61 carry the signature after the program's normal end and qualify; 2 runs of NPB
  MG at 32 ranks (a plain run and a NINJA run of the bug) report `malloc(): unaligned tcache chunk
  detected` instead, and stay tool failures (`experiments/campaign.py`).
- Amendment 36. The `mustvc/calibrate-uintah` and `mustvc/uintah` blocks ran without `/src`
  mounted, so Uintah stopped at parsing its input. Both are superseded and run again after the
  campaign. MUST-vc on DLA-Future in the Open MPI image is added and runs at the same time.
- Amendment 37 (26 Nov 2026). MUST's passes over MPI-CorrBench move to two more machines:
  `corrbench/{mpich,openmpi}-must-1.11.2` to apollo, and the three `corrbench-openmp` MUST blocks
  other than `openmpi-must-1.11.2-tsan` to focs. They run from the frozen tree and images, at
  the same T. `quiet.sh` keeps them off a machine while another project times a benchmark there.
  The experiment machine's scheduler was restarted without them (`--blocks '^(?!MOVED)'`).
- Amendment 38 (26 Nov 2026). The four random-delay blocks on MPI-CorrBench stopped at their
  first pass on a harness error. A program that fails before `MPI_Init` never shows the replay
  library's announcement. They run in full at the fix's commit, on the experiment machine's
  hardware threads 18-19 and 58-59 beside the campaign.
- Amendment 39 (27 Nov 2026). On focs, ThreadSanitizer's runtime rejects the host kernel's
  memory layout in most runs ("unexpected memory mapping"), so
  `corrbench-openmp/mpich-must-1.11.2-tsan` runs in full on the experiment machine. Its focs rows
  are kept apart and not counted.
- Amendment 40 (28 Nov 2026). `rows.py` raises the csv module's field limit of 128 KiB, which
  the pins of NPB MG's alternatives at 32 ranks exceed; the replays run at a commit with it.
- Amendment 41 (29 Nov 2026). A forced run's output is read with undecodable bytes replaced, as
  a plain run's is; NPB MG's first replay at 32 ranks wrote such bytes and stopped its block.
  `npbmg/replay` runs in full at the fix's commit.
- Amendment 42 (29 Nov 2026). A MUST-vc run whose program died while MUST's wrapper still said
  `FINISHED` (the driver's verdict `crash`) was counted as `missed`. Under the adapter's own rule it is
  a tool failure. `tables.py` reclassifies those rows from `script_outcome`: all 160 MUST-vc rows of
  `mustvc/dlaf-openmpi`, 3 of `mustvc/dlaf` and 37 of `mustvc/parsec`.

- Amendment 43 (30 Nov 2026). The re-execution shim (`make -C rerun`) was never built, so MBI's
  L2 block decided nothing (`l2` empty in every row). Its rows are superseded, and it runs again
  at the fix's commit with the shim built (below, "After the campaign: amendment 43").

- Amendment 44 (30 Nov 2026). MBI's traced and L2 blocks ran pass for pass at the same time in
  one work directory of the repository, `experiments/results/mbi`. Both are superseded and run
  again with a work directory per job (below, "After the campaign: amendment 44").

- Amendment 45 (30 Nov 2026). Not a change to the campaign on a-p13: the cluster's replication
  builds NINJA and MUST natively and places MUST's tool processes beside the ranks across nodes.

A change to a tool during the campaign is listed here with its
date and reason, and every block it can affect is run again (RULE.md, Section 1.7). A block
replaced for a harness failure is named here, and its rows stay in its table with `superseded`
set (Section 1.8; `rows.py supersede`).

## What is built

| what | how | where |
|---|---|---|
| experiment image | `experiments/container/Dockerfile` | `stretto-exp:24.04` (Open MPI 4.1.6, MPICH 4.2.0, gcc 13) |
| MUST 1.11.2 against both MPI libraries, Fortran on | [must/build.sh](must/build.sh) (`FROM stretto-exp:24.04`, clang 18 of the same archive snapshot) | `stretto-must-u:24.04`, `/opt/must/mpich`, `/opt/must/openmpi` |
| NINJA with every repair of the earlier campaigns | `experiments/ninja/build.sh build` | `third_party/ninja/<mpi>/libninja-fixed-all.so` |
| the tracer, its stub runtime and the replay library | `make -C tracer`, `make -C replay` (both MPIs) | `tracer/bin/`, `replay/bin/<mpi>/` |
| the re-execution shim of L2 (amendment 43) | `make -C rerun` (both MPIs) | `rerun/bin/<mpi>/libstretto-rerun.so` |
| every application subject, bug and fix | [build_subjects.sh](build_subjects.sh), each subject's own `fetch` and `build` steps | `third_party/apps/<subject>/` |
| the suites' programs | `build_subjects.sh suites`: `third_party/fetch.sh corpora`, MPI-CorrBench at a05644b | `study/apps/MBI`, `third_party/mpi-bugbench`, `third_party/corrbench` |
| SLATE (both MPIs), Uintah for Open MPI | [build_threads.sh](build_threads.sh) `slate`, `uintah openmpi` | the machine's `SLATE_HOME`, `UINTAH_MOUNTS` |
| Uintah's image | `docker build -t stretto-uintah:24.04 experiments/uintah` | |

The other builds of the thread campaigns, MUST-vc's and the L1+L replays' are the committed
campaigns' own, where [machine-a-p13.env](machine-a-p13.env) says they are (DLA-Future and
PaRSEC: experiments/atomics' builds; Uintah for MPICH: experiments/uintah's; MUST-vc's work
directory). A block whose build is not there logs `missing-build` and runs nothing.

On the SoC cluster, which has no container runtime, the cluster's replication of the protocol
(docs/cluster.md, "The protocol across nodes") builds NINJA and MUST natively with the same
scripts and configuration: `experiments/ninja/build.sh` against the system's Open MPI and
`experiments/cluster/mpich.sh`'s MPICH, and `experiments/cluster/must.sh`, which runs
[must/configure-must.sh](must/configure-must.sh) into a prefix of its own, with elfutils' headers
unpacked from the image's snapshot (amendment 45; docs/cluster.md, "NINJA and MUST without the
image").

**The surviving builds, checked against their campaigns (amendment 18; a-p13, 24 Nov 2026, inside
a container with the work directories mounted read-only).** Each build's log names the sources it
was built from, and its patched trees were compared with the repository's patches:

| build (a-p13) | campaign and what it records | found | check |
|---|---|---|---|
| DLA-Future, `DLAF_BUILD` | experiments/dlaf, "with pika's atomics recorded" (1 Nov): DLA-Future 09fe442, pika 947cf61, `copy-tags.patch` | `build-tsan.log`: DLA-Future 09fe442, pika 947cf61; `bin/copy_check{,_fixed}` of 1 Nov; `bin/dlaf-fixed-include` is the headers with `copy-tags.patch` applied (it reverses cleanly) | matches |
| PaRSEC, `PARSEC_BUILD` | experiments/parsec, the same section and the replays of 2 Nov (commit column c466813): PaRSEC 6c49997, `self-tags.patch` | `build-tsan.log`: PaRSEC 6c49997, clang 18; `reshape_check` of 1 Nov; the fixed tree has `self-tags.patch` applied (reverses cleanly), the plain tree has not (applies cleanly) | matches |
| Uintah for MPICH, `UINTAH_MPICH_MOUNTS` | experiments/uintah, the series of 30 Oct (no commit column): Uintah 493d2b5, hypre 2.33.0, MPICH 4.2.0, `hypre-comm.patch` | the clone at 493d2b5; `mpich/{plain,fix}/StandAlone/sus` of 29 Oct; the work directory's `uintah-hypre-comm.patch` and `hypre-comm.patch` are the repository's byte for byte; its `build.sh` is an earlier version of experiments/uintah/build.sh (before the ThreadSanitizer, component and symbolic-link options, which these Examples builds do not use); the patched source tree it built from (`src-fix`, a link to another checkout) is gone | matches, the patched tree not rechecked |
| MUST-vc, `MUSTVC_WORK`, image `mustvc:1.9-omp` | experiments/mustvc (commit column 549036d): the artifact at e1b187e, its tarball's sha256 in `build.sh`, image sha256:1059f9395c0c; the applications at PaRSEC 6c49997, DLA-Future 09fe442, pika 947cf61, SLATE 878439b, Uintah 493d2b5 | the artifact clone at e1b187e; the tarball's sha256 is build.sh's; the image is sha256:1059f9395c0c (`image-id.txt` holds an earlier build of the same morning, superseded by `build-image2.log`'s); the repository copy's `COMMIT` is 549036d; the build logs name the same five source commits | matches |

DLA-Future's and PaRSEC's builds link the tracer's stub runtime (`libstretto-tsan.so`) from the
path they were built in, which is gone; the campaign gives them the frozen commit's
(`*_LD_LIBRARY_PATH=/w/tracer/bin`).

`libninja-fixed-all.so` is `libninja-fixed-some-testall.so` (random noise, Fortran,
Testsome/Waitsome, Testall/Waitall) with the Waitany repair of `libninja-fixed-any.so`; the build
checks that it differs from NINJA as shipped in exactly the lines of the five repairs. One build
of each application serves every tool: MUST runs in `stretto-must-u:24.04`, the experiment image
with MUST added. PETSc's `ex2` gets a fixed version (`VARIANT=fix experiments/petsc/run.sh build`,
HYPRE 3.2.0 under `experiments/hypre3/`'s fix).

```bash
# on the experiment machine, in a copy of the repository (experiments/RUNBOOK.md, "Where experiments run")
CPUS=0-17,40-57 MEMORY=40g JOBS=16 experiments/protocol/must/build.sh
docker run --rm --ulimit core=0 --cpuset-cpus 0-17,40-57 --memory 48g --user $(id -u):$(id -g) -e HOME=/tmp \
  -v $PWD:/w -w /w stretto-exp:24.04 bash -c "MAKE_JOBS=16 experiments/protocol/build_subjects.sh"
docker build -t stretto-uintah:24.04 experiments/uintah
docker run --rm --ulimit core=0 --cpuset-cpus 0-17,40-57 --user $(id -u):$(id -g) -e HOME=/tmp -e JOBS=16 \
  -v $PWD:/w -v $HOME/protocol/threads/slate:/h -w /w hunt-slate:24.04 experiments/protocol/build_threads.sh slate
docker run --rm --ulimit core=0 --cpuset-cpus 0-17,40-57 --user $(id -u):$(id -g) -e HOME=/tmp -e JOBS=16 \
  -v $PWD:/w -v $HOME/protocol/threads/uintah-openmpi:/h -v <Uintah 493d2b5>:/usrc:ro -w /w stretto-uintah:24.04 \
  experiments/protocol/build_threads.sh uintah openmpi
```

## The parts

| file | what it does |
|---|---|
| [plan.py](plan.py) -> [plan.csv](plan.csv) | every subject x configuration x version x tool x setting with its N, from RULE.md Sections 1.9, 2, 4-6 and 10 (`plan.py --check`) |
| [subjects.py](subjects.py) | the application subjects of Section 4: programs, arguments, MPI, judges, the bug's symptom, Stretto's classifier, MUST's racing call and site |
| [run.py](run.py) | one run of one tool on one application configuration, inside its container; writes the row |
| [replays.py](replays.py) | Section 6 for the applications: the distinct alternatives of a configuration's kept traces (a seeded sample of 40 if more), each with its control |
| [calibrate.py](calibrate.py) | Section 2.1 and amendment 5: `derive` turns the calibration runs into `results/<subject>/timeouts.csv`; `derive-suites` the suites' into `results/<suite>/suite-timeouts.csv` (amendment 15); `derive-threads` the thread campaigns' into `results/thread-timeouts.csv`, one T per block and cell (amendment 20; `--blocks`: only those blocks' rows, amendment 36) |
| [../thread_timeouts.sh](../thread_timeouts.sh) | what the thread campaigns' scripts take from the harness: a T per cell (`TIMEOUTS`, a calibration's `CAP`), the cells and variants to run (`ONLY`, `VARIANTS`), each run's seconds (`SECONDS_OUT`), `ANALYSE=0`; without them a script runs as committed |
| [suites.py](suites.py) | Section 5: a suite's build for the tools that run its binaries, MUST 1.11.2 over a build (`--tsan`: with ThreadSanitizer, amendment 16), the selection of a suite's programs (`--correct`: those labelled correct) |
| [threadreplays.py](threadreplays.py) | Section 6 for SLATE, PaRSEC and DLA-Future (amendment 17): traced runs of the replay cell, the distinct alternatives over their traces (a seeded sample of 40), each replayed twice with its control per gate mode |
| [external.py](external.py) | the jobs of the committed scripts: suites, thread campaigns, MUST-vc, the L1+L lock replays, the MPI-PRV attempts |
| [machine-a-p13.env](machine-a-p13.env) | where those scripts' builds are on a-p13 |
| [schedule.py](schedule.py) | places every job of plan.csv on disjoint hardware threads of 0-17,40-57, resumable; writes `results/<block>.csv` and `results/journal.log` |
| [rows.py](rows.py) | the common columns, the outcome of Section 3, Wilson intervals, superseding |
| [adapters.py](adapters.py) | the common columns and the outcome for the committed scripts' tables |
| [summary.py](summary.py) | per block of run.py: N, outcomes, revealed per run with its interval, symptom rate, failures, seconds; `--estimate` |
| [smoke.sh](smoke.sh), [build_subjects.sh](build_subjects.sh), [build_threads.sh](build_threads.sh) | the smoke test of the applications; the builds |

Every row of `results/` has, besides its own columns, `host, cpus, jobs, timeout, seed, commit,
superseded, outcome`. `outcome` is one of `predicted`, `observed-reported`,
`observed-not-reported`, `missed`, `tool-failure`; on a fixed version or a correct program the
same categories are written, and there F is a false alarm. A replay row's outcome is its verdict
(`confirmed`, `not-confirmed`, `inconclusive`; the thread replays also `realised`, by
`experiments/replay_verdicts.py`). A committed script's own `outcome` column stays as
`script_outcome`; its rows carry the job's key in `protocol_job`.

## How a run is judged

- S, the bug's own symptom, from how the run ended and the subject's committed judge
  (subjects.py): a timeout is the symptom only of the hang bugs (HYPRE 2.10.1, HYPRE 3.2.0,
  PETSc, Cabana, LAMMPS, SuperLU_DIST), a tool failure on the others (Section 2.1); a finished
  run with a wrong output is the symptom of the wrong-result bugs; an abort is the symptom only
  when it carries the bug's own message (stempy's cereal exception; MFEM's "integer set not
  found" and MPI_ERR_TRUNCATE, amendment 12); every other end is a tool failure. Open MPI aborts
  with the error's class as the exit status and can lose the message when mpirun takes the other
  ranks down first: an exit status of 15 with no output is MPI_ERR_TRUNCATE (run.py
  `abort_class`; MFEM under NINJA and in replay controls).
- F for Stretto: the traced run's trace (kept, `KEEP_TRACES`) is analysed, struck runs included,
  for at most 3 600 s, on the job's own threads (amendment 9); the subject's committed classifier
  counts the alternatives of the bug's kind, whose pins run.py keeps for the replays (a sidecar
  for every analysis, empty when it found none; the replays take only these, amendment 26).
- Runs that end early or leave nothing are rows with outcome tool failure, never rerun
  (amendments 25 and 33): a run killed before T when its own container hit its memory limit
  (run.py's `KILLED` when the `oom` counter of the container's `memory.events` rose during the
  run; a delays run's row keeps its seed, a calibration run's its seconds, left out of T as a
  capped run; a replay or control so killed makes its replay inconclusive), a traced run whose
  trace is empty or unreadable, an analysis killed before its budget ("analysis killed", not
  "analysis timeout"). Any other kill (`oom_kill` without `oom`, a parent slice's or the host's
  cap, an operator, a stopped daemon; Docker's `OOMKilled` alone says nothing more), and a
  container that goes away without a row, is a harness failure (Section 1.8): the job runs
  again, at most twice in an invocation (then its block stops), every rerun is listed in
  [`results/reruns.tsv`](results/) (time, block, job, reason), and a row it replaces stays in its
  table with `superseded` set. A job that ends with a harness error of its own (run.py's
  HARNESS-ERROR, an exception in the harness or a judge) is not run again: its block stops, the
  journal says why, and the fix is a declared deviation. A deferred analysis gets the memory its
  traced run's job had.
- F for MUST: an error (not a warning, amendment 4) of MUST's report whose call, or one of whose
  referenced calls, is a racing call with a stack at the racing site. A run MUST stops at a
  deadlock shows no symptom: at the racing calls "predicted", elsewhere a tool failure
  (amendment 3). MUST runs with `--must:fanin 4`, and the centralised layout where that needs
  more than the 36 run threads (32 ranks, amendment 1); one uncounted warm-up per configuration
  precedes the calibration (amendment 6). The centralised layout is mustrun's without
  `--must:distributed` (MUST 1.11.2 has no option that names it): run.py records the layout in the
  row and stops with a harness error if mustrun does not say "centralized checks". MUST's layouts
  are cached per MPI library (`STATE/must-cache/<mpi>`, the suites' cache too), and every warm-up,
  the applications' and the suites', takes the cache's lock, so that one layout is built at a time.
  No MUST run of a configuration, calibration included, starts before its warm-up has ended
  (amendment 31), and the warm-up checks that mustrun started one process per thread of the job
  (the levels of `must_temp/src/layout.xml`: 21 at 16 ranks, 33 at 32; a harness error otherwise).
- A cell that cannot run (amendment 34): when the first 3 calibration runs of a cell's fixed or
  control version all reach the 1 800 s cap, the scheduler starts no more of that cell's
  calibration runs (they wait for the first 3, and a thread job runs only its other cells, ONLY
  or CELLS), `derive` and `derive-threads` write the cell with an empty T and the reason in the
  column `cannot_run` (a suite tool whose calibration ended no run alike, `derive-suites`), and
  the scheduler then makes none of its counted runs: each is a row with result CANNOT-RUN,
  outcome `cannot-run`, its reason in `failure`, T 0, in the block's table (a thread job's
  other cells run, and the cell gets its row beside theirs). summary.py counts them as
  "cannot".
- F = S for plain runs, random delays and NINJA.
- The suites: the committed scripts' verdicts, by adapters.py (`stress`, `corpus`, `corrbench`,
  `bench`, `must`): S what the run itself showed, F a report of an error class (Stretto, MUST) or
  S (delays, NINJA). A run of a program labelled erroneous that does not finish within T shows
  the symptom (amendment 28); on a program labelled correct a timeout counts as the committed
  `tab:rq2` scripts count it: a failing run for the delays and NINJA (experiments/tables.py
  `stress`, any `first_failure`), no report for MUST on MBI and MPI-BugBench (experiments/mbi/
  score.py `must_verdict`: TIMEOUT is not ERROR), a run without a verdict, a tool failure, for
  MUST on CorrBench (experiments/corrbench/summary.py), Stretto's report for Stretto. Stretto's F
  on a suite (amendment 32) is an error-class finding that does more than record the run's own
  failure: a run whose error findings are only an observed abort, or only observed ones on a run
  that ended in its own error (an MPI error, a signal, a nonzero exit), is observed-not-reported.
  An observed deadlock of a run that hung counts: it names the blocked calls, as MUST's deadlock
  report does. Against the committed MBI and MPI-BugBench tables (stress.csv, the corpus tables'
  must1112 column) and CorrBench's must.csv the adapters give the committed reveals per tool and
  label (a unit test). For Stretto the unit test pins the counts the rule changes, from the
  committed CSVs: MBI's erroneous programs 62 (score.verdict, as `tab:rq2`) to 61 (the one left
  out, `MessageRace_Recv_Isend_nok`, aborted with signal 6, and its only error finding is that
  abort; its L1 alternative, 1f, is a warning class), its correct ones 0; MPI-BugBench's 216 to
  212 and 4 to 0 (runs that ended in an MPI error whose findings were the observed blocking it
  caused); CorrBench's traced runs under Open MPI 693 (its summary's flagged and "failed run
  only") to 96 on the erroneous runs and 144 to 24 on the correct ones, under MPICH 639 to 96 and
  6 to 3. The correct runs left are, under Open MPI, 21 of seven one-sided programs
  (`correct/rma`: get_struct, mixedsync, racc_local_comp, reqops, rput_local_comp, test3,
  test3_am) that hang under the image's Open MPI 4.1.6 without the tracer too, Stretto's report
  naming the blocked calls (experiments/corrbench/README.md: 47 of the 72 one-sided correct
  programs hang or abort natively there, none under MPICH); and under both MPIs the 3 runs of
  `pt2pt/rqfreeb`, the false alarm that 385f919 fixed, whose rows `stretto-<mpi>-recheck.csv`
  replaces in the committed summary: with those replacements the correct runs left are 21 and 0.
  MUST's report
  counts when it holds an error, a data race alone only on a program labelled a data race
  (amendment 22; must_once.sh says "data race:" when the race is all MUST reported; suites.py
  `labels`). Stretto's suite rows carry `cell` (amendment 23): `stretto` for the traced
  runs, `plain` for corrbench/run.py's native runs and stretto_bench.sh's untraced run 0,
  `stretto-guard` for the buffer guard's runs (appendix). The random delays keep the committed
  per-program seeding, `Random("<seed>:<program>")`, the pass's seed in the rows.
- The thread campaigns: Uintah's plain build has every run that does not pass as its symptom,
  the garbage reduction's abort and its hang alike (amendment 27); a series run of Open MPI that
  exited with status 15 is MPI_ERR_TRUNCATE whose message was lost (SLATE's 1a collision), the
  symptom.

Every rank is bound to its own hardware thread of the job's cpuset (amendment 8; Open MPI's
launcher for both libraries, amendment 2), the suites' programs too, except the OpenMP programs
and the thread campaigns, whose threads stay unbound on the job's threads.

## Blocks

A block is one table, `results/<subject>/<block>.csv`. A job is one container on its own threads.

Per application subject (run.py, replays.py):

| block | jobs | table |
|---|---|---|
| `ninja-learn` | NINJA's system-centric learning run per configuration and version (run 0, up to 3 tries, at the 1 800 s cap) | prerequisite |
| `must-warmup` | one uncounted MUST run of the fix per configuration | prerequisite |
| `calibrate` | 10 runs of the fix per configuration and tool setting, at most 1 800 s each; then `calibrate.py derive` | prerequisite |
| `plain` | 40 untraced runs, nothing loaded | main |
| `plain-serial` | 40 plain runs of the first configuration's bug alone on the machine (Section 1.9) | check |
| `delays-D50` | 40 runs with the replay library's D50 delays, seed Random(i*100+np) | main |
| `ninja-random` | 40 runs, 10% of the sends by 50 ms | main |
| `ninja-system`, `ninja-app` | 40 runs each | appendix |
| `ninja-random-1.2s` | HYPRE 2.10.1 only, 40 runs | appendix |
| `ninja-nonoise` | 10 runs, the library loaded and no send delayed | check |
| `must-1.11.2` | 40 runs under mustrun | main |
| `stretto-traced` | 40 traced runs, each analysed, its trace kept; NPB MG at 32 ranks: the run alone, its analysis a job of its own on one thread (`traced-analysis`, amendment 14) | main |
| `replay` | the enumeration (run 0) and up to 40 distinct alternatives, each with its control | main |
| `mpiprv` | one attempt, experiments/mpiprv/stretto_apps.sh in MPI-PRV's image | main |

Configurations marked supplementary in Section 4 (Cabana `-repeat2`, LAMMPS eager limit 0,
SuperLU_DIST g20) are rows of the same blocks with `table` = supplementary.

Per suite and MPI library (`<suite>/<mpi>-<tool>-<setting>`; MBI, MPI-BugBench under Open MPI,
CorrBench and its OpenMP programs under both):

| block | jobs |
|---|---|
| `build` | the suite compiled for the MPI library (suites.py build), for the tools that run its binaries |
| `calibrate` | per tool setting, every program the suite labels correct once, at most 300 s each; then `calibrate.py derive-suites`: one T per suite and tool, max(30 s, 10 x the slowest run of any of the tool's settings under either MPI), a run past the cap a tool failure left out (amendments 5 and 15) |
| `stretto-traced` | 10 passes: run_mbi.py (MBI, MPI-BugBench), corrbench/run.py, mustvc/stretto_bench.sh (OpenMP, Open MPI only) |
| `stretto-L2` | MBI only, 10 passes of run_mbi.py `--rerun` (L2 by re-execution, a row of its own) |
| `delays-D50` | 10 passes of stress_baseline.py, one run per program, seed 20261124 + pass |
| `ninja-random`, `-system`, `-app` | 10 passes of ninja/run.py corpus each |
| `must-1.11.2` | 10 passes of suites.py must |
| `must-1.11.2-tsan` | MBI and CorrBench's OpenMP programs: 10 passes of suites.py must `--tsan`, the column `must1112tsan` (amendment 16) |
| `<tool>-budget` | the budget view: one job, up to 30 runs per program, stopping at the first failure (delays and each NINJA mode) |

Per thread campaign (external.py; one job is one run of every cell of the block, the committed
script with `RUNS=1` and the job's number as the run, each cell at its own T, amendment 20):
`<subject>/calibrate-<block>` (and `mustvc/calibrate-<app>`) first, 10 jobs of one run of each
cell's fixed variant (a control cell's plain one; MUST-vc's with and without MUST) at the 1 800 s
cap, then `calibrate.py derive-threads`; `<subject>/plain-serial`, 40 plain runs of the first cell
(SLATE wide-2x2, DLA-Future 2x1-offset, PaRSEC vp2-mt, Uintah 4 ranks with 2 threads) alone on
the machine, the concurrency check of Section 1.9; `slate/series-openmpi`, `series-mpich`,
`traced-openmpi`; `dlaf/series-openmpi`, `traced-openmpi`; `parsec/series-openmpi`,
`traced-openmpi`; `uintah/series-openmpi`, `series-mpich` (every committed cell, amendment 30:
4 ranks with 2 and with 4 threads, 2 ranks with 2, and the MPI scheduler's control at 4 ranks),
40 jobs each; the replays of
threadreplays.py (amendment 17): `<subject>/replay-traces` (the replay cell traced with its lock
order: SLATE 16 runs, of which those with a right factor are kept, as the committed campaign of
2 Nov; PaRSEC and DLA-Future 5), `<subject>/replay-alternatives` (the distinct alternatives over
those traces, a sample of 40 drawn with `random.Random("20261124:<subject>")` if there are more),
then `slate/replay-<mode>` and `parsec/replay-<mode>` for the gate modes after (main), before,
yield and both (appendix), one job per alternative, each replayed twice with its control; and
`dlaf/replay-after`, DLA-Future in its one mode (its replay.sh has no gate modes; its table says
so in the notes); `mustvc/<app>` for the four bugs, 40 jobs, each cell once without MUST-vc and
once with, in the artifact's MPICH image, and `mustvc/dlaf-openmpi`, DLA-Future's cells in
`mustvc:1.9-omp-openmpi` (amendment 36); `locks/replay`, one job, every L1+L finding replayed twice at CorrBench OpenMP's
Stretto T. The replays' traced runs and replays take the replay cell's T (SLATE wide-4x1, PaRSEC
vp2-mt, DLA-Future 2x1-offset-jitter of the traced block). The enumeration waits for every
counted traced run in its table (whatever its outcome) and takes the alternatives of their
analyses only, made in the traced-run job within the 3 600 s budget; an enumeration whose set of
traced runs changed later is superseded with its replays and runs again (amendment 26; the same
for the applications' `replay`). SLATE's replays start from the traces whose factor came out
right only, since a wrong-factor trace's control cannot come out right: a restriction of the
replays, not of the counted traced runs (amendment 24). Each replay row has its verdict
(replay_verdicts.py) and the alternative's in its mode: confirmed if one of its two replays is,
else realised if one is, else inconclusive, beside the share of confirmed replays
(`alternative_verdict`, `confirmed_share`). No row carries a timeout that is not a number: a
thread row's is its cell's T, a build's and an enumeration's 0 (they run nothing).

## Running, resuming

```bash
export MACHINE=a-p13 STRETTO_COMMIT=<frozen commit>
nohup experiments/protocol/campaign.sh ~/protocol/campaign/state ~/protocol/campaign/results \
  > ~/protocol/campaign/campaign.out 2>&1 < /dev/null &                 # the whole campaign, detached
tail ~/protocol/campaign/results/campaign.log ~/protocol/campaign/results/journal.log    # status
python3 experiments/protocol/summary.py --results ~/protocol/campaign/results --blocks '^hypre/'
```

campaign.sh runs the phases one after the other, each only if the one before it exited 0:

```bash
python3 experiments/protocol/schedule.py --blocks '/(ninja-learn|must-warmup|calibrate|[a-z]+-build|[a-z]+-calibrate|calibrate-.*)$'
python3 experiments/protocol/calibrate.py derive
python3 experiments/protocol/calibrate.py derive-suites
python3 experiments/protocol/calibrate.py derive-threads
python3 experiments/protocol/schedule.py            # every other block of plan.csv, replays included
```

and stops with the status of the step that failed; running it again (the same command) resumes.
It runs on the host, where schedule.py only starts the containers. Before every job starts the
scheduler reads the free space of the state and results directories: below 12 GB
(`--min-free-gb`) nothing more starts, the running jobs finish, the journal says why, and it exits
with status 75, a resumable stop, which halts campaign.sh too; after space is freed the same
command resumes. `DRY_RUN=1 campaign.sh ...` lists the jobs of both scheduler phases and runs
no derive.

`--blocks`, `--configs` and `--tools` (tool:setting) are regular expressions that select jobs;
`--dry-run` lists what would start; `--suite-select` and `--suite-limit` narrow the suites'
programs (the smoke test). The scheduler's state (row files, NINJA's learned files, MUST's layout
cache, kept traces, the alternatives' pins, the suites' builds and passes, the output of every
run that did not end correctly) is under `--state` (default `~/protocol/state`, `/state` in each
container); the tables and the journal under `--results`.

A committed script's table becomes rows only when the script ended with status 0, and a suite
pass's script then checks that its table has every program the pass selected (suites.py check; a
shortfall is a harness error); a rerun starts from no table. To resume after an interruption,
run the same command again. A job whose row is in its table is done; a row file not yet in its
table is appended first; containers of an earlier invocation keep their threads until they end
and are collected then; every other job runs, and the journal says which runs were started
before and had no row; they run again, listed in `results/reruns.tsv`. SIGINT or SIGTERM stops
starting jobs and lets the running ones finish; a second signal kills them (their runs have no
row and run again). A job that ends without a row because it was killed by anything but its own
container's memory limit, or went away, runs again, twice at most, each rerun in
`results/reruns.tsv`, then stops its block for that invocation; a missing build stops it at
once. A run killed by the job's own memory limit is a tool-failure row instead, never rerun
(amendments 25 and 33); a job's own harness error stops its block without a rerun. Containers
are kept until the scheduler has read how they ended (for a rerun's reason) and then removed;
they carry their job and whether it runs alone as labels, so that containers adopted from an
earlier invocation count in the jobs column and an adopted job that runs alone, selected or not,
keeps every other job from starting until it ends. schedule.py refuses to start without
`MACHINE`. summary.py shows a suite block per cell and label (`expect`, CorrBench's `label`),
with the share of its reveals that are timeouts (amendment 28), and a thread replay block per
alternative and mode as well as per replay (amendment 24).

### More machines: amendment 37

Each other machine gets the frozen tree (an `rsync` of the experiment machine's copy without
`third_party/apps`, which `git diff --stat <frozen>` shows equal to the commit), the two images
(`docker save`, then `docker load`), the moved suites' builds under `STATE/suites/<suite>-<mpi>/build`
and a copy of `RESULTS/<suite>/`, with this directory's `quiet.sh` beside `schedule.py`. On the
experiment machine the scheduler is killed (its containers keep running) and restarted without
the moved blocks; the new invocation adopts the containers:

```bash
MOVED='^(corrbench/(mpich|openmpi)-must-1\.11\.2|corrbench-openmp/(mpich-must-1\.11\.2|mpich-must-1\.11\.2-tsan|openmpi-must-1\.11\.2))$'
MACHINE=a-p13 python3 experiments/protocol/schedule.py --state $S --results $R --commit $STRETTO_COMMIT --blocks "^(?!$MOVED)"
# apollo, between the markers of the projects timing benchmarks there
MACHINE=apollo experiments/protocol/quiet.sh "$HOME/APOLLO_LEG" $R --state $S --commit $STRETTO_COMMIT \
  --pool 4-15,36-47 --max-jobs 5 --blocks '^corrbench/(mpich|openmpi)-must-1\.11\.2$'
# focs, likewise
MACHINE=focs experiments/protocol/quiet.sh "$LEGS/FOCS_LEG $LEGS/HOST_PAUSE*" $R --state $S --commit $STRETTO_COMMIT \
  --pool 44-55,100-111 --blocks '^corrbench-openmp/(mpich-must-1\.11\.2|mpich-must-1\.11\.2-tsan|openmpi-must-1\.11\.2)$'
```

After the campaign, each moved block's `RESULTS/<block>.csv` from its machine replaces the
experiment machine's, and its journal and `campaign.log` are kept beside it as
`journal.<machine>.log` and `campaign.<machine>.log`.

Amendment 39 brings `corrbench-openmp/mpich-must-1.11.2-tsan` back: the experiment machine's
scheduler is killed again and restarted with that block taken out of `MOVED`. Its table from
focs is not merged. It is kept as `RESULTS/corrbench-openmp/mpich-must-1.11.2-tsan.focs.csv`, beside
the experiment machine's.

```bash
MOVED='^(corrbench/(mpich|openmpi)-must-1\.11\.2|corrbench-openmp/(mpich-must-1\.11\.2|openmpi-must-1\.11\.2)|corrbench/(mpich|openmpi)-delays-D50(-budget)?)$'
```

### Beside the campaign: the random delays of amendment 38

The four blocks run from a second copy of the repository at amendment 38's commit, whose replay
library is the frozen copy's build (`replay/` is unchanged since the frozen commit), under their
own container prefix and on the threads the campaign's pool leaves out. Once the campaign's
scheduler has ended, the same command without `--pool` (the default pool) takes the whole node:
kill the first invocation, whose containers the second adopts.

```bash
cd ~/protocol/repo38 && rsync -a ~/protocol/repo/replay/bin/ replay/bin/
MACHINE=a-p13 STRETTO_COMMIT=<amendment 38's commit> nohup python3 experiments/protocol/schedule.py \
  --state $S --results $R --commit $STRETTO_COMMIT --prefix proto38 --pool 18-19,58-59 \
  --blocks '^corrbench/(mpich|openmpi)-delays-D50(-budget)?$' > ~/protocol/campaign/delays-38.out 2>&1 < /dev/null &
```

### The replays at amendment 40's commit

The counted phase stopped at its first NPB MG replay at 32 ranks, on the field limit that
amendment 40 raises. Its last line in `campaign.log` says `status 0` anyway: the wrapper read `$?`
after `$(date)`. Every replay not yet run runs from a third copy of the repository, at a commit with
amendment 40 (the commit in its rows). The frozen copy's tool builds and its untracked trees go
beside it, so that only the harness's Python is newer: the applications' builds and inputs under
`third_party/apps`, `study/apps` and the rest. A first start without those trees failed 19 replay
jobs on a harness error (the application was missing, so the library never announced itself).
Those jobs wrote no row, and the second start runs them.
`npbmg/replay` stopped again in the second start, on output that is not UTF-8 (amendment 41),
and runs alone afterwards from a copy at the fix's commit, prepared the same way. The enumeration
row at 32 ranks, written before the first stop, keeps the frozen commit. The 80 replays ran on
29 Nov 2026 with no harness error: 58 confirmed, 20 not confirmed, 2 inconclusive.

```bash
cd ~/protocol && git clone repo38 repo40 && git -C repo40 checkout <a commit with amendment 40>
rsync -a --ignore-existing --exclude .git --exclude __pycache__ repo/ repo40/    # builds, applications
rsync -a repo/replay/bin/ repo40/replay/bin/ && rsync -a repo/tracer/bin/ repo40/tracer/bin/
MOVED='^(...amendment 39's MOVED...|mustvc/.*)$'      # MUST-vc's blocks keep their own sequence, below
MACHINE=a-p13 python3 experiments/protocol/schedule.py --state $S --results $R --commit <that commit> --blocks "^(?!$MOVED)"
```

### After the campaign: MUST-vc's blocks of amendment 36

`mustvc/uintah` and its calibration run again, now with `MUSTVC_WORK/src` at `/src` (a sus whose
output says `ERROR caught while parsing UPS file` is a harness error, no row), and
`mustvc/dlaf-openmpi` with its calibration runs for the first time, with `MUSTVC_WORK/dlaf-openmpi`
at `/h`. Both run into the campaign's results and state, once the counted phase has ended (the
last `end counted-39` line of `campaign.log`, amendments 37 to 39), from a copy of the repository
at the commit that adds them, or a later one such as amendment 38's
(experiments/RUNBOOK.md, "Where experiments run"), not from the campaign's copy. Their rows carry
that commit, every other row the frozen one.

```bash
export MACHINE=a-p13 STRETTO_COMMIT=<this commit, 12 hex digits>    # the copy's COMMIT
R=~/protocol/campaign/results S=~/protocol/campaign/state
docker image inspect --format '{{.Id}}' mustvc:1.9-omp-openmpi         # sha256:3aef055d75da...
ls ~/mvc-work/src/uintah/src/StandAlone/inputs/UPS_SPEC/ups_spec.xml ~/mvc-work/dlaf-openmpi/build/copy_check{,_fixed}
# 1. the frozen commit's Uintah rows superseded (every current row: superseded is empty), once;
#    their state aside, since the rerun writes the same directories
why="amendment 36: run without the source tree at /src, sus stopped at parsing its input"
python3 experiments/protocol/rows.py supersede $R/mustvc/calibrate-uintah.csv superseded= "$why"
python3 experiments/protocol/rows.py supersede $R/mustvc/uintah.csv superseded= "$why"
mkdir -p $S/superseded-36/rows && mv $S/mustvc/uintah-* $S/superseded-36/ &&
  mv $S/rows/mustvc_uintah $S/rows/mustvc_calibrate-uintah $S/superseded-36/rows/
# 2. the calibrations; 3. their T only (the other blocks' rows of thread-timeouts.csv are kept);
# 4. the counted jobs
python3 experiments/protocol/schedule.py --state $S --results $R --commit $STRETTO_COMMIT \
  --blocks '^mustvc/calibrate-(uintah|dlaf-openmpi)$'
python3 experiments/protocol/calibrate.py derive-threads --results $R --blocks '^mustvc/(uintah|dlaf-openmpi)$'
python3 experiments/protocol/schedule.py --state $S --results $R --commit $STRETTO_COMMIT \
  --blocks '^mustvc/(uintah|dlaf-openmpi)$'
```

Each schedule.py takes `--dry-run` first. derive-threads keeps the previous file as
`thread-timeouts.csv.previous`. If Uintah's first 3 MUST-vc runs of both cells reach the cap,
amendment 34 makes the block's rows `cannot-run`. Once step 1 is done, campaign.sh is not run
again from the frozen copy: it would run the superseded Uintah jobs again without `/src`. The
commit is then written at the top of this file, beside the frozen one.

Ran on 29 Nov 2026 at ea6e64a2ef40. Under MUST-vc, Uintah hangs in `MPI_Barrier` in
`DataArchiver::initializeOutput`, right after it creates its output directory. All 6 calibration
runs of the two cells reached the 1 800 s cap, while the same runs without MUST end in 0.3 to 10 s.
Both cells are `cannot-run` (amendment 34), and the 40 counted jobs wrote only those rows.
`mustvc/dlaf-openmpi` calibrated to T = 330 s and 234 s (30 s without MUST), and its 40 counted
jobs ran with no harness error.

### After the campaign: amendment 43

`mbi/openmpi-stretto-L2` runs again, with the shim built, from a copy of the repository at the
fix's commit. The other blocks are not touched.

```bash
export MACHINE=a-p13 STRETTO_COMMIT=<the fix's commit, 12 hex digits>    # the copy's COMMIT
R=~/protocol/campaign/results S=~/protocol/campaign/state
# in the copy, inside stretto-exp:24.04 on the campaign's processors: the tracer and the shim
docker run --rm --ulimit core=0 --cpuset-cpus 0-7,40-47 -v "$PWD:/w" -w /w stretto-exp:24.04 \
  bash -c 'make -C tracer MPI=openmpi && make -C rerun MPI=openmpi'
# 1. the block's rows superseded, its state aside
why="amendment 43: the re-execution shim was not built, so L2 decided nothing"
python3 experiments/protocol/rows.py supersede $R/mbi/openmpi-stretto-L2.csv superseded= "$why"
mkdir -p $S/superseded-43/rows $S/superseded-43/suites && mv $S/rows/mbi_openmpi-stretto-L2 $S/superseded-43/rows/ &&
  mv $S/suites/mbi-openmpi/stretto-L2-reexecution-* $S/superseded-43/suites/
# 2. the block (--dry-run first)
python3 experiments/protocol/schedule.py --state $S --results $R --commit $STRETTO_COMMIT \
  --blocks '^mbi/openmpi-stretto-L2$'
```

The rerun of 30 Nov at ceae678ef047 stopped on amendment 44: all 10 passes ran at once in one
work directory, and none wrote a row.

### After the campaign: amendment 44

`mbi/openmpi-stretto-traced` and `mbi/openmpi-stretto-L2` run again from a copy at the fix's
commit, with the shim of amendment 43 built there as above. Each job works in its own directory.

```bash
export MACHINE=a-p13 STRETTO_COMMIT=<the fix's commit, 12 hex digits>    # the copy's COMMIT
R=~/protocol/campaign/results S=~/protocol/campaign/state
why="amendment 44: pass for pass at the same time as the L2 block, in one work directory"
python3 experiments/protocol/rows.py supersede $R/mbi/openmpi-stretto-traced.csv superseded= "$why"
mkdir -p $S/superseded-44/rows $S/superseded-44/suites && mv $S/rows/mbi_openmpi-stretto-traced $S/superseded-44/rows/ &&
  mv $S/suites/mbi-openmpi/stretto-traced-* $S/superseded-44/suites/
# the L2 block's rows are superseded already (amendment 43); the state of its failed rerun goes aside too
mkdir -p $S/superseded-44/rerun-43 && mv $S/rows/mbi_openmpi-stretto-L2 $S/superseded-44/rerun-43/ &&
  mv $S/suites/mbi-openmpi/stretto-L2-reexecution-* $S/superseded-44/rerun-43/
python3 experiments/protocol/schedule.py --state $S --results $R --commit $STRETTO_COMMIT \
  --blocks '^mbi/openmpi-stretto-(traced|L2)$'
```

Ran on 30 Nov 2026 at 8efa7016054c, 04:09 to 05:20 UTC, with the shim built and each job in its own
work directory: all 20 jobs wrote their rows. The traced block finds 61 of the 65 labelled errors
in every pass, as the superseded rows did. L2 by re-execution finds 65 in every pass, with no false
report.

## After the campaign: what a user sees, and a triage rule (declared addition, 3 Dec 2026)

The campaign counts a traced run as revealing its bug when the subject's classifier finds a
finding of the bug's class at the bug's site (Section 3 of RULE.md), which presupposes the bug.
This addition asks what the reports say to someone who does not know it, on the versions with the
bug and with the fix. It is new analysis of data the campaign already had: no rule or committed
cell changes, and the triage rule below is post hoc, written down before its result was computed
but after the data existed.

[`triage.py`](triage.py) analyses every kept trace of the counted Stretto rows again, as run.py
did (each subject's explorer setting and classifier; the code of main at 07216fc, whose analysis
gives the frozen commit's reports), in a process of its own on focs (processors 28-43), and checks
that the findings and the classifier's count equal the row's. For each finding it records the call
site whose outcome the finding changes (the probe, the test, the receive, or the Waitany named
in a completion order) and the site of the send it would take, and names them with addr2line from
the campaign's builds (`experiments/results/triage/site-names.csv`; the objects are those of the
campaign's repository copy, identical across its copies). A Fortran program's sites are inside the
MPI library's binding (NPB MG, QE), so there a site is told apart by its tag. The thread campaigns
kept no traces but kept their reports, which name each finding's site (`triage.py threads`).
[`../evidence.py`](../evidence.py) puts every bug in one table from the committed tables.

```bash
# the kept traces, copied from the campaign's state (traces/protocol/...), and the objects the sites name
python3 experiments/protocol/triage.py run --traces TRACES --out pass.jsonl --jobs 16
python3 experiments/protocol/triage.py symbolize pass.jsonl --map /w=OBJECTS/w --map /lib=OBJECTS/lib --out names.csv
python3 experiments/protocol/triage.py summary pass.jsonl --sites names.csv --outdir experiments/results/triage
python3 experiments/protocol/triage.py threads --reports STATE/threads --outdir experiments/results/triage
python3 experiments/evidence.py                  # experiments/results/evidence/
python3 experiments/tables.py                    # docs/results.md, E12, "What a user sees"
```

**The bug's site.** On the bug's version: a site of a finding the classifier names. On the fix,
another build: the same object and offset (a library both load), or a site that addr2line puts in
a function, by name, holding such a site.

**The triage rule T** (declared 3 Dec 2026 before it was computed). With the n traced runs of one
configuration: keep the predicted findings (every level but "observed"); group them by the site
whose outcome changes, as the report's own one-line-per-site summary does; report a site with a
finding in at least ceil(n/2) traces; inspect the reported sites, most traces first, and confirm
each with one forced replay of one of its alternatives. Cost: the reported sites, so many replays,
at the median replay-plus-control seconds of the configuration's campaign replays. Declared with
it as a sensitivity row, **T-err**: the same rule over the tool's error classes only (those that
make the command line exit with status 1); the warnings 1b, 1f, probe alternatives, flag flips and
completion orders are left out.

**What a user sees** (main configurations, 1 120 traces of each version; every trace's findings and
classifier count equal its row's). The bug's site is among the sites of every bug trace. A trace
has a median of 3 sites with predicted findings on either version (at most 11, deal.II); 920 of
the 1 120 fix traces have findings, and 840 have one in the bug's function. The findings that name
a bug are warnings for nine of the eleven bugs (probe alternatives, flag flips, 1b and 1f); only
Cabana's (1d at L1+SP) is an error class at a predicted level, and LAMMPS's is an observed
`2-buffering`. So the exit status, which only error classes set, is 1 on 528 of the 1 120 bug
traces (Cabana, LAMMPS and SuperLU_DIST in every trace, QE in 23 of 40, MFEM in 25 of 80, mostly
runs where the bug struck) and on 320 fix traces, all of SuperLU_DIST's, whose observed buffering
dependence is in both versions.

**The 680 fix traces with alternatives of the bug's class** (the `CampRawFixClass` of 1 360, six
subjects): all 680 have them in the bug's own function, at the site the bug used, where the fix
changed the tags, the order or the barrier but not the call; 600 also have them at other sites;
deal.II NBX's 80 only in the bug's function. The supplementary g20 contrast of SuperLU_DIST gives
80 of them; on the main configurations they are 600 of 1 120.

**T** reports the bug's site in 28 of the 28 main configurations of the bug's versions, first in
14, with a median of 3 reported sites (at most 11); on the fixes it reports 83 sites over the 28
configurations, a site in the bug's function in 21, and nothing in 5 (QE, NPB MG at 16 and 32 ranks,
stempy at 4 and 8). The number of sites does not tell a bug from its fix: only QE, NPB MG, stempy and
SuperLU_DIST on nos2 report fewer on the fix. One replay per reported site costs 45 minutes over
the 28 bug configurations. One replay per site is not enough, though: at the bug's site the bug's
alternatives are a share of all, from 40 of 19 393 (SuperLU_DIST, mhd3200b) to all (NPB MG,
stempy, QE), and replaying every alternative at the reported sites of one trace takes from a few
seconds (stempy) to days (mhd3200b, 5 393 alternatives a trace) (`triage.csv`:
`alternatives_per_trace`, `replay_s_all`, `bug_share_at_site`). **T-err** reports only Cabana's
bug (2 configurations) and nothing on any fix.

**The confirmation step on false leads** was not run in the campaign, which replays only the
bug's alternatives. Before the campaign the subjects' scripts replayed 7 099 alternatives that are
not the bug, on both versions of HYPRE 2.10.1, HYPRE 3.2.0 (ex5 and PETSc's ex2), deal.II and
SuperLU_DIST with its barrier: 7 094 ran like their control (`../results/evidence/benign-replays.csv`;
the 5 others are deal.II 9.3.0-rc1 runs whose output differs from the control's). No such replays
exist for Cabana's, MFEM's, LAMMPS's or deal.II NBX's fixes.

**Thread bugs.** In the cells where the bug can strike, every report has the receive
alternatives at one or two sites (SLATE `permuteRows`, DLA-Future's copy, PaRSEC's reshape); no
fixed or control cell has a receive finding, so T reports the bug's site in 7 of 7 cells and no
site in the 18 others. DLA-Future's reports also carry completion-order warnings without a site
in every cell, fixed and control ones included (medians of 75 to 1 303 per trace).

**One table of all bugs** (`../results/evidence/evidence.csv`, `evidence.py`): how each was found
(docs/findings.md), the class and level of the finding that names it, the traced runs that reveal
it on the bug and the fix, and the forced replays' verdicts with the reason of each replay that did
not confirm. The new MPI bugs' entries say only "new, Oct 2026"; how they were first seen is not
recorded in the repository.

## Forced replays on the fixes (declared addition, 3 Dec 2026; stated before any replay ran)

The campaign replays only the alternatives its classifiers name on the versions with the bug
(Section 6), so it does not show that a forced replay tells a bug from its fix. This addition
replays the fixed versions' own leads with the campaign's harness. Everything in this paragraph
and in [`fixreplays.py`](fixreplays.py)'s docstring was committed before the first replay.

- **Which alternatives.** For every main configuration of a fixed version (the eleven MPI bugs):
  for each site the triage rule T reports on the fix (`results/triage/sites.csv`), the first
  alternative with pins at that site, in run order and then in the report's order; and up to 10
  distinct alternatives (by their pins) of the bug's class at the bug's function over the
  configuration's 40 fix traces: the findings shuffled by `random.Random("20261203:<subject>:<config>")`,
  their pins computed in that order until 10 distinct sets are found. (Amended the same day before
  any replay: the first version drew from the distinct pin sets of every such finding, and computing
  them did not end in 50 minutes on SuperLU_DIST's mhd3200b, about 88 000 findings.)
  A site with no alternative that has pins is listed as "no pin" and not replayed. QE, NPB MG and
  stempy have no finding on their fixes, so nothing there. The thread bugs' fixed and control cells
  have no receive finding (SLATE, PaRSEC) and only completion orders without a pin (DLA-Future), so
  nothing there either.
- **How.** Each alternative once with its pins and once with its control's, under the tracer, on
  the fixed program, with the configuration's calibrated T, judged by the fixed version's
  committed judge, on a-p13 in `stretto-exp:24.04` with the campaign's subject builds (repo43),
  one job at a time per container, each rank on a hardware thread of its own.
- **Verdict.** *like-control*: every required pin matched, none misapplied, replay and control
  both finished correctly. *changed*: pins matched, the control correct, the replay not (a hang
  past T, an abort, a wrong result): on a fix, a lead that a replay would wrongly confirm.
  *not-realised*: some required pin not matched, none misapplied, the control correct.
  *inconclusive*: a pin misapplied, a run killed, or the control not correct.
- **The versions with the bug** are not replayed again: the campaign's replay rows are their side
  of the comparison (`results/<subject>/replay.csv`), except LAMMPS, whose finding has no pin.

Two changes were made before any replay ran: the sample's pins are computed in the shuffled order
(above), and a completion-order warning gets no pin (660bfdb; `replays.pins_of` would have lent it
the pin of another finding without a receive). One harness failure: the first pass at 3 and 4
ranks (134 alternatives, 3 Dec 04:30 to 04:40 UTC+8, CPUs 18-19,58-59) ran without `MACHINE`, so
its rows' `host` is "unset". It was run again with it, and its rows are kept with `superseded` set
(`results/fixreplays/replays-first.csv`; same verdicts, 133 like-control and 1 not-realised).

```bash
# focs: the alternatives, from the kept traces (as for triage.py)
python3 experiments/protocol/fixreplays.py pick --traces TRACES --out experiments/results/fixreplays/alternatives.csv --jobs 16
# a-p13, in a copy whose third_party/apps is repo43's (hard links) and whose tracer and replay library are built
docker run --rm --log-driver none --hostname a-p13 --ipc host --cpuset-cpus 18-19,58-59 --memory 16g \
  -e MACHINE=a-p13 -e STRETTO_COMMIT=<commit> -v $PWD:/w -w /w stretto-exp:24.04 \
  python3 experiments/protocol/fixreplays.py replay --alts ALTS.csv --out replays-np3-4.csv --max-np 4
# likewise on 0-3,40-43 and 4-7,44-47 with --min-np 5 and a split of the subjects (replays-np5-8-{a,b}.csv)
python3 experiments/protocol/fixreplays.py summary experiments/results/fixreplays/replays-*.csv \
  --alts experiments/results/fixreplays/alternatives.csv --out experiments/results/fixreplays/summary.csv
```

**Result** (3 Dec, a-p13, `results/fixreplays/summary.csv`). Eight of the eleven bugs' fixes have
leads: 231 alternatives, 225 with pins (6 without: completion orders of deal.II and MFEM). All 225
were replayed, each with its control. 224 ran like their control: every pin matched, and replay
and control finished correctly. One was not realised: a SuperLU_DIST nos2 test flip under MPICH
whose pins did not all match. None changed the outcome, and none was inconclusive. That covers
the alternatives of the bug's class at the bug's own call on the fixes too: HYPRE 2.10.1's and
3.2.0's ReceiveRequest probes, deal.II's RemotePointEvaluation probes and NBX flips, and
SuperLU_DIST's forward-solve receives. On the versions with the bug the campaign confirmed 649 of
732 replayed alternatives (`results/<subject>/replay.csv`, main configurations). The fixes of QE,
NPB MG and stempy have no finding to replay, and neither do the thread bugs' fixed cells (no
receive finding in SLATE's or PaRSEC's; DLA-Future's completion orders have no pin).

## Ablations on the kept traces (declared addition, 5 Dec 2026)

Which part of the analysis each bug's naming finding needs, from the campaign's kept traces alone
(no program runs again): [`ablations.py`](ablations.py), every kept trace of a main configuration,
both versions, analysed again as run.py did (`campaign`, checked against its row), and then with
level L1 only (`l1`), without the single-path explorer (`nosp`; only Cabana's setting has it),
with the eager threshold fixed at 0 or at infinity (`b0`, `binf`: the findings whose stated range
of thresholds holds that B), without read bounds (`noreads`: the campaign's analysis takes none,
so this is its report), and with the generic check instead of the indexed one (`generic`, a
sample of 10 traces per configuration and version drawn with `random.Random("20261205:...")`,
1 800 s each). The subject's classifier counts the findings that name the bug in each report.

```bash
# apollo, in stretto-exp:24.04, the traces copied from the archive (traces/protocol/...)
python3 experiments/protocol/ablations.py run --traces TRACES --out ablations.jsonl --jobs 8 --generic-sample 10
python3 experiments/protocol/ablations.py summary ablations.jsonl --outdir experiments/results/ablations --commit <commit>
```

**Result** (5 Dec, apollo, at b4f0fc8; `experiments/results/ablations/`: `traces.csv`, one row per
trace and ablation, `summary.csv`, per bug, version and ablation; docs/results.md, E12, macros
`Abl*`). 2 240 traces analysed again: every one gives its campaign row's classifier count; the
reports differ from the rows only in the observed `2-buffering` of SuperLU_DIST's 640 traces and 18
of QE's, which the poll fix of 3 Dec (5a3b040) removed after the campaign. Per ablation, on the
bugs' versions (no fix trace is named under any):

- *L1 only* loses two bugs entirely: Cabana (its 1d is at L1+SP) and LAMMPS (its 2-buffering is
  observed). *Without SP* loses Cabana alone, whose analysis then takes 0.01 s a trace instead of a
  median of 342 s.
- *B fixed at 0* (every send synchronous) loses HYPRE 3.2.0 (both drivers) and NPB MG in every
  trace and HYPRE 2.10.1 in 33 of its 73: their alternatives need a buffered send. *B fixed at
  infinity* loses LAMMPS (a deadlock below 4 buffered bytes) and Cabana in 40 of 80 traces.
- *Without read bounds* is the campaign's analysis itself: no change.
- *The generic check*, on the sample: on every one of the 503 sampled traces it finished, the same
  classifier verdict and the same predicted findings as the indexed check but one (a Cabana trace,
  one finding more); median time 1 to 130 times the indexed check's (deal.II NBX 130, deal.II 80,
  SuperLU_DIST 16, HYPRE 8 to 10), and 57 of the 560 ran past 1 800 s (SuperLU_DIST 44, NPB MG 10,
  Cabana 3).

Every part of the analysis is thus needed by some bug, and no bug needs read bounds.

## End-to-end cell of a traced run (declared addition, 5 Dec 2026; rule committed before computing it)

The rule is [`endtoend.py`](endtoend.py)'s docstring, committed (16db0a7) before any of it was
computed: per counted traced run of a main configuration, on the bug and on the fix, the triage
rule T on that run's report alone (n = 1), then at most K = 3 forced replays down T's order, one
alternative with pins per site, each with its control, judged by the version's own judge; a run
reveals iff one of them is *changed* (pins matched, control correct, replay not), and the user stops
at the first. Replays already made with the same pins (the campaign's on the bugs, the fixes'
replays of 3 Dec) give their verdicts by the same rule; the others were replayed on apollo with the
campaign's subject builds (repo43's `third_party/apps`).

```bash
python3 experiments/protocol/endtoend.py pick --traces TRACES --out pick.csv --jobs 2
python3 experiments/protocol/endtoend.py missing --pick pick.csv --out todo.csv
python3 experiments/protocol/endtoend.py replay --todo todo.csv --out experiments/results/endtoend/replays.csv
python3 experiments/protocol/endtoend.py summary --pick pick.csv --rows experiments/results/endtoend/replays.csv \
    --outdir experiments/results/endtoend --commit <commit>
```

Two changes after the rule, neither to the rule: `missing --staged` (ba014fb) lists only the
alternatives the rule reaches next, round by round, since a run stops at its first change; and the
committed tables keep an id of each set of pins (`compact`, 466055e; the pins ran to 60 MB), which
`missing` and `summary` read as the pins. The pick ran at 16db0a7 (its `commit` column), the
replays at ba014fb, the summary at 466055e.

**Result** (5 Dec, apollo, `experiments/results/endtoend/`: `pick.csv`, `replays.csv`, `runs.csv`,
`cells.csv`). 2 240 runs (1 120 per version). 4 457 replays (with controls) are behind the cells:
2 122 made here (apollo, CPUs 4-11 and 36-43, NPB MG 4-15 and 36-47 (32 ranks on 24 threads), beside this track's other jobs: 1 018 of
the fixes' ran like their control and 1 was not realised; on the bugs 36 changed, 970 ran like
their control, 1 was not realised, 96 were inconclusive, of which 33 because the control did not
finish by T and 20 because MFEM's control failed with the bug's own message), the rest the
campaign's and the fixes' replays of 3 Dec. Revealing runs on the bugs' versions, by the declared
rule: SuperLU_DIST 140 of 320, QE 19 of 40, deal.II NBX 13 of 80, deal.II 9.3.0-rc1 3 of 40,
stempy 80 of 80; HYPRE 2.10.1, HYPRE 3.2.0 (both drivers), NPB MG, Cabana, MFEM and LAMMPS 0. On
the fixes no run raises a false alarm (0 of 1 120). Every revealing replay showed the bug's own
symptom. Why the others reveal nothing (`pick.csv` against triage's `sites.csv`): the replays do
reach the bug's site, in every run of HYPRE 3.2.0 (both drivers, at rank 2), NPB MG (all three),
MFEM, Cabana and LAMMPS (rank 1) and in 42 of HYPRE 2.10.1's 80 (rank 3), but the site's first
alternative with pins in the report's order is not the bug's: another probe alternative of the
same call (HYPRE), another receive's 1f (NPB MG, MFEM), the 1f at the call whose 1d at L1+SP is
Cabana's bug, a 1f beside LAMMPS's observed 2-buffering, which has no pin. One replay per site, as
T says, is too few where the bug's alternatives are a share of the site's (triage.csv,
`bug_share_at_site`). Of SuperLU_DIST's 140, 80 rest on the
campaign's replays, 56 on hangs past T here (14 distinct alternatives; no replay of a fix timed
out here) and 4 on a wrong x.

## Smoke test

Every path ran with 2 runs (2 passes, a suite's first 4 programs) on a-p13 on 24 Nov 2026, into
scratch directories since discarded; no job of the final code ended in a harness error.

Applications (`smoke.sh`, every application subject, every run.py and replays.py block):

| subject | Stretto (bug / fix) | MUST 1.11.2 | NINJA | plain, delays |
|---|---|---|---|---|
| HYPRE 2.10.1 | predicted 4/4 / no false alarm; replays confirmed | missed (8 ranks end since fan-in 4) | random hangs 1/2 at 4 ranks, app 2/2 at 8 | delays no hang |
| HYPRE 3.2.0 ex5 | predicted 4/4 / none | missed | random, system, app hang at times | none |
| PETSc ex2 | predicted 4/4 / none | tool failure 8/8: a deadlock report in PetscSF, fix too | app: APP-ERROR 59 in every run | none |
| NPB MG, 16 ranks | predicted 2/2 / none; replays 1 of 2 confirmed | missed | none | none |
| NPB MG, 32 ranks (plain, traced, MUST) | predicted 2/2 / none (analysis 729 s) | missed, centralised layout, 6.4 s a run | not smoked | plain 4.8 s; delays not smoked |
| deal.II rc1 | predicted 2/2 / none | missed (warnings only) | wrong logs in random, system, app | delays 2/2 wrong |
| deal.II NBX | predicted 4/4 / none | missed | none | none |
| Cabana | predicted 7/8, the struck run observed-reported; replays confirmed | missed | app: SIGNAL 11 in every run | delays hang 6/8 |
| stempy | predicted 4/4 / none | observed-reported 4/4, fix clean | app on the fix: SIGNAL 11 and hangs | delays 2/4 |
| MFEM 3.3.2 | predicted 2/2 at 4, observed-reported 2/2 at 8 | crash in every run, fix too | random, system, app reveal at 8 ranks | plain 2/2 at 8 ranks |
| LAMMPS | predicted 4/4 / none; eager 0: hangs, observed-not-reported | predicted 4/4 (send cycle), fix clean | eager 0: every run hangs, learning runs too | eager 0: every run hangs |
| SuperLU_DIST | predicted 16/16 / none | missed | app: SIGNAL 11 in every run | delays hang or wrong x in every run |
| QE elph_prt | predicted 2/2 / none | the fix beyond 600 s (amendment 5) | wrong tables at times | plain 1/2 wrong |

Suites (4 programs, 2 passes, both views): every block ran. MBI, MPI-BugBench and CorrBench
behave as their committed tables (MBI's first programs: Stretto observed-reported on the two
erroneous ones, MUST TIMEOUT on them as in `mbi.csv`; CorrBench's ArgError programs reported by
MUST); MUST 1.11.2 without its ThreadSanitizer layer reports none of the OpenMP data races
(missed 8/8); the OpenMP programs' delays and NINJA runs miss them too.

Thread campaigns: SLATE (series under both MPIs, traced cells), DLA-Future and PaRSEC (series,
traced cells, and replay.sh's replays in every mode, which threadreplays.py has replaced since),
Uintah under both MPIs (series: the plain builds truncate, the fixed ones pass, as committed),
MUST-vc on the four bugs, the L1+L lock replays (104 replays: 66 confirmed, 7 realised, 31
inconclusive, by replay_verdicts.py) and the MPI-PRV attempts on the twelve subjects (each
recorded: instrumenter crashes, Fortran, no events woven) all ran.

**What changed with Section 11, smoked again (24 Nov 2026, a-p13).**

- *A lone job's analysis apart (amendment 14).* NPB MG at 32 ranks, one traced run of the bug and
  one of the fix, beside NPB MG at 16 ranks: each 32-rank run held the machine alone (6 s), wrote
  its row without the analysis, and its analysis then ran as a one-thread job beside the 16-rank
  runs (the bug's trace: 740 s on one thread, predicted; the fix's 2 s, no false alarm; the rows
  keep the 32-rank runs' threads). The first invocation started the bug's analysis beside the
  fix's 32-rank run, on the four threads that run left: nothing now starts while a job that runs
  alone runs (checked with HYPRE's `plain-serial` beside its `plain`).
- *The suites' timeouts (amendment 15).* MBI and CorrBench's OpenMP programs (4 programs, both
  MPIs for the OpenMP ones): every tool setting's calibration on the programs labelled correct,
  `derive-suites`, then a pass of each tool at its T. T came out at 30 s for every tool on MBI's
  four, 44 s (delays), 45 s (NINJA), 77 s (MUST, its ThreadSanitizer runs included) and 30 s
  (Stretto) on the OpenMP ones; MBI's two erroneous programs hang until T in every tool's pass, as
  committed.
- *MUST with ThreadSanitizer (amendment 16).* MUST's ThreadSanitizer runs segfaulted in
  `MPI_Init_thread` (PMIx's shared-memory store, `pmix_gds_shmem_fetch`), fixed with PMIx's hash
  store (`PMIX_MCA_gds=hash`); under Open MPI its runs then hung at random over the
  shared-memory transport (a correct two-rank MBI program: 5 of 7 runs past 60 s, MPICH 6 of 6
  in 7 s), and over TCP (`OMPI_MCA_btl=self,tcp`) 12 of 12 ended in 2 s. In the smoke pass one of
  the four OpenMP programs under Open MPI still timed out (a correct one, `data_race_ibcast`), none
  under MPICH; MUST with ThreadSanitizer reported neither erroneous program's race
  (`data_race_bcast`, `data_race_ibcast`), and in a probe it reported `data_race_isend`'s, in
  its correct version too. The first run of a process count builds MUST's layout (about 20 s
  with ThreadSanitizer): suites.py makes that run once per pass, uncounted, before the timed
  runs, one pass at a time.
- *Thread replays (amendment 17)*, below.
- *MPI-PRV on NPB MG and QE (amendment 19).* `wacc` on `MG/mg.f` with the build's flags and on
  `PHonon/PH/elphon.f90` (as `elphon.F90`, `-D__MPI`, the QE build's modules beside it): the
  instrumenter weaves its aspect only into units named `.c`, `.cpp`, `.cc`, `.cxx` or `.c++`
  (`wac/aspect/compilers.py` of its image) and handed each Fortran unit to clang as it was;
  clang drives gfortran without the build's flags (`-fallow-argument-mismatch` rejected,
  include paths dropped), so neither compiled, and neither has a monitor call: unsupported, with
  what the instrumenter ran in the cell.

**Why every thread replay of the earlier smoke was inconclusive (amendment 17).** The harness,
not the tool:

| subject | earlier smoke | the committed campaign that confirmed | cause |
|---|---|---|---|
| PaRSEC | every replay and control `diverged` (synchronised otherwise than the trace) | `replay-modes-1rank.csv` (2 Nov, c466813): 28 of 30 per mode, on the uninstrumented build of the second thread hunt, whose build trees are gone | the only PaRSEC build left is experiments/atomics' (PaRSEC 6c49997 with its atomics instrumented), and the smoke recorded its atomics (the default). The committed run on that build (`replay-atomics.csv`, 2 Nov) is the same: 30 of 30 inconclusive by `sync_divergence` with the recording on, 30 of 30 confirmed with `STRETTO_ATOMICS=0` (`replay-atomics-off.csv`) |
| SLATE | 6 of 6 inconclusive | `replay-modes-4x1.csv` (2 Nov): 7 of 14 in mode after | the smoke ran replay.sh's defaults: grid 2x2, whose traced runs all end with a wrong factor (milestone E: 9 of 9), so a replay's wrong factor shows nothing; the confirmations came from grid 4x1, right-factor traces only, 4 threads, classes 1a and 1f in the collision range |
| DLA-Future | every replay and control ended with a misapplied lock pin (exit 86) | none: `replay-sync.csv` (30 Oct, 06286e5) is the same, 0 of 24 ran their course (pika hands tasks to its workers through lock-free queues; README of experiments/dlaf) | none to fix; the replays stay inconclusive by construction, which the table says |

threadreplays.py now traces and replays with the committed confirming campaigns' settings
(SLATE's 4x1 cell, right factors, 4 threads, classes 1a and 1f; PaRSEC's 1-rank cell; DLA-Future's
2x1 cell, 1f), and with `STRETTO_ATOMICS=0` on the atomics builds. The tracer and the replay
library of this commit, with no other change, reproduce the confirmations, so there is no
regression of the tool to report: PaRSEC through the scheduler, 2 traced runs, 2 of its distinct
alternatives in modes after and before, 8 of 8 replays confirmed (a probe beforehand: of 4 other
alternatives of one trace, one confirmed 2 of 2, two realised 2 of 2 (pins taken, the result
right: harmless in that run), one inconclusive (pins not taken)); SLATE, 8 traced runs, 2 with a
right factor, 76 distinct alternatives, 40 sampled, 3 of them replayed in mode after: every replay
took its pins and computed a wrong factor beside a right control, and 1 of the 6 is confirmed, the
other 5 inconclusive because the replay's synchronisation diverged after a gate gave way (3 to 6
of 10 per mode in the committed campaign); DLA-Future, 2 traced runs, 129 distinct alternatives,
2 replayed: misapplied lock pins, as committed.

**What changed with Section 12, smoked again (24 Nov 2026, a-p13; one or two runs a block).**

- *Thread campaigns' T (amendment 20).* The calibrations of SLATE's series, PaRSEC's series and
  traced cells, Uintah's MPICH series and MUST-vc on PaRSEC (one run of each cell's fixed variant;
  `derive-threads --runs 1`) gave T = 30 s for every SLATE and PaRSEC cell, 44 and 45 s for
  Uintah's two, 44 and 318 s for MUST-vc's two PaRSEC cells. Then SLATE's `plain-serial`, PaRSEC's
  series, traced cells and replays, MUST-vc on PaRSEC and Uintah under MPICH ran at those T, every
  row with its own cell's T. SLATE's concurrency check: one wrong factor and one run that Open MPI
  aborted with status 15 (MPI_ERR_TRUNCATE, its message lost), the collision's other symptom,
  which the series judge now counts (it was a tool failure).
- *Replays from the counted analyses (amendments 24 and 26).* PaRSEC: 2 traced runs of the replay
  cell, each analysed in its job (15 alternatives each), the enumeration from their alternatives
  only (30 distinct), 2 alternatives replayed: one confirmed in 1 of its 2 replays (so confirmed,
  share 1/2), one inconclusive. HYPRE 2.10.1 at 4 ranks: an enumeration over 1 traced run was
  superseded, with its replays, once the configuration had 3 (the scheduler logs "superseded"),
  and ran again; both of its 2 alternatives confirmed. A traced run whose analysis found nothing
  has its empty sidecar.
- *Suites (amendments 21 to 23).* MBI's erroneous programs that hang until T, labelled deadlocks,
  are observed-reported under the delays; MUST with ThreadSanitizer on six of CorrBench's OpenMP
  programs reported the data races of the erroneous `data_race_isend` and `data_race_send` under
  Open MPI (predicted; the data-race label lets them count) and none under MPICH; Stretto's pass under MPICH ran
  (built with MPICH's wrapper, traced with the MPICH tracer), its rows as under Open MPI; every
  Stretto row of the OpenMP pass has its cell (`plain` for run 0, `stretto` for the traced run).
- *MUST at 32 ranks (review item 12).* NPB MG's warm-up and a run of each version took mustrun's
  centralised layout, which it announced ("centralized checks"), and the warm-up took the cache's
  lock. The suites' MUST warm-up had taken a pass's first program of the process count, on MBI an
  erroneous one that hangs, and waited for the warm-up's 1 800 s cap: it now takes a correct
  program where there is one (MBI's two erroneous programs then hung until T = 60 s,
  observed-not-reported, as committed).

**What changed with Section 13, smoked again (25 Nov 2026, a-p13; one run a block).**

- *Timeouts on the suites (amendment 28).* MBI's and MPI-BugBench's first four programs under the
  delays, MUST and Stretto at T = 30 s: the erroneous programs that hang until T (MBI's two
  CallMatching programs, MPI-BugBench's four CallOrdering ones) are revealed by the delays and by
  Stretto (observed-reported, "timeouts 2/2" and "4/4" in summary.py) and are observed-not-reported
  under MUST on MBI, which reports nothing there, as in `mbi.csv`; MUST predicts MPI-BugBench's
  four; the correct programs are missed by every tool. With the rule of Section 12 these hangs were
  tool failures.
- *MUST's warm-up first, and its processes (amendment 31, item 6 of the review).* NPB MG at 32 and
  16 ranks: each warm-up started 33 and 21 processes, its job's threads, and the MUST calibration
  runs of each configuration started after it.
- *Uintah's cells (amendment 30).* The MPICH calibration ran the four committed cells (T = 44 or
  45 s each), then a series run of each, 8 rows: the plain build at 4 ranks with 2 and with 4
  threads did not pass (the symptom, observed-reported), the plain build at 2 ranks and with the
  MPI scheduler passed, as did every run of the fixed build.
- Amendment 29's kills and the adopted containers' labels are pinned by unit tests; no container
  was killed on purpose.

## Wall time

From the smoke test's job times, perfect packing on the 36 run threads (lower bounds):

| part | hours | dominated by |
|---|---|---|
| applications, without NPB MG at 32 ranks | 37 | SuperLU_DIST's delayed runs hanging until T (10 h), Cabana's L1+SP analyses (7 h) |
| NPB MG at 32 ranks, alone | about 12 | delays (a run of the fix more than 8 minutes, 80 runs: 11 h); its 40 analyses (12 minutes each) are one-thread jobs beside the others now (amendment 14) |
| MBI | about 4 | 39 of its 115 programs hang until T in every pass of every tool: T was 60 s, the calibration gives 30 s on the smoke's programs (amendment 15); MUST with ThreadSanitizer adds 10 passes |
| MPI-BugBench | about 12 to 24 | 171 of its 388 programs hang until T, 10 passes x 6 tools, and the budget view: 24 h at 60 s, half at 30 s |
| MPI-CorrBench, both MPIs | about 15 | 77 of 513 programs hang; Stretto's passes run native, traced and guard runs (its T was 30 s already) |
| CorrBench's OpenMP programs | about 4 | the budget views under MPICH, MUST with ThreadSanitizer under both MPIs |
| thread campaigns, MUST-vc, lock replays | about 12 | SLATE's replays (6 minutes an alternative and mode on 16 threads, 160 jobs: 7 h), the traced cells with their analyses, the lock replays (34 min); PaRSEC's and DLA-Future's replays take seconds each; the calibrations and concurrency checks of amendment 20 under 1 h, except MUST-vc on Uintah (below); Uintah's series with all four committed cells (amendment 30) about 1 h for both MPIs (5 s a run) |
| MUST-vc on Uintah | about 1.5 | every MUST-vc run of Uintah hangs (the committed campaign killed them at its 300 s): its calibration stops after the first 3 runs of each cell reach the 1 800 s cap (3 jobs of 2 cells, 1 h each on 18 threads, at most 3 x 1 800 s a cell), and both cells are "cannot run" (amendment 34): its 40 counted jobs are rows that say so, and run nothing |
| MPI-PRV attempts | under 1 | deal.II's instrumentation (9 min) |
| **whole campaign** | **about 100 to 110** | with packing below perfect, 4 to 6 days of the machine; the suites' share follows their calibrated T |

## Disk

Kept traces are small: the applications' at 40 runs per configuration and version 0.2 GB (NPB MG
included), the thread campaigns' traced cells about 0.5 GB, the suites' traced passes under 2 GB,
the alternatives' pins, MUST's reports and the outputs of failed runs well under 1 GB. Proposal:
keep every trace of every traced run, about 3 GB. The builds take about 11 GB (`third_party/apps`
10 GB, the suites 60 MB, SLATE and Uintah under `~/protocol/threads` about 1 GB), the images 2.8 GB
(`stretto-must-u`) and 0.1 GB (`stretto-uintah`).

## Open points

Sections 11 to 13 settled those of the earlier versions (MUST-vc on Uintah by amendment 34).
Left open:

1. **MUST with ThreadSanitizer under Open MPI** still timed out on one of four correct OpenMP
   programs in the earlier smoke pass over TCP; under MPICH none did. Its hangs are tool failures
   of the cells they fall in (amendment 22: a timeout on a program not labelled a deadlock).
2. **SLATE's replays diverge often** (5 of 6 in the earlier smoke, after a gate gave way): the
   counted replays will say how often; the committed campaign had 3 to 6 of 10 per mode.
3. **MUST 1.11.2 has no option that names its centralised layout** (review item 12): run.py
   takes the layout of a run without `--must:distributed` and checks mustrun's own announcement
   of it, which is as explicit as MUST allows.
