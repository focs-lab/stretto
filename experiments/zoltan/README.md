# Zoltan: the unstructured communication package and the regression suite

A blind scan of the fourth hunt (1 Dec 2026), chosen in place of Realm's MPI network (which
Stretto cannot analyse, [experiments/realm](../realm/README.md)), like the scans of Athena++ and
StarPU ([experiments/athena](../athena/README.md)): the shipped tests are traced and analysed
first, the findings committed (the pre-registration), and only then is the communication code
read at the reported sites. The reason to look here (a scouting `grep`, unverified before the
scan): Zoltan's unstructured communication package posts receives from `MPI_ANY_SOURCE`
(`Utilities/Communication/comm_invert_map.c`, `par/par_median_randomized.c`), and Zoltan ships a
regression suite of 25 test directories with about 1 000 driver inputs at 1 to 11 ranks.

Zoltan from Trilinos 6c620af (30 Nov 2026, `packages/zoltan`), built with its own autotools build
and its driver `zdrive`, ParMETIS 4.0.3 (Ubuntu's), gcc 13, Open MPI 4.1.6 (`build.sh`, in the
DOLFINx image, [experiments/dolfinx/Dockerfile](../dolfinx/Dockerfile), which has ParMETIS),
MACHINE=a-p13, CPUs 0-7,40-47. The autotools build leaves `comm_default.c`
(`zoltan_get_global_comm`) out of the library, which the driver needs; `build.sh` compiles it in.
What was read before the pre-registration: `configure --help`, the test directory's `README`,
the harness `test/ctest_zoltan.pl` (how it selects inputs per package, runs `zdrive` and compares
its output with the answers) and a test directory's `CMakeLists.txt` (the process count), the
names of the source files that call wildcard receives (the `grep` above), and the function names
and line numbers that `stretto sites` prints.

## Blind scan (pre-registration)

Recorded before any of Zoltan's communication code was read (`src/Utilities/Communication`,
`src/par`, `src/rcb`, `src/phg`, `src/driver`); what was read is listed above.

**What ran.** `scan.sh` (`RUNS=1`), 1 Dec 12:40-14:58 +08, MACHINE=a-p13, CPUs 0-7,40-47, Open MPI
4.1.6: Zoltan's harness `ctest_zoltan.pl` in each chosen test directory, for the packages
`Zoltan` (native methods) and `ParMETIS`, at the directory's process count, every `mpiexec` call
traced (`mpiexec` of this directory); each trace analysed at L1 (`stretto analyze --json
--no-order --no-sp`: the single-path explorer took over 13 minutes on a 1 500-record trace of the
pilot) and its sites named. Nine directories: `ch_7944`, `ch_brack2_3`, `ch_bug`, `ch_degenerate`,
`ch_degenerateAA`, `ch_drake`, `ch_ewgt`, `ch_grid20x19` (Chaco graphs, 1 to 6 ranks) and
`hg_simple` (a hypergraph, 4 ranks): 293 traced `zdrive` calls. Tables:
[scan-openmpi-runs.csv](scan-openmpi-runs.csv) (one row per call: directory, package, input,
ranks, the harness's verdict for the input, report status, findings by level and class, the
analysis commit and the commit), [scan-openmpi-sites.csv](scan-openmpi-sites.csv) (per call and
site), [cycles-openmpi.csv](cycles-openmpi.csv) (`cycles.py`: the records of every observed
`2-buffering` cycle, named by their sites) and [alt-calls-openmpi.csv](alt-calls-openmpi.csv)
(`experiments/dolfinx/alt_calls.py` on the 125 traces kept, `ch_bug` and `hg_simple` with the
`Zoltan` package: whether each alternative gives its receive a message of the same exchange).

Deviations: the suite has 25 directories and about 1 050 inputs; at 2 to 3 minutes per traced call
and analysis on the hunt's 16 processors, shared with the other two scans, the scan ran the nine
directories above and stopped. `ch_hammond` (8 ranks) was run once and its traces lost to a disk
emergency of the host before 64 of its 71 calls were analysed; it is left out. The host's free
disk fell below the hunt's guard several times (other lanes' files); the container was stopped,
later paused, and resumed (`RESUME=1`). To free space, traces without a finding, and later all
but those of `ch_bug` and `hg_simple` with the `Zoltan` package, were deleted after their
analysis. One analysis (`ch_brack2_3`, `phg`) ran past its 30-minute limit.

**The runs.** Every `zdrive` call exits 0. The harness's comparison with the stored answers passes
151 and fails 81 of the 232 `Zoltan` inputs and passes 10 of the 61 `ParMETIS` ones ("Diff
failed"): the answers come from other builds (the harness picks `answersZOLTANID64` when it
exists, and another ParMETIS), so the verdicts are recorded but are no oracle here.

**Findings, by site.** 289 reports degraded only by `--no-order`, 3 complete (1 rank); two
classes:

| # | Site | Class, level | Calls (of 293) | Per call |
|---|---|---|---|---|
| Z1 | `Zoltan_Comm_Invert_Map`, `src/Utilities/Communication/comm_invert_map.c:142` | `1f` at L1 (another sender of the same shape) | 289, every directory, both packages | 87-2 328 |
| Z2 | `Zoltan_Comm_Exchange_Sizes`, `src/Utilities/Communication/comm_exchange_sizes.c:47` (send) and `:55` (receive) | observed `2-buffering`: the observed run deadlocks without buffering, a cycle of each rank's send and its receive | 253, every directory, both packages | 1; 211 below 4 bytes of eager limit, 41 below 72, 1 below 48 |
| Z3 | `Zoltan_RB_reduce`, `src/par/par_median.c:635` (send) and `:636` (receive) | observed `2-buffering`, a send and a receive per rank of a pair | 4, `ch_bug` (`rcb-ts`, `rcb-partlocal2-ts`, `rib-ts`, `rib-partlocal3-ts`) | 1, below 72 bytes |
| Z4 | `Zoltan_RB_sum_double`, `src/par/par_tflops_special.c:142` (send) and `:143` (receive) | observed `2-buffering` | 1, `ch_bug` (`rcb-partlocal3-ts`) | 1, below 72 bytes |

So 258 of the 293 calls (89%) carry a finding that says the observed run itself needs the MPI
library to buffer messages: below the stated eager limit, with no other change, it deadlocks.
Every alternative of Z1 in the 125 kept traces (104 283) gives its receive a message of the same
exchange as its observed one (`alt-calls-openmpi.csv`).

**Questions for the reading.** Z1: does `Zoltan_Comm_Invert_Map` take its messages in any order
(sizes or lists stored by source)? Z2 to Z4: do these routines post blocking sends before their
receives, so that each rank waits in a send that only buffering completes; do they hang when
the library buffers nothing (an untraced run with the eager limit forced down), and does a send
that cannot block (or a receive posted first) remove that?

## Verdicts (after the pre-registration, from reading the code at the sites)

Read from 15:01 +08 (after a45efd3): `src/Utilities/Communication/comm_exchange_sizes.c`,
`comm_invert_map.c:55-170`, `src/par/par_median.c:590-655` (`Zoltan_RB_reduce`) and
`src/par/par_tflops_special.c` (the binary exchanges). Line numbers are those of 6c620af.

| # | Verdict | Why |
|---|---|---|
| Z1 | harmless by design | `Zoltan_Comm_Invert_Map` learns how many messages it gets (`MPI_Reduce`, `MPI_Scatter`), posts that many `MPI_Irecv(MPI_ANY_SOURCE, tag)` of one length each before it sends, and records each length with its status's source (`procs_from[i] = status.MPI_SOURCE`, `:154-158`): any order gives the same map. The collectives at its start keep two calls apart |
| Z2 | **a real bug, latent at the default eager limits**: the routine deadlocks when the MPI library does not buffer a 4-byte message | `Zoltan_Comm_Exchange_Sizes` (`:44-58`) sends every size with a blocking `MPI_Send` before it posts any receive. When the sends form a cycle (rank 0 to 1, 1 to 2, 2 to 0, as in the traces), every rank waits in its `MPI_Send` for a receive that its peer posts only after its own send returns; only buffering lets the sends return. The MPI standard calls such a program unsafe (MPI 4.1 section 3.5: a send may block until the matching receive is posted). It is called by `Zoltan_Comm_Resize` (`comm_resize.c:241`), which every plan whose items vary in size goes through: object migration (`lb_migrate.c:485`), the hypergraph partitioner (`phg_comm.c`, `phg_coarse.c`, `phg_build_calls.c`), hierarchical partitioning, and reverse communication (`comm_do_reverse.c:130`) |
| Z3, Z4 | **the same bug** in the reductions of RCB and RIB with `TFLOPS_SPECIAL` (`Zoltan_RB_reduce`, `par_median.c:635-636`; `Zoltan_RB_sum_double` and `Zoltan_RB_max_double`, `par_tflops_special.c:142-143`, `:209-210`; and the exchange at `:74-75`) | each step of the binary exchange is a blocking `MPI_Send` to the partner followed by the `MPI_Recv` from it, head to head: both partners wait in their sends unless the library buffers the message (up to 72 bytes in the traced runs) |

The fix (`fix-buffering.patch`, 28 changed lines): `MPI_Isend` and an `MPI_Waitall` after the receives in
`Zoltan_Comm_Exchange_Sizes`, `MPI_Sendrecv` for the four head-to-head exchanges.

**Confirmation** (`eager.sh`, untraced, 15:02-15:19 +08, [eager-openmpi.csv](eager-openmpi.csv)):
`zdrive` on six inputs whose traces have an observed cycle (Z2: `ch_drake` `rcb`, `ch_degenerate`
`rcb-1D`, `ch_ewgt` `adaptive-partless-v3` with ParMETIS, `hg_simple` `phg`; Z3: `ch_bug` `rcb-ts`;
Z4: `ch_bug` `rcb-partlocal3-ts`) and on one without (`ch_bug` `rcb`), at the test's process
count, 5 runs per cell, with Open MPI's eager limit forced down to 0 payload bytes (TCP on the
loopback, `btl_tcp_eager_limit` 56, the least Open MPI accepts) and at the defaults, plain and
fixed. Plain at the forced limit: 30 of 30 runs of the six inputs hang (each stopped after 30 s),
and 5 of 5 of the input without a cycle pass; at the defaults 35 of 35 pass. Fixed: 70 of 70
pass, at the forced limit and at the defaults.

Whether the fix changes an answer (`same_answers.sh`, [same-answers-openmpi.csv](same-answers-openmpi.csv)):
on 137 inputs of `ch_drake`, `ch_bug`, `ch_degenerate` and `hg_simple` (the `Zoltan` package), the
harness gives the plain and the fixed build the same verdict for every input (58 pass, 79 fail
their comparison with the stored answers, as in the scan), and every partition file of the two
builds is identical byte for byte.

A report is drafted (with the hunt's notes, outside this repository), not sent.

## What the tool did here

Z2 to Z4 came from the scan's observed class, as StarPU's `large_set` did: the analysis judged the
observed run itself and found that it needs buffering, in 258 of 293 calls, with the threshold;
the reading only located the sends. No alternative was needed. Z1's 233 823 alternatives are
the same kind of order-free steal as AMReX's and DOLFINx's. The scan was cut by time and disk to
nine of 25 directories, and ran without the single-path explorer.

## Files

`build.sh` (Zoltan and `zdrive`, `VARIANT=fix PATCH=fix-buffering.patch` for the fix), `mpiexec`
(the traced launcher the harness calls), `scan.sh` (the harness per directory and package, and the
analyses), `scan_csv.py` and `cycles.py` (the tables), `eager.sh` (untraced runs at a forced eager
limit), `same_answers.sh` (the harness with both builds), `fix-buffering.patch`, and the tables named
above.
