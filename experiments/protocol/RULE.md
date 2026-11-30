# Uniform evaluation protocol: the rule, fixed before any run

Question: what does every tool reveal per run, on the same configurations, counted the same way,
with intervals a reader can check? The committed results answer this only cell by cell: an audit
of 24 Nov 2026 found that their run counts range from 3 to 320 per cell, that one row of a table
mixes configurations, machines, MPI libraries, delay sets and NINJA builds, that the best NINJA
setting is chosen after the runs, and that Stretto leaves out the traced runs in which the bug
struck while the thread results count them. This file fixes one protocol for every tool and every
subject. It is committed before any run of the campaign. The decisions on the audit's open
questions were taken on 24 Nov 2026 and are written into the rules below.

The campaign's results replace the cells of the paper's tables. The earlier CSVs stay in the
repository as they are, and nothing in them is overwritten.

## 1. Principles

1. **One configuration set per subject**, the same for every tool (Section 4). A tool that cannot
   run a configuration gets a cell "cannot run", with the reason taken from an attempted run. A
   reason argued without a run does not count.
2. **One N.** N = 40 runs per configuration per tool on the buggy version, and N = 40 on the
   fixed version or control. This covers Stretto's traced runs, plain runs, random delays, NINJA
   and MUST, and holds for the thread bugs too. Suites are run in passes (Section 5).
3. **One outcome classification**, applied to every run of every tool (Section 3). Every run
   counts, and no run is left out after its outcome is known.
4. **No choice after the runs.** Every setting is reported separately. The main table shows the
   settings declared here: NINJA's random mode (Section 2.4) and the gate mode of the thread
   replays (Section 6). Everything else goes to the appendix.
5. **One machine.** Every run is on a-p13.
   - Runs use CPUs 0-17 and 40-57.
   - CPUs 18-19 and 58-59 are left for analysis, rendering and the LLM judges' container.
   - Each rank of a job is pinned to its own hardware thread, with no oversubscription.
   - Jobs run in parallel on disjoint CPU sets, so a job gets np of the 36 run threads. NPB MG at
     32 ranks runs alone.
   - Every CSV row records `host`, `cpus` and `jobs`.
6. **One MPI per configuration** for every tool. Open MPI 4.1.6 and MPICH 4.2.0 are those of the
   experiment image `stretto-exp:24.04`. MUST 1.11.2 is built in that image against both
   (Section 2.3).
7. **One frozen commit.**
   - The campaign runs from the first commit after this file that completes the harness changes
     of Section 7. Its hash is written in `README.md` beside this file before the first run, and
     in every row (`commit`).
   - A change to a tool during the campaign is a declared deviation, listed in `README.md` with
     its date and reason. Every block it can affect is run again.
8. **A rerun is declared.** A campaign is replaced only for a harness failure: a full disk, a
   killed container, a host pause. The failure is named in `README.md`. The replaced rows stay in
   the CSV with `superseded` set.
9. **A concurrency check.** Parallel placement is checked against running one job at a time. For
   each bug, the first configuration of Section 4 gets 40 plain runs at `jobs` = 1 beside the 40
   parallel ones, and both rates are reported with Fisher's exact test.

## 2. Settings

1. **Timeouts.** For each configuration and each tool setting, T is fixed before that block's
   runs:
   - T = max(30 s, 10 × the slowest of 10 runs of the fixed version under the same tool and
     setting);
   - for the buggy version, the same T;
   - for subjects without a fixed version, 10 runs of the buggy version whose symptom did not
     strike;
   - T is written in every row (`timeout`).

   A run past T whose bug is a hang counts as the symptom. A run past T on any other bug counts as
   a tool failure. Stretto's analysis gets 3 600 s. An analysis past that is a tool failure
   ("analysis timeout").
2. **Random delays.** One set, D50: before every send and before every receive, each rank sleeps
   for a delay drawn once per run from {0, 0, 0, 1, 5, 20, 50} ms, separately for sends and for
   receives (`experiments/stress_baseline.py`, `replay/pin.h`).
   - The seed is `Random(i*100+np)` for run i, as before, and is written in the row (`seed`).
   - Only delayed runs count in the delays column. Plain runs are a separate column.
3. **MUST.** Only release 1.11.2, built in `stretto-exp:24.04` against Open MPI 4.1.6 and
   against MPICH 4.2.0; the images of the earlier MUST campaigns are not used.
   - A run counts as reported when MUST's report names the racing call. The judgement is by call
     site, not by the kind of error.
   - NPB MG is judged by this rule like every other bug, with no cell set by hand.
   - Release 1.9.2 is dropped from every table, the MBI union and the sign tests included.
4. **NINJA.** One library carries all of the repairs of the earlier campaigns: random noise,
   Fortran, Testsome/Waitsome, Testall/Waitall and Waitany.
   - It is used for every subject. Every earlier NINJA campaign is run again with it.
   - The main table shows the random mode, which perturbs 10% of the sends by 50 ms.
   - The system-centric and application-centric modes are run everywhere, at the same N, and go to
     the appendix.
   - HYPRE 2.10.1's 1.2 s random setting goes to the appendix, as a row of its own.
   - Each configuration also gets 10 runs with no noise, recorded beside it.
5. **Plain runs.** 40 untraced runs per configuration, with nothing loaded. They give the symptom
   rate that every other column is read against.
6. **MPI-PRV.** It is attempted on every subject, the Fortran ones (NPB MG, Quantum ESPRESSO)
   included. A build or instrumentation failure is recorded from the attempt.

## 3. Outcome of a run

Two observations are made for each run r of the buggy version.

- **S(r):** the bug's own symptom occurred in r. It is decided by each subject's judge as committed
  (hang, wrong result, abort).
- **F(r):** the tool's report names the bug.
  - Stretto: a finding of the bug's class at its site (`classify.py`).
  - MUST: Section 2.3.
  - Delays, NINJA and plain runs: F(r) = S(r).

| category | S | F |
|---|---|---|
| predicted | no | yes |
| observed, reported | yes | yes |
| observed, not reported | yes | no |
| missed | no | no |
| tool failure | the tool or its analysis did not complete | |

**Main cell for every tool:** revealed per run = (predicted + observed, reported) / N, with its
Wilson 95% interval. Struck traced runs are analysed like every other run.

**Shown beside it:**
- Stretto's predicted / (predicted + missed): the share of clean runs whose trace predicts the bug;
- the symptom rate S / N of every tool, plain runs included;
- the number of tool failures.

On the fixed version, F without the bug is a false alarm; the false alarms are counted the same
way and are reported, whatever their number.

**Why N = 40:** with 0 of 40 the upper bound of the interval is 8.8% per configuration, and with
0 of 80 it is 4.6% per bug over two configurations. 40 of 40 gives a lower bound of 91%. The
worst-case half-width is 0.15. The paper's comparisons, Stretto at 0.9-1 against the other tools at
0-0.7, are separated at this N.

## 4. Configurations

| subject (bug / fix) | configurations, every tool | MPI |
|---|---|---|
| HYPRE 2.10.1 / 2.11.0 | `ij -solver 8 -pout 0`, np 4, 8 | MPICH |
| HYPRE 3.2.0 `ex5`, two levels / fix | np 4, 8 | Open MPI |
| PETSc `ex2` on HYPRE 3.2.0, two levels / fix | np 4, 8 | Open MPI |
| NPB MG 2.4.1 / 3.3.1 | class S, np 16, 32 (32 alone, on 32 hardware threads) | MPICH |
| deal.II 9.3.0-rc1 / 9.3.0 | `mapping_01`, np 4 | MPICH |
| deal.II NBX (issue 8929) / fix | `nbx_calls 3`, np 4, 8 | Open MPI |
| Cabana before PR 835 / after | `Test10NoTopo`, np 3, 4; `-repeat2` as a supplementary row for every tool | Open MPI |
| stempy 3.3.5 / 3.3.6 | np 4, 8 | Open MPI |
| MFEM 3.3.2 / 3.4 | the two-mesh driver, np 4, 8 | Open MPI |
| LAMMPS before / after the March 2017 fix | `in.displace`, np 4, 8; eager limit 0 as a supplementary row | Open MPI |
| SuperLU_DIST 9.3.1 / fix | the 4 reducible matrices (nos2, mhd3200b and blk12x6 at np 3, blk8x10 at np 6); the g20 contrast as a supplementary row | Open MPI and MPICH (8 configurations) |
| Quantum ESPRESSO `elph_prt` / fix | Ni, `-nk 3`, np 3 | MPICH |
| Uintah with hypre, SLATE CALU, DLA-Future, PaRSEC | the series cells and traced cells as committed in `experiments/{uintah,slate,dlaf,parsec}`, each with its fixed or control cell | as committed |
| MUST's vector-clock checks | the cells of the four thread bugs above | as above |

The driver arguments, inputs and judges of each subject are the committed ones in
`experiments/<subject>/`. Where a subject's script differs from this table, the table is the rule.

## 5. Suites

The suites are MBI (the 115 programs of `tab:rq2`), MPI-BugBench (388 programs) and MPI-CorrBench
(513 programs, and the 103 of its OpenMP directory). Every tool runs R = 10 passes, one run per
program per pass, on a-p13 under Open MPI. The tools are:
- Stretto, by traced run and analysis;
- random delays with D50;
- NINJA in its three modes;
- MUST 1.11.2.

CorrBench also runs under MPICH, as before. Two views are reported, both:

1. **Per run.** For each program, the share of the R runs that reveal its bug, and per pass the
   number of programs found. The mean and range over the passes are reported, along with F1 per
   pass.
2. **Budget.** Stretto and MUST get one run. Delays and each NINJA mode get up to 30 runs and stop
   at the first failure, as in `tab:rq2`. The budget is printed in each column's heading.

MBI's headline stays at L1. L2 by re-execution is a row of its own.

## 6. Replays

Replays apply only to configurations whose traces predict the bug.

- **Which alternatives:** every distinct alternative, by its set of pins, over the configuration's
  traces. If there are more than 40, a sample of 40 is drawn with the seed recorded.
- **Denominator:** distinct alternatives replayed. Replays per trace are reported only beside it.
- **Controls:** every replay gets its control run. A replay is confirmed by the subject's committed
  criterion: pins matched, the predicted outcome, and the control correct.
- **Thread replays:** the gate mode is `after`, the defaults of `stretto.confirm`
  (`experiments/replay_modes.sh`).
  - Gates give way after 1 000 ms without progress.
  - The control follows the recorded order beyond the horizon.
  - The modes `before`, `yield` and `both` go to the appendix as a sensitivity row.
- **L1+L lock replays:** every finding, two replays each, as committed.

## 7. Harness changes before the first run

- **Every CSV row** gains:
  - `host`, `cpus`, `jobs`, `timeout`, `seed` and `commit`;
  - `superseded`;
  - the outcome category of Section 3.
- **Thread campaigns** gain the `commit` column they lack.
- **`tables.py`:**
  - computes every proportion of the paper from these CSVs, with Wilson interval macros;
  - drops the macros that pick NINJA's best setting;
  - generates the numbers now typed by hand: threads, LLM, buffers and L2 by re-execution.

## 8. LLM baseline

The three conditions of `experiments/llm/` run k = 3 judges per item for every model reported, and
the mean and range are given.
- Condition 2 is scored on its 20 items, and on 19 beside condition 3 for comparison.
- Condition 3 keeps 19 items. The OpenFOAM negative `dcaf36` (batch b8) is a negative only by its
  command line, and its tree is identical to a buggy one.

## 9. What is outside this rule

The configuration sweep (`experiments/sweep/`) keeps its own rule, one traced run per cell, since
it answers a different question. The blind scans keep theirs. Timed overhead legs (`e4`) keep
their announced protocol.

## 10. Amendments before the first run (24 Nov 2026)

Building the harness and its smoke test (two uncounted runs per path, discarded) showed where the
rule above could not be applied as written. These amendments are made before any counted run, and
they override the sections they name.

1. **MUST's layout (2.3).** At 8 ranks, MUST's default layout reports a collective root mismatch
   that is not there (`MPI_Bcast` in `HYPRE_IJMatrixCreate`, on the fixed version too), then
   hangs, under both MPI libraries. MUST runs with `--must:fanin 4` at every process count. Its
   tool processes get hardware threads of their own. Where that layout needs more than the 36 run
   threads (32 ranks), the centralised layout is tried. If it fails too, the cell is "cannot run",
   with the attempt recorded.
2. **Launcher (1.6).** Every tool launches with Open MPI's `mpirun`, under either library, as the
   committed harness already did for MPICH programs: under the image's `mpiexec.hydra` every rank
   of a MUST run starts as a singleton.
3. **A run MUST stops at a deadlock (3).** The symptom is not observed. If the deadlock is at the
   bug's racing calls, the run is "predicted". If it is elsewhere, the run is a tool failure. S / N
   under MUST is therefore a lower bound, and the table says so.
4. **What MUST reports (2.3).** Only MUST's errors count, not its warnings: `INTEGER_ZERO` and
   other warnings sit at racing sites on fixed versions too.
5. **Calibration that does not end (2.1).** A calibration run that does not end within 1 800 s
   is a tool failure. T comes from the calibration runs that ended. If none ended, T = 1 800 s.
6. **MUST's warm-up (2.1).** MUST's first run per process count and library builds its layout. One
   uncounted warm-up run precedes calibration.
7. **NINJA's learning run (2.4).** The NINJA mode that needs a learning run learns from one run
   before calibration. That run gets the 1 800 s cap and up to 3 tries. A configuration whose
   learning run never finishes has the runs of that mode counted as tool failures.
8. **Binding (1.5).** Every rank is bound to its own hardware thread, by Open MPI's launcher. The
   committed scripts did not bind, so earlier rates and these may differ, and both are kept.
9. **Where Stretto's analysis runs (1.5).** It runs on the job's own threads, after the traced run
   ends, not on CPUs 18-19 and 58-59. Analyses do not then compete with each other for 4 threads.
10. **Replay rows (6).** Their outcome column holds the replay's verdict: confirmed,
    not-confirmed or inconclusive. The categories of Section 3 describe tool runs.
11. **MUST's vector-clock checks (2.3).** They are a separate tool, run from their artifact's image
    as committed in `experiments/mustvc/`. "Only release 1.11.2" applies to MUST itself.
12. **MFEM's symptom (3).** MPI_ERR_TRUNCATE counts besides "integer set not found": a receive
    takes the next mesh's longer row, the same wrong match.
13. **`tables.py` (7).** Its changes compute from the campaign's tables and do not affect a run.
    They are made after the campaign, against the committed CSVs.

## 11. Amendments after the smoke of the suites and thread campaigns (24 Nov 2026)

These were also made before any counted run.

14. **The analysis of a job that runs alone (9).** NPB MG at 32 ranks runs alone. Its trace is
    analysed afterwards as a job of its own on one hardware thread, beside the other jobs, so that
    31 threads do not wait for one analysis. The analysis budget of 2.1 is unchanged.
15. **Timeouts of the suites (2.1).** Each suite gets one T per tool, calibrated before its passes.
    - Every program the suite labels correct runs once under the tool, with at most 300 s.
    - T = max(30 s, 10 × the slowest of those runs).
    - The committed tables' 60 s and 30 s are not used.
16. **MUST on programs with threads (2.3).** Data races are MUST's to report only with its
    ThreadSanitizer build, so MUST runs on the OpenMP programs of CorrBench, and on MBI as in the
    committed `must1112tsan` column, with TSan on. A cell without it would measure a
    configuration in which MUST is not designed to report what is asked.
17. **Thread replays (6).** Section 6 applies to the thread campaigns as to the applications:
    - the replays cover the distinct alternatives over a cell's traces, with a seeded sample of 40
      if there are more, not samples per trace;
    - DLA-Future, which has no gate modes, replays in its one mode, and the table says so;
    - before any thread replay is counted, the smoke's result (every replay inconclusive, unlike
      the committed campaigns) is explained and the cause fixed or stated.
18. **Builds of the thread campaigns (1.7).** The DLA-Future, PaRSEC, MPICH Uintah and MUST-vc
    builds that survived from the committed campaigns are used. Each is checked against the
    commit its campaign records, and the check is written in `README.md`.
19. **MPI-PRV on Fortran subjects (2.6).** The instrumenter is run on NPB MG and Quantum ESPRESSO.
    The cell records what it did, not what it would do.

## 12. Amendments after an independent review of the harness (24 Nov 2026)

A reviewer who had not written the harness read it against this rule before any counted run.
These amendments settle what the review found the rule left open.

20. **Thread campaigns (2.1, 1.9).** Section 2.1 and the concurrency check of 1.9 apply to them as
    to the applications: T is calibrated on 10 runs of each cell's fixed or control version, and
    each thread bug gets 40 plain runs of its first cell run alone. A script's own fixed timeout
    is not used, and no row carries a timeout that is not a number.
21. **MUST's cells on the suites (2.3, 1.4).**
    - On the OpenMP programs of CorrBench, MUST with TSan is the main cell and MUST without TSan
      goes to the appendix.
    - On MBI, MUST without TSan stays the main cell, as in `tab:rq2`, and MUST with TSan is the
      appendix column `must1112tsan`.
    - NINJA's system-centric and application-centric modes go to the appendix in the budget view
      too.
22. **Verdicts on the suites (3, 2.1, 2.3).**
    - A suite program carries one labelled bug, so MUST's report counts when it holds any MUST
      error. Data-race reports of the TSan build count on data-race programs; no other warning
      counts.
    - A timeout is the symptom only on programs labelled as deadlocks. On any other program it is
      a tool failure.
    - The suites' random delays keep the committed per-program seeding,
      `Random("<seed>:<program>")`, with the pass's seed recorded. `Random(i*100+np)` is the
      applications' seeding.
23. **Stretto's run on a suite (5).** Stretto's run is the traced run.
    - The untraced (native) runs the suite scripts make go to the plain cell.
    - The buffer guard's runs go to a separate appendix cell.
    - No untraced run is counted under Stretto.
24. **A thread alternative's verdict (6).** Each thread alternative is replayed twice in each gate
    mode. It counts as confirmed in a mode if at least one of its replays is confirmed. A
    confirmed replay is a witness that the alternative occurs. The share of confirmed replays is
    given beside it.
    - SLATE's replays start only from traces whose factor came out right, since a wrong-factor
      trace's control cannot be right.
    - This restricts the replays, not the counted traced runs, and the table says so.
25. **Runs that end early or leave nothing (3, 1.3).** Each of these is a row with outcome "tool
    failure" and is never rerun:
    - a run killed before T, out of memory or otherwise;
    - a traced run whose trace is empty or unreadable;
    - an analysis killed for memory.

    Only a harness failure under 1.8 reruns anything.
26. **Replays use the counted analysis (6, 2.1).** The alternatives replayed are those of the
    counted analyses, within their 3 600 s budget. A trace whose analysis is a tool failure gives
    none. Enumeration starts only when every counted traced run of the configuration is in its
    table. It is redone, and the earlier enumeration superseded, if that set of runs changes.
27. **Uintah's symptom (3).** As committed, every run of the plain builds that does not pass is the
    symptom: the garbage reduction's abort ("fail") and a hang alike.

## 13. Amendments after the review of the harness's fixes (25 Nov 2026)

The same reviewer read the fixes of Section 12 before any counted run. Two of the amendments of
Section 12 were worded against what the suites and the machine can tell apart; these replace
them.

28. **Timeouts on the suites (replaces the second point of 22).** MBI and MPI-BugBench label a
    bug's class (MessageRace, CallOrdering, ...), not its symptom, and most of their bugs show
    as a hang. As in `tab:rq2`, a run of a program labelled erroneous that does not finish within
    T shows the symptom. On a program labelled correct, a timeout is counted as committed. The
    share of each column's reveals that are timeouts is given beside it.
29. **Which kill is a tool failure (25, 1.8).** A run whose container exits 137 before T is a
    tool failure only when Docker records it as killed by the job's own memory limit. Any other
    kill (by an operator, by the host's memory cap, by a stopped daemon) is a harness failure
    under 1.8. The same applies to a container that leaves no row. Its run is done again, the
    replaced row, where there is one, is kept with `superseded` set, and the rerun is listed in
    `README.md`.
30. **Uintah's cells (4).** Every cell of `experiments/uintah` as committed is run, the
    `-nthreads 2` cell at np 2 and the `mpi-scheduler` control at np 4 included.
31. **MUST's warm-up comes first (amendment 6).** No MUST run of a configuration, calibration
    included, starts before that configuration's warm-up has ended.
32. **Stretto's F on the suites (3).** A suite program carries one labelled bug and no site, so
    F is any finding of an error class, with two exceptions that only restate the run's own
    failure: an observed abort alone, and observed-only findings on a run that ended in its own
    error (an MPI error, a signal, a nonzero exit). Such a run is observed, not reported. An
    observed deadlock on a hung run counts: it names the blocked calls, as MUST's deadlock report
    does. This holds on all three suites. `tab:rq2`'s committed count is recomputed under this
    rule, and any difference is reported.
33. **Which kill is a tool failure (replaces the first sentences of 29).** A run killed before T is
    a tool failure only when its own container's memory limit was hit: the `oom` counter of the
    container's `memory.events` rose during the run. A kill by the host's or a parent slice's
    memory cap, by an operator or by a stopped daemon is a harness failure under 1.8 and is run
    again. So is a container that disappears and leaves no row. A job that ends with a harness
    error of its own (an exception in the harness or in a judge) is not run again: its block
    stops until the error is fixed, and that is a declared deviation. A replaced row is kept in
    its table with `superseded` set.
34. **A tool that cannot run its fixed version (1.1, 2.1, amendment 5).** If the first 3
    calibration runs of a cell's fixed or control version all reach the 1 800 s cap, calibration
    stops and the cell is "cannot run", with that attempt as its reason. Its counted runs are not
    made. This is decided by the calibration alone, for every tool and cell alike; the only cell
    known to be affected beforehand is MUST's vector-clock checks on Uintah, whose every committed
    run hangs.

## 14. Amendments during the counted phase (25 Nov 2026)

These were made after the calibration had ended and the counted phase had begun, on outcomes
already seen. They are declared deviations under 1.7 and 1.8. None leaves a run out.

35. **The launcher's own abort after the program ended (3, amendment 2).** Open MPI's `mpirun`,
    the launcher of every tool under either library, sometimes aborts in glibc's heap check as it
    shuts down. This happens after every rank has ended and the program has printed its normal
    end. The kept output shows `tcache_thread_shutdown(): unaligned tcache chunk detected`,
    reported by Open MPI's own signal handler, which MPICH's ranks do not have. Before this
    amendment it was seen only on NPB MG at 32 ranks under MPICH with a preloaded library: 7 of
    the 40 calibration runs under NINJA and Stretto, 0 of 10 plain runs, and 4 counted runs.
    - Such a run is not a tool failure. Its S is decided from the program's output, as if the
      run had ended with status 0 (the `says` column). Stretto's F comes from its trace's
      analysis (the `reported` column).
    - The rule holds for every subject and tool. A run qualifies by that signature in its kept
      output and by the program's normal end. The outcome it would get does not decide.
    - The raw rows are not changed. `tables.py` reclassifies them from the kept outputs, and
      gives the number of rows moved beside each cell. The counts without this amendment go to
      the appendix.
36. **MUST-vc on Uintah and DLA-Future run again after the campaign (11, 34, 1.8).**
    - **Uintah.** The harness ran Uintah's MUST-vc block without the source tree that the build's
      input directory links to (`/src`, as committed in `experiments/mustvc/README.md`). So
      `sus` stopped at parsing its input in every run of the block, with and without MUST-vc.
      This is a harness failure under 1.8. The block's calibration and counted rows are kept
      with `superseded` set. The block then runs again after the campaign, from its calibration,
      at a commit that mounts `/src`. Amendment 34 then decides whether its cells run.
    - **DLA-Future.** The plan ran DLA-Future's MUST-vc cells only in the artifact's MPICH
      image, where the program crashes without MUST too, as committed. It left out the Open MPI
      image `mustvc:1.9-omp-openmpi`, in which the committed comparison was made. That block (a
      calibration and 40 counted jobs, with `OMPI_MCA_rmaps_base_oversubscribe=1` as committed)
      runs after the campaign at the same later commit. Both DLA-Future blocks are reported.
    - These rows carry the later commit. Every other row keeps the frozen one.
37. **More machines for MUST's passes over MPI-CorrBench (1.5, 2.1, 15; 26 Nov 2026).** A
    change of logistics, made for wall time on each block's remaining cost, before any pass it
    moves had run. Five blocks move whole from their next pass on:
    - `corrbench/mpich-must-1.11.2` and `corrbench/openmpi-must-1.11.2` to apollo (AMD EPYC 9115,
      hardware threads 4-15 and 36-47);
    - `corrbench-openmp/mpich-must-1.11.2`, `corrbench-openmp/mpich-must-1.11.2-tsan` and
      `corrbench-openmp/openmpi-must-1.11.2` to focs (Intel Xeon w9-3495X, hardware threads
      44-55 and 100-111).

    They run from the frozen commit's tree, in the same images (the same layers; apollo's Docker
    gives them other IDs), on the suites' builds copied from the experiment machine, at the T
    calibrated there. Each row records its host.
    - These are the blocks whose outcome depends least on the processor. MUST judges each program
      by the run it sees, and the experiment machine stays the only host of NINJA, random delays,
      Stretto and every application, whose cells were calibrated there.
      `corrbench-openmp/openmpi-must-1.11.2-tsan` stays too, since a pass of it was running.
    - The first pass of each moved block ran on the experiment machine, so each of these cells
      holds passes from two hosts. The appendix gives each cell's passes per host, and flags a
      program whose verdict differs between them.
    - focs and apollo are shared with projects that time benchmarks. While a marker of theirs
      exists, nothing of the campaign runs there: `quiet.sh` stops the scheduler, killing its
      running passes, and starts it again after. A killed pass is run again from its start and
      its partial table is discarded, as for any stop (amendment 33).
    - The experiment machine's scheduler was restarted without these blocks, adopting its
      running containers. After the campaign, each moved block's table from its machine
      replaces the experiment machine's. It started as a copy of it, so it holds the first pass
      too. Each machine keeps its own journal.
38. **Random delays on MPI-CorrBench run again after a harness fix (1.8; 26 Nov 2026).** The
    random delays are applied by the replay library, preloaded, which announces itself when MPI
    starts. The harness took a run without that announcement for a library that did not load,
    and stopped the pass. Some erroneous programs of MPI-CorrBench fail before `MPI_Init`, such
    as `conflo/pt2pt/MisplacedCall-MPISend`, which calls `MPI_Send` first. Some others crash in
    a way that loses rank 0's output. So the first pass of all four blocks stopped, on
    25 Nov, and none of their rows was written:
    `corrbench/{mpich,openmpi}-delays-D50` and `corrbench/{mpich,openmpi}-delays-D50-budget`.
    - This is a harness failure under 1.8. From the fix on, a run that did not end with status 0
      may lack the announcement, and its outcome is judged as usual. A run that ends with
      status 0 without the announcement is still a harness error. The calibration is not
      affected: it runs only the programs labelled correct, which all start MPI, so T stays.
    - The four blocks run in full at the fix's commit, on the experiment machine, where they
      were calibrated. They run beside the campaign on the hardware threads 18-19 and 58-59 of
      its node, which the scheduler's pool leaves out, and on the whole pool once the campaign
      has ended. These rows carry that commit.
39. **MUST with ThreadSanitizer under MPICH back to the experiment machine (1.8, 37; 27 Nov
    2026).** On focs, ThreadSanitizer's runtime stopped most runs of
    `corrbench-openmp/mpich-must-1.11.2-tsan` at their start, with `FATAL: ThreadSanitizer:
    unexpected memory mapping`. That runtime comes from the image's clang. It rejects some of the
    addresses at which the host's kernel maps the program, and the kernel picks them at random.
    - In 9 passes, 789 of the 927 runs were tool failures after about 1 s. 55 of the 103
      programs had both outcomes. One program, rerun by hand in the same image, failed 6 times of
      8 with that message.
    - On the experiment machine, the same runtime in the same image gave no such failure in a
      pass of `corrbench-openmp/openmpi-must-1.11.2-tsan`: its 10 tool failures are timeouts.
    - This is a harness failure under 1.8: the host, not MUST or the program, decided these
      outcomes. Amendment 37's premise, that a MUST block's outcome depends least on the
      machine, does not hold for this one.
    - The block's rows from focs are kept beside its table and not counted. The block runs in
      full on the experiment machine, from the frozen commit. It never had a pass there:
      amendment 37 said otherwise, wrongly. Its cell thus has one host.
    - The other moved blocks run MUST without ThreadSanitizer. Their passes on focs and apollo
      match the experiment machine's first pass within a few programs per outcome, and stay
      where they are.
40. **The tables read fields beyond 128 KiB (1.8; 28 Nov 2026).** Python's csv module refuses a
    field longer than 128 KiB by default. The pins of an alternative at NPB MG's 32 ranks are
    longer. On the cluster (job 1218021), `replays.py enumerate` wrote them, and the next read
    of that table, in `rows.read`, stopped with `field larger than field limit (131072)`. The
    campaign's replays, which have not started, read the same tables the same way.
    - `rows.py` raises the limit when it is imported, so every reader of the campaign's tables
      takes such fields. Nothing that read before reads differently: a field under the limit
      is unchanged, and the only change is that a read which raised now succeeds.
    - No counted row was read with the old limit and none is replaced. The replays (Section 6)
      run at a commit that has this fix, and their rows carry it in `commit`.
41. **A replay's output that is not UTF-8 (1.8; 29 Nov 2026).** The harness read a forced run's
    output as strict UTF-8, while `run.py` reads a plain run's with undecodable bytes replaced.
    NPB MG's first replay at 32 ranks wrote such bytes to stderr, and the read raised, so its
    block, `npbmg/replay`, stopped on a harness error before any replay row was written.
    - This is a harness failure under 1.8. From the fix on, `run_pinned` replaces undecodable
      bytes as `run.py` does. An output that is UTF-8 reads as before, so no row written
      earlier would differ.
    - `npbmg/replay` runs in full at the fix's commit, on the experiment machine, after the
      other replays of amendment 40. Its rows carry that commit.
42. **A MUST-vc run that did not reach the driver's end (3, 11; 29 Nov 2026).** `apps.sh`
    takes a run's `result` from MUST's wrapper, which says `FINISHED` once its own analyses are
    done, even when a rank of the program died. The driver's verdict, `script_outcome`, is
    `crash` for such a run: the program never printed its summary line. The adapter decided a
    tool failure from `result` alone, so those runs were counted as `missed`. Rows found:
    - all 160 MUST-vc rows of `mustvc/dlaf-openmpi`: rank 1 dies of signal 11 in MUST's stack
      unwinding (`libdw`'s `dwarf_attr`);
    - 3 of 160 of `mustvc/dlaf` and 37 of 160 of `mustvc/parsec`;
    - none of `mustvc/slate`.

    The change:
    - A MUST-vc run whose verdict is `crash` or `hang` and that names the bug's pair in no report
      (`culprit` 0) is a tool failure, as the adapter's rule already says ("a MUST-vc run that
      did not end otherwise than by the bug's symptom").
    - The raw rows are not changed. `tables.py` reclassifies them from `script_outcome` and gives
      the number of rows moved beside each cell; the counts without this amendment go to the
      appendix.
    - No run is repeated: the rows hold everything the rule needs.
43. **The re-execution shim was never built (1.8; 30 Nov 2026).** `mbi/openmpi-stretto-L2` runs
    MBI with L2 by re-execution, which preloads `rerun/bin/openmpi/libstretto-rerun.so` into each
    re-executed rank. The README's list of builds named the tracer and the replay library but not
    the shim, and no copy of the repository on the experiment machine had it. ld.so ignores a
    preload it cannot open, so every re-execution ran without the shim and wrote no log
    (`rerun_unreliable`: "the shim wrote no log"). L2 then decided nothing: the `l2` column is
    empty in all 1 150 rows, and the row repeated the L1 one (61 of 65).
    - This is a harness failure under 1.8, found when the tables were read. The block's rows are
      superseded.
    - From the fix on, the re-execution runner refuses to start without its shim, as the replays
      already do without their library. The README lists the shim among the builds.
    - `mbi/openmpi-stretto-L2` runs in full again at the fix's commit, on the experiment
      machine, with the shim built in the experiment image. Its rows carry that commit.
    - No other block re-executes, so nothing else is affected.
44. **Two MBI blocks shared one work directory (1.8; 30 Nov 2026).** `run_mbi.py` builds, traces
    and analyses each program in `--work`, whose default is one directory of the repository per
    corpus, `experiments/results/mbi`. The harness did not pass `--work`. In the counted phase,
    pass *i* of `mbi/openmpi-stretto-traced` and pass *i* of `mbi/openmpi-stretto-L2` started
    together, for each of the 10 passes (the journal), so two runs of a program could write the
    same trace directory. The rerun of amendment 43 put all 10 L2 passes side by side and
    stopped on it: traces missing or half written, with analyses crashing.
    - This is a harness failure under 1.8. Both blocks' rows are superseded, the traced block's
      too, since nothing in its rows shows which of its traces were overwritten.
    - From the fix on, every suite job of Stretto passes `--work <its job directory>/work`.
    - Both blocks run in full again at the fix's commit, on the experiment machine. Their rows carry
      that commit.
    - `mbb/openmpi-stretto-traced` ran alone in its directory (the journal shows no other job in it),
      and its rows are kept.
45. **NINJA and MUST on the cluster (30 Nov 2026).** This amendment does not change the campaign
    on the experiment machine. It fixes how the cluster's replication of this protocol
    (docs/cluster.md, "The protocol across nodes") adds NINJA's and MUST's columns, since the
    cluster runs no containers and the image cannot be used there.
    - Builds. NINJA comes from `experiments/ninja/build.sh`, at the same commit and with the same
      repairs. MUST 1.11.2 comes from the image's `configure-must.sh`, with the same flags and the
      same compiler (clang 18.1.3). Both are built against the system's Open MPI 4.1.6 and the
      image's MPICH 4.2.0 packages unpacked by `mpich.sh`. MUST's build dependencies are the
      nodes' own, at the image's versions. elfutils' headers, which the nodes lack, are the
      image's version unpacked from its snapshot, so MUST's stack traces carry files and lines as
      in the image, and its reports are judged by the same call sites. A build without libdw
      stops. LLVM's development dependencies that a node lacks come from the snapshot the same
      way.
    - Prerequisites. Each configuration's NINJA learning runs and MUST warm-up run before its
      calibration, as `schedule.py` orders them.
    - Placement. MUST's tool processes run beside the ranks, in the same blocks over the nodes,
      and the job asks for their slots. The layout is chosen as on the experiment machine, so each
      configuration takes the layout it took there.
    - Every other rule (N, T, outcomes, judges) is the campaign's. The cluster's cells are compared
      with the experiment machine's, not pooled with them.

