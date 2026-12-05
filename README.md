<h1 align="center">Stretto</h1>

<p align="center"><b>Predict MPI message races from one run.</b></p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-1F5FA8"></a>
  <img alt="MPI: Open MPI 4.1, MPICH 4.2" src="https://img.shields.io/badge/MPI-Open%20MPI%204.1%20%7C%20MPICH%204.2-14213D">
  <img alt="Python 3.10+, no dependencies" src="https://img.shields.io/badge/python-3.10%2B%2C%20stdlib%20only-14213D">
  <img alt="Status: research prototype" src="https://img.shields.io/badge/status-research%20prototype-E8873A">
</p>

<p align="center"><img src="docs/figures/two-runs.svg" width="860" alt="One program, two runs: run A finishes, run B, which Stretto predicts from run A, hangs"></p>

Stretto records one run of an MPI program and works out which other matchings of messages to
wildcard receives the same program could have had. It proves which of them are realisable,
says what each would cause (a deadlock, a lost message, a hang that depends on how much MPI
buffers, other data), and confirms its predictions by rerunning the program with the
predicted matches forced.

In a fugue, a *stretto* is the passage where a voice enters before the previous one has
finished, so the entries overlap; messages that overlap and race for one receive are what the
tool is about.

## Why

A receive from `MPI_ANY_SOURCE` takes whichever matching message arrives first, so one program
can match its messages differently from run to run. Most orders are harmless. Some deadlock,
leave a message unreceived, or compute another result, and they may show once in a thousand
runs, on another machine, or only with another MPI library. Testing samples one order per run;
a runtime checker such as MUST judges the run it watches. Stretto asks what the run it watched
says about the runs it did not see.

## How it works

<p align="center"><img src="docs/figures/pipeline.svg" width="860" alt="Pipeline: trace, observed run, alternatives, check, consequence and replay"></p>

1. **Trace.** A PMPI library loaded with `LD_PRELOAD` writes one JSON record per MPI call and
   rank: sends, receives, probes, completions, collectives and the sender each receive got.
   No recompilation.
2. **Observed run.** The analysis rebuilds which send each receive took and the order MPI's
   matching rules (non-overtaking, completion, collectives) forced on the run.
3. **Alternatives.** For every wildcard receive or probe, every other send it could have taken.
   The *horizon* is the part of the run that the trace still determines after that one change.
4. **Check.** An alternative is kept only if a constraint graph over matches and the program
   order inside the horizon stays acyclic. The check is sound (an accepted alternative is
   realisable for every program consistent with the trace), takes polynomial time, and is
   repeated per buffering limit, since a send that blocks at 4 KB may not block at 64 KB.
5. **Consequence and replay.** Each accepted alternative is classified, and confirmed by a
   rerun that pins every wildcard receive of its horizon (`replay/`), with a control rerun that
   pins the observed matches; a confirmation needs every pin matched and the control to finish.
   A pin turns a wildcard receive into a receive from one rank, which is another program, so
   the rerun runs under the tracer, and its own trace must also be a run of the program without
   the pins, up to where it ended.

The theory (soundness, monotonicity in the buffering limit, completeness relative to the
horizon, cost) is in [`docs/model.md`](docs/model.md).

## Results

<!-- results:begin -->
<!-- Written by experiments/tables.py from experiments/results/; do not edit by hand. -->

**Labelled benchmarks.** The uniform campaign's suites (`experiments/protocol/RULE.md`): 10 passes
of one run per program for each tool, or up to 30 runs per program for the testing tools, against
MUST 1.11.2 (a runtime checker that judges the run it sees), random delays and NINJA's noise.

<p align="center"><img src="docs/figures/f1.svg" width="760" alt="F1 on MBI and MPI-BugBench"></p>

| corpus | programs | Stretto, one run | false reports | with L2 | MUST 1.11.2, one run | random delays, up to 30 runs |
|---|---:|---:|---:|---:|---:|---:|
| MBI (message races, probes, buffering) | 115 | **0.97** | 0 | **1.00** | 0.84 | 0.90 |
| MPI-BugBench level 2 | 388 | **0.95** | 0 | | 0.94 | 0.84 |

On MBI Stretto finds 61 of the 65 labelled errors in every
pass, and 65 with L2 by re-execution, with no false report; MUST finds
48 to 56 per pass with 6 false reports. Its
lead over a run of delays and over MUST is significant; over delays with 30 runs per program it is
12 errors against 4 (p = 0.077),
not significant.
MBI's own scripts run the exhaustive verifiers on the same programs: ISP 0.3.1 finds 62 with 5 false reports (F1 0.94), and F1 1.00 on the 97 programs without MPI_Bsend or persistent requests, which its wrappers lose; MPI-SV finds 34 with 12 (F1 0.61); CIVL 1.21, which has no MPI_Isend, MPI_Irecv or MPI_Wait, can judge 13 of them. The earlier campaigns' details follow.

Every MBI error that stress testing never exposes (12 programs, the
buffering-dependent deadlocks) is predicted from a run that finished. With Open MPI's eager limit
forced down so that it buffers no payload byte, the same stress runs hang
8 of them, those that send to another rank, and fail
no correct program
(F1 0.97); the other
4 send to their own rank, which Open MPI buffers at any limit.
Testing finds them once one suspects that buffering matters; Stretto finds them from one run at
the default setting and reports the threshold. The MPI-BugBench misses
are programs that touch a buffer while a nonblocking call still uses it, which no MPI call
records. The buffer guard (`STRETTO_GUARD=1`) watches those buffers in the run itself and finds
20 of the 20 under Open MPI and 22 of
22 under MPICH, with no new false positive.

**One run is one schedule.** Run 10 times, MBI's racing programs fail in some runs
and finish cleanly in others: the run itself shows 32 of the
65 labelled errors every time, 17 only sometimes and
16 never. Stretto reports 61 of them in every run (F1
0.98–0.99, no false positive in any run): of the
233 runs of an erroneous program that showed nothing, it predicts the error
from 216. The other 17 are runs of
4 programs whose error is a check of the received value, which the
value level (L2) decides.

**Reads.** A program reads the result of a receive later, if at all. A static analysis of the
C sources (clang, [`docs/firstread.md`](docs/firstread.md)) bounds where; a deadlock or lost
message the single-path explorer finds then occurs in an execution of every program consistent
with the trace, if its witness execution issues nothing past those bounds. On MBI, 11
erroneous programs (10 with a clean run) get such a consequence; F1 counting
only what needs no single-path assumption rises from 0.00 to
0.29, with 0 new false positives. The 4
value checks still need L2. Against the explorer with read bounds, 0 of
1 736 judged alternatives are unsound.

**A real bug.** HYPRE 2.10.1's ParaSails preconditioner reuses one tag for two exchanges behind
a wildcard probe; a probe can take a request of the next exchange, and the solver hangs. A
message race in HYPRE 2.10.1 hung a production code intermittently for 18 months, and
diagnosing it took 291 jobs and 10,392 compute-node hours (the NINJA noise-injection paper,
PPoPP 2017); HYPRE's changelog for 2.11.0 places the fix in ParaSails. NINJA, the noise injector of that paper, hangs it in 25 of 40 runs at 8 processes (its application-centric mode) and in 12 of 40 with random noise, and never on the fix.

<p align="center"><img src="docs/figures/hypre.svg" width="760" alt="HYPRE ParaSails results"></p>

**A new bug in a current release.** HYPRE 3.2.0's ParaSails, like its master branch, sends the
row requests of every level of its sparsity pattern with one tag and takes them with a wildcard
probe. Nothing collective separates one level's probes from the next level's requests, so with
two or more levels a probe can take the next level's request and the setup hangs: the race above,
which the 2.11.0 fix left in place across levels. Every one of 40 clean two-level runs of
hypre's `ex5` and of PETSc 3.26.0's unmodified KSP tutorial `ex2` (`-pc_type hypre -pc_hypre_type
parasails -pc_hypre_parasails_nlevels 2 -pc_hypre_parasails_thresh 0.01`) predicts it, and none at
one level. Forced, all 160 such alternatives hang with every pin matched, each a run of
the program, and every control finishes. The race needs only the neighbour's 1 340-byte reply
buffered (920 bytes in `ex5`), below Open MPI's default eager limit of 4 040 bytes. None of
320 plain and delayed two-level runs hang: a delay before a call cannot hold back a
request already sent. NINJA, which delays sends in transit, hangs `ex5` in 55 of
240 runs. Giving even levels' requests a tag of their own removes every cross
alternative. Along the way: PETSc passes `-pc_hypre_parasails_nlevels` to HYPRE only when
`-pc_hypre_parasails_thresh` is given too.

<p align="center"><img src="docs/figures/hypre32.svg" width="760" alt="HYPRE 3.2.0 ParaSails results"></p>

**A second documented bug.** NPB MG 2.4.1 receives every halo exchange from `MPI_ANY_SOURCE`
with a tag that does not depend on the grid level; its changelog says this "could cause MPI_Wait
return a message meant for the wrong k", fixed in 3.2.1. From one clean run Stretto predicts
receives that take a message of another exchange. Forced, 384 of
480 replays compute another residual; 15 of them fail 2.4.1's own
check, an absolute error of 1e-8, and 384 fail the relative check of later
versions. Testing changes the residual in 6 of 80 runs, and
nothing in those runs reports it.

<p align="center"><img src="docs/figures/npbmg.svg" width="760" alt="NPB MG results"></p>

**A third documented bug.** deal.II 9.3.0-rc1's `RemotePointEvaluation` takes each call's
messages with a wildcard probe under one tag, and nothing separates two calls on one cached
object, so a probe can take a message of the next call; upstream fixed it before 9.3.0 ("fix
race condition if called multiple times"). Every one of 19 clean runs of
deal.II's own test predicts it (of 20 traced runs; in the other, the traced run itself
took the next call's message). Forced, all 1 440 replays finish with status 0 and
1 439 print wrong values, all 1 368 of those from clean runs among them, in
the two calls the code predicts; the fix has no such alternative.
Here testing finds the race too: 42 of 50 runs
with random delays print wrong values, 0 of 50
plain runs.

<p align="center"><img src="docs/figures/dealii.svg" width="760" alt="deal.II results"></p>

**Five documented bugs from projects' histories.** Each was fixed and described by its project;
each case builds the version with the bug and its fix and runs a driver that reaches the code
(the project's own unit test or input where there is one). Stress testing is untraced runs,
plain and with random delays.

| bug | clean traced runs that predict it | forced, the predicted execution | controls | stress testing | the fix |
|---|---:|---|---:|---:|---|
| Cabana `createFromImports`, a round-1 wildcard receive takes a round-2 id (PR #835) | 15 of 15 (deadlock, L1+SP) | 160 of 160 replays hang | 160 of 160 finish | 71 of 320 runs hang (4 of 160 plain) | no finding in 15 runs |
| stempy 3.3.5 `gatherEvents`, the map receive takes another worker's size (issue #292) | 30 of 30 (L1) | 360 of 360 replays fail, cereal throws | 360 of 360 correct | 43 of 160 runs fail (0 of 80 plain) | no alternative in 30 runs |
| MFEM 3.3.2 `GroupTopology::Create`, a receive takes the next mesh's row (c52c6243b) | 21 of 24 (L1) | 117 of 120 replays fail (38 of 38 at 4 ranks) | 105 of 120 correct (38 of 38) | 85 of 160 runs fail (37 of 80 plain) | no cross alternative in 40 runs |
| deal.II `ConsensusAlgorithm_NBX` (2019), a probe of one call takes the next call's request (issue #8929) | 20 of 20 (L1, a flag flip) | 1 360 of 1 360 replays print wrong answers | 914 of 1 360 correct; the others inconclusive | 2 of 160 runs fail (1 of 80 plain) | no cross alternative in 20 runs |
| LAMMPS `Irregular::create_atom`, blocking count sends before the receives (411c069b) | 40 of 40 (deadlock below 4 bytes) | 20 of 20 runs hang just below the bound | 20 of 20 finish at it | 0 of 80 plain and 0 of 80 delayed runs hang; 80 of 80 with the eager limit forced down | no finding in 40 runs |

**Two new bugs in current code.** SuperLU_DIST 9.3.1's default 3D solve receives with
`MPI_ANY_SOURCE` and `MPI_ANY_TAG` in its L-solve and its U-solve loop, with the barrier between
them commented out: on a reducible matrix the L-solve loop can take a U-solve message and drop
it. Quantum ESPRESSO's `elph_prt` (PHonon, develop and 7.6) receives the two spins' data from
any source with tags that do not depend on the spin, so with LSDA and three or more pools a
spin's receives can take the other spin's messages. Neither is reported upstream yet; each case
builds the code with the bug and with the proposed fix (`experiments/superlu3d/`,
`experiments/qeelph/`).

| bug | clean traced runs that predict it | forced, the predicted execution | controls | stress testing | the fix |
|---|---:|---|---:|---:|---|
| SuperLU_DIST 9f7c819 `pdgstrs3d_newsolve`, the L-solve takes a U-solve message (4 reducible matrices, Open MPI and MPICH) | 78 of 78 (L1); 0 of 20 on the connected g20 | 76 of 80 sampled replays hang, 4 return a wrong x | 77 of 80 correct | 228 of 640 runs fail (7 of 320 plain) | no cross alternative in 100 runs; 0 of 800 runs fail |
| Quantum ESPRESSO 615e40c `elph_prt`, one spin's receives take the other spin's data (Ni, LSDA, `-nk 3`) | 6 of 6 (L1) | 18 of 18 replays print a wrong table, each other than its control's | 18 of 18 finish, 12 correct (a control pins only the horizon) | 40 of 80 runs print a wrong table (14 of 40 plain) | no cross alternative in 10 runs; 0 of 80 runs wrong |

**Soundness in practice.** Against an exhaustive explorer, 0 of
868 judged alternatives are unsound. Replays on MBI: 60
confirmed, 14 inconclusive (the control itself hung),
0 contradicted. Random samples of 30 alternatives on AMG
and on Nekbone: every replay matched its pins and finished, and so did every control.
A pin makes a wildcard receive a receive from one rank, which is another program, so the
replays behind these results (every MBI replay, samples of the application campaigns) were run
again under the tracer and each one's own trace judged as a run of the program without the
pins: 382 of 382 are, and 341 of the 341 confirmations among them
stand when a confirmation needs that too.

**Cost.** Tracing slows NPB by 1.01–1.14× (its own timers). Analysis: lu.A on 16
processes (3.05 M events) in 76 s, AMG in 7.6 s, Nekbone
(10.3 M records) in 36 min and 20 GB.

**Scale.** From 16 to 64 processes, in a container of 12 hardware threads that the
larger counts oversubscribe (so these runs measure the analysis, not the programs), the analysis
of AMG grows from 27 s and 1.0 GB to 365 s and 9.6 GB, about linear in its records
(0.32 M to 2.98 M) plus its probe alternatives (16 934 to 501 881): each alternative
takes 1.6 ms at 16 processes and 0.7 ms at 64 (69 µs per record plus 0.32 ms per alternative fits each trace within 3%). HYPRE's
analysis grows from 1 to 21 s; LU's, with no wildcards, 6.6-fold with its
4.7-fold trace. All 60 sampled replays matched their pins and all but two finished: each of those left takes a request probe of HYPRE's ParaSails, the race above; every control finished.

**Across nodes.** On two nodes of a cluster, up to 256 ranks, 135 of 139 sampled replays
matched their pins and 138 finished, as did 138 controls. With NPB MG's ranks spread over
four nodes, 1 of 5 plain runs showed its bug, every traced run predicted it, and
9 of 10 replays confirmed it. MG's analysis took 12 470 s at 64 ranks and did not end
within 36 h at 256: each of its receives is a nonblocking wildcard, which the generic check judged
at every threshold. Since 1 Dec it takes 141 s at 64 ranks, 844 s at 128 and
5 908 s (13.7 GB) at 256 on the same nodes, with the same findings at 64 and 128, and 45 s at 64 on one
host (`experiments/RUNBOOK.md`); every sampled replay at 128 and 256 matched its pins, as did its control. AMG's took 7 423 s at 128 ranks. 12 of 250 runs did not finish, all at 128 or 256 ranks.

The campaign on 2 or 3 nodes, every tool: 23 of 515 cells and 1 of 30 replay rows differ from one
machine's after Holm's correction (43 cells, in which the tool failed in most runs on either machine, are not
tested), and no fixed version reveals anything. Stretto's traced runs predicted 1 101 of 1 283 bug
runs there against 1 380 of 1 560, no cell differing, and the random delays none either. The
difference is the nodes themselves: uninstrumented runs revealed 416 of 1 284 bug runs there against
123 of 1 560 on one machine, higher in 11 cells (stempy, MFEM and Cabana, documented bugs users hit, and
SuperLU_DIST's new 3D-solve race in 14 to 38 of 40 runs, all in configurations chosen to trigger them), and NINJA's random noise 534 of 1 120 against
372, higher in Cabana's cells, where the plain runs did not rise, and in stempy's, where they did. The one replay row lower on the nodes is SuperLU_DIST's
blk8x10 under MPICH, whose controls hang there as its plain runs do ([docs/results.md](docs/results.md), E12b).

Full tables: [`docs/results.md`](docs/results.md). Every bug found, latent bugs, sites shown safe and
the tool's own defects: [`docs/findings.md`](docs/findings.md).
<!-- results:end -->

### MBI's value checks without hand-written twins

The MBI errors that one traced run can miss are the four `MessageRace_{Recv,Irecv}_{Send,Isend}_nok`
programs: rank 0 aborts unless the last message it received carries the value 3. L1 flags the
racing receive (1f), but the abort depends on the value. The L2 twins of the E7 table encode that
check by hand, knowing the labels, so the headline numbers above do not count them. Two ways
need no twin. Both were measured on 2 Nov 2026 on the experiment machine, in the experiment image
(Open MPI 4.1.6, 6 hardware threads):

- **Automatic L2 by re-execution** ([`docs/l2-auto.md`](docs/l2-auto.md)). The whole corpus was traced
  11 times with payloads, and each run was analysed with every rank re-executable.
  It found **65 of 65** labelled errors in each of the 11 runs, with **0 false alarms on the 50
  correct programs** in every run. Without L2, the same runs score 61 to 64 (63.27 on average).
  The four value-check programs get the L2 abort in 44 of 44 runs. No correct program gets any
  L2 claim. The cost per pass is 760 re-executions and 212 s of analysis, summed over the
  programs (3.7 s per value-check program).
- **L1 plus forced replay.** Each L1 alternative of the 3 programs that the corpus run misses
  was replayed 5 times with its horizon pins, next to a control. **3 of 3** are shown: in each,
  the alternative where rank 0's second receive takes rank 3's message aborts in 5 of 5 replays,
  every pin matched, while 5 of 5 controls finish. This claim differs from L2's: it is an L1
  prediction whose consequence a replay shows.

```bash
# in the experiment container, with tracer/, rerun/ and replay/ built for Open MPI and the environment
# of experiments/run_remaining.sh (PYTHONPATH=analysis, Open MPI oversubscribed and unbound)
for k in $(seq 1 11); do
  python3 experiments/mbi/run_mbi.py --corpus mbi --rerun --jobs 3 --timeout 60 --max-states 30000 \
      --sp-max-events 600 --out experiments/results/l2auto/mbi-$k.csv --work experiments/results/l2auto/mbi-$k
done
python3 experiments/mbi/l2_summary.py          # experiments/results/l2auto/summary.csv
for p in MessageRace_Irecv_Isend_nok MessageRace_Irecv_Send_nok MessageRace_Recv_Send_nok; do
  d=experiments/results/l2auto/mbi-1/$p
  python3 experiments/replay_sample.py --out experiments/results/l2auto/replay-$p.csv --sample 1000 --cls 1f \
      --repeat 5 --timeout 60 --grep MBI_MSG_RACE $d/trace 4 $d/main      # pass 1's traces: all 3 runs finished
done
```

## Quick start

On Ubuntu 24.04 (or in the experiment image, `experiments/container/Dockerfile`):

```bash
sudo apt install openmpi-bin libopenmpi-dev mpich libmpich-dev python3   # system toolchain only
make -C tracer && make -C replay                                         # libstretto-trace.so, libstretto-pin.so
scripts/run_idiom.sh 04                                                  # trace and analyse one small program
```

Idiom 04 is the program of the picture above. Its recorded run finishes, and the report
predicts the deadlock:

```bash
PYTHONPATH=analysis python3 -m stretto analyze -v traces/openmpi/04_orphan_send
PYTHONPATH=analysis python3 -m stretto confirm traces/openmpi/04_orphan_send idioms/04_orphan_send/bin/openmpi/main
```

Your own program: run it once under the tracer, then analyse the trace.

```bash
mpirun -np 4 -x LD_PRELOAD=$PWD/tracer/bin/openmpi/libstretto-trace.so -x STRETTO_TRACE_DIR=traces/mine ./a.out
PYTHONPATH=analysis python3 -m stretto analyze -v traces/mine
PYTHONPATH=analysis python3 -m stretto sites traces/mine          # findings grouped by call site
```

Fortran codes are traced through the MPICH wrappers (`MPI=mpich`): Open MPI's Fortran bindings
call `PMPI_*` directly and bypass the tracer.

### Exit status and output

`stretto analyze` exits with 0 when it reports no finding of an error class, 1 when it reports
one, 2 when the trace (or a `--reads` map) cannot be loaded or a usage error stops it, and 3 on
an internal error, with its traceback. A 0 says that no error was found, not that none can
occur: the report is *degraded* when the analysis could not do all of its work, and the first
line of the text report, `status: complete` or `status: degraded: ...`, says so, as does the
JSON. The reasons:

| reason | what was not done |
|---|---|
| `missing-ranks` | a rank left no trace file: its messages and collectives are missing |
| `tracer-overflow` | a table of the tracer filled up: later records of its kind may be incomplete |
| `unmatched-completions` | a receive completed from a send the trace does not have (an untraced caller, such as Fortran under Open MPI) |
| `guard-off` | the buffer guard was asked for and off (MPI_THREAD_MULTIPLE) |
| `threads` | several threads called MPI and the tracer did not follow them (`STRETTO_THREADS=0`, or a trace older than format 3): no alternative is predicted. Followed threads are analysed at L1, and at L1+L where two critical sections that contain MPI calls may run in the other order ([docs/threads.md](docs/threads.md) §13) |
| `threads-tasks`, `threads-unordered`, `threads-handoff`, `threads-cancel` | a followed thread called MPI inside an OpenMP task the tracer does not follow (a `taskloop`'s, or after a detached task was created; other explicit tasks are threads of their own since 30 Oct 2026), issued a call whose posting the tracer does not order or completed another thread's request, or a receive was withdrawn by a successful cancel: observed findings only |
| `unmodelled` | a call outside the modelled fragment (one-sided, persistent collectives, ...): no alternative is predicted |
| `ready-send` | the run issued a ready send before its receive: no alternative is predicted |
| `explorer-skipped` | the trace has more events than `--sp-max-events`: no L1+SP consequence was looked for |
| `explorer-incomplete` | an exploration of the single-path explorer hit its state cap or failed |
| `unconfirmed-rejections` | above 200 000 records the fast check's rejections are not confirmed by the generic check |

`--json` writes `{"schema": 2, "analysis_commit", "status", "degraded": [{"reason", "detail"}],
"summary", "notes", "findings", "infeasible"}`. Each finding carries an `id`, its class and a hash
of what it is about (the changed receive, send or probe, its level, certainty and error), which
stays when the wording of its title changes. `stretto confirm` exits 0, or 2 when the replay
library is missing or does not load.

`-x STRETTO_GUARD=1` adds the buffer guard (class 3-local): between MPI calls the tracer
write-protects the pages of buffers that pending nonblocking operations own and records the
first access the program makes to them, checks each send buffer's checksum at its completion,
and checks every call's buffers against the pending ones. Stack buffers are checked by the
checksum only, and reads only on pages that lie wholly inside a point-to-point receive buffer
(`tracer/mpitrace.c`, "buffer guard", has the rules). Each 3-local finding says at which eager
thresholds the touch changes data: a write to a pending send buffer only below the message's size,
where the library reads the buffer after the match, a touch of a pending receive buffer at any
([`docs/model.md`](docs/model.md) §7). `-x STRETTO_SUMS=1` records a checksum of each message at
its send and at its receive, which shows a changed message in a run; `-x STRETTO_BUFS=1` records
the address range of every point-to-point buffer, from which the analysis predicts buffer races
between threads and tasks (class 3-race).

### Replay and pins

`STRETTO_PIN="rank:idx:src[:tag],..."` pins the idx-th wildcard receive of a rank to a source;
`STRETTO_PIN_PROBE` does the same for wildcard probes (source -1: an Iprobe that found a message
returns false once), and `STRETTO_PIN=@file` reads a list too long for one environment string.
`STRETTO_PIN_FLIP="rank:key:src[:tag]@comm:tag:site:found"` forces a poll that failed in the trace,
named by its key (the rank's calls before it that are not failed polls), to wait for the message
of src and return it (-2: a test waits for its
request; -1, the control: returns false). `STRETTO_SEND_DELAY_MS="rank:ms,..."` and
`STRETTO_RECV_DELAY_MS` add delays, which the stress-testing baseline uses. The pins `stretto
confirm` writes also carry the traced operation's identity, `rank:idx:src[:tag]@comm:tag:site`
(its communicator's creation ordinal on the rank, its tag argument, its call site): a replay that
diverged before a pin would otherwise pin another operation and report it matched. The replay
library ends such a run with exit code 86, and the replay is inconclusive (`replay/pin.h`). A
probe pin's identity has a fourth field, the probe's ordinal among the rank's wildcard probes of
its communicator and tag that found a message, by which the library pins it: two polling loops
of other tags at one call site find their messages in another order in a replay.

Of class 1a only a truncation is confirmable: the receive fails with `MPI_ERR_TRUNCATE`, inside
the call, so its pin shows as applied (and, under the tracer, the receive as pending where the
run stopped) rather than matched. A type signature mismatch and a ready send with no posted
receive are erroneous, but neither Open MPI nor MPICH reports them, so a replay cannot confirm
them and their verdict is `n/a`.

```bash
scripts/replay_idiom.sh 04 0:0:2      # pin rank 0's first wildcard receive to rank 2: the predicted run
```

## Reproducing the evaluation

[`artifact/README.md`](artifact/README.md) maps each research question of the paper to one
target of `artifact/reproduce.sh`, which reruns it in a pinned image and checks the paper's
claims against the new numbers:

```bash
artifact/reproduce.sh image kick tables      # 30 minutes: image, unit tests, numbers from the committed tables
artifact/reproduce.sh inputs rq1 rq3          # for example
```

`experiments/tables.py` regenerates [`docs/results.md`](docs/results.md), the paper's numbers and
the results section of this README from the tables in `experiments/results/`; every row of
those tables names the code commit that produced it. [`experiments/RUNBOOK.md`](experiments/RUNBOOK.md)
describes how the runs were made.

### The fast check's acceptances, confirmed by the generic check

The theorems are proved for the generic check. Steals at blocking receives, probe alternatives
and completion-order alternatives are decided by the fast check, which the report confirms with
the generic check only on traces of up to 1 000 records; of the uniform campaign's application
traces only stempy's and Cabana's are that small. [`experiments/generic_recheck.py`](experiments/generic_recheck.py) analyses
each kept trace of the campaign's counted Stretto rows as the campaign did, with the generic
check judging every acceptance of the fast check (`analyze(cross_check=True)`, recorded by
`report.CrossCheckStats`), and with `--rejections` every rejection too. Results:
[`experiments/results/generic_recheck/`](experiments/results/generic_recheck/), one row per
subject and version (`acceptances.csv`, `rejections.csv`, `bug-only.csv`) and per trace
(`*-traces.csv`).

On the 1 360 traces of the bugs' versions (1 Dec 2026, apollo, a cap of 2 h per trace), the
generic check confirms all 206 646 items the fast check accepted on the 1 280 traces it
finished, each with the same horizon, in 414 139 checks and 54 422 s; none disagrees, and every
report and classifier count equals the campaign row's. On the fixes' 1 120 traces (Cabana's
and `mhd3200b`'s left out) it confirms all 200 532. The fast check rejected 1 159 items on the
1 132 bug traces judged with `--rejections` (all but 148 of Cabana's): the generic check accepts
none of them.

| bug | traces | accepted | confirmed | disagreeing | generic check |
|---|---:|---:|---:|---:|---:|
| HYPRE 2.10.1 | 80 | 10 889 | 10 889 | 0 | 293 s |
| HYPRE 3.2.0 | 80 | 7 017 | 7 017 | 0 | 251 s |
| PETSc on HYPRE 3.2.0 | 80 | 7 668 | 7 668 | 0 | 380 s |
| deal.II 9.3.0-rc1 | 40 | 23 279 | 23 279 | 0 | 2 406 s |
| deal.II NBX (8929) | 80 | 38 161 | 38 161 | 0 | 14 082 s |
| SuperLU_DIST | 320 | 102 693 | 102 693 | 0 | 36 494 s |
| MFEM 3.3.2 | 80 | 7 681 | 7 681 | 0 | 57 s |
| LAMMPS | 160 | 7 200 | 7 200 | 0 | 232 s |
| stempy | 80 | 1 920 | 1 920 | 0 | 2 s |
| Quantum ESPRESSO | 40 | 138 | 138 | 0 | 224 s |
| NPB MG, Cabana | 80, 160 | 0 | | | |

The fast check decides none of NPB MG's and Cabana's alternatives: the report judges them with
the generic check already. SuperLU_DIST's 80 `mhd3200b` traces (82 000 records) do not finish
within the cap. On 8 of them, 4 per MPI library, the generic check confirmed 1 814 to 1 991
acceptances each before it, none disagreeing, at about 1.9 s a check; all of them would take 4
to 7 h a trace. With `--bug-only` it confirms, on all 80, the 81 steals the classifier counts as
the bug (the fast check accepts each, the generic check with the same horizon).

## What Stretto reports

| class | meaning | level |
|---|---|---|
| 1a | alternative message does not fit the receive (count/type) | L1, trace only |
| 1b | alternative message is from another logical channel (tag) | L1, trace only |
| 1c | a send is left unmatched | L1+SP (single-path assumption), or L1 with read bounds |
| 1c | a send was never received in the observed run | observed |
| 1d | deadlock under the alternative | L1+SP, or L1 when contained in the horizon or with read bounds |
| 1e | the twin's continuation diverges from the trace, or the twin aborts on the program's own check | L2 (twin: hand-written, or the program re-executed) |
| 1f | same shape as observed; benign unless the continuation depends on it | L1 |
| 2-buffering | the observed run itself deadlocks below an eager threshold | observed |
| waitany-order | another request could have completed first | L1 |
| probe-alt | a wildcard probe could have observed another message | L1 |
| probe-flip | an Iprobe or Improbe that returned false could have returned true with a message | L1 |
| probe-unflip | an Iprobe or Improbe that returned true could have returned false | L1 |
| test-flip | an MPI_Test or MPI_Request_get_status that returned false could have found its receive complete | L1 |
| 2-collective | ranks disagree on a collective (name or participation) | observed |
| 2-blocked | the run ended with a rank blocked in a call or spinning in a polling loop | observed |
| 2-ready | the run issued a ready-mode send before the receive that takes it was posted (alternatives are then not predicted) | observed |
| abort | a rank stopped before MPI_Finalize outside any MPI call, or called MPI_Abort | observed |
| 2-lock-order | a thread blocks in MPI inside a critical section that another thread must enter before it can send what the first waits for | L1+L (threads: premise P-T8, docs/threads.md §13) |
| 3-local | the program touched a buffer that a pending nonblocking operation owns, or two pending operations own overlapping bytes (buffer guard, `STRETTO_GUARD=1`); with the thresholds at which the data changes | observed |
| 3-race | two operations of a process on shared buffer bytes, one a receive, that no happens-before orders (`STRETTO_BUFS=1`), with the thresholds at which the data can change | L1 |

L1 findings hold for every program consistent with the trace. "L1+L" findings (several threads)
also assume that the state a thread's calls depend on is not exchanged between critical sections
that contain MPI calls (premise P-T8). "L1+SP" findings also assume the
recorded call sequence does not change after the alternative, which fails on code whose control
flow depends on received data (idioms 01 and 06 show it); level L2 checks such code against a
skeleton of its data dependence. The skeleton is written by hand, or it is the program itself: a
trace made with `STRETTO_PAYLOAD=<bytes>` and `stretto analyze --rerun ./a.out` rerun each rank
whose results change alone under a shim that serves it the recorded messages
([`docs/l2-auto.md`](docs/l2-auto.md)).

Code that never reads what a receive returned needs no skeleton. `python3 -m stretto.firstread
-o reads.json prog.c` finds, from the C sources and clang 18's IR, which MPI calls a program can
only make before it reads a receive's buffer, status, flag or index; with `stretto analyze
--reads reads.json`, the horizon keeps those calls after a changed receive, and a deadlock or
lost message whose single-path witness stays within them is an L1 finding
([`docs/firstread.md`](docs/firstread.md)).

## Repository

| path | what |
|---|---|
| [`tracer/`](tracer/) | the PMPI tracer, `libstretto-trace.so` |
| [`analysis/`](analysis/) | the Python package `stretto` (standard library only) and its tests |
| [`replay/`](replay/) | the pin library, `libstretto-pin.so`: forced sources, delays |
| [`rerun/`](rerun/) | the re-execution shim, `libstretto-rerun.so`: one rank runs alone on given results (level L2) |
| [`idioms/`](idioms/) | fifteen small MPI programs, each with the prediction it should give |
| [`experiments/`](experiments/) | the corpus harness (MBI, MPI-BugBench), the applications, the image, the results |
| [`artifact/`](artifact/) | one reproduction target per research question, and the claims check |
| [`docs/`](docs/) | the model, the first-read bounds, the results, the feasibility gate, the proposal |
| [`scripts/`](scripts/), [`study/`](study/) | idiom scripts; the survey of wildcard sites in proxy applications |

Third-party inputs (MBI, MPI-BugBench, NPB, AMG, Nekbone, HYPRE, MUST's image) are fetched at
pinned versions by `third_party/fetch.sh` and the application scripts, and are not part of the
repository.

## Status

A research prototype; the paper is in preparation. The project was called Rematch until
21 Oct 2026, and results committed before then use that name.

## License

MIT; see [`LICENSE`](LICENSE).
