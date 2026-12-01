# AMReX: MPI and OpenMP, its whole CTest suite

A blind scan of the fourth hunt (1 Dec 2026), like those of Athena++ and StarPU
([experiments/athena](../athena/README.md), [experiments/starpu](../starpu/README.md)): the shipped
tests are traced and analysed first, the findings committed (the pre-registration), and only
then is the communication code read at the reported sites. The reason to look here (a scouting
`grep`, unverified before the scan): AMReX posts receives from `MPI_ANY_SOURCE` in its particle
redistribution and its I/O (`AMReX_ParticleCommunication.cpp`, `AMReX_NFiles.cpp`,
`AMReX_VisMF.cpp`, `AMReX_AsyncOut.cpp`, `AMReX_ParallelDescriptor.cpp`) and probes with
`MPI_Iprobe`, under MPI with OpenMP, and it ships 159 CTest tests.

AMReX development 1dfb2b7 (25 Nov 2026), 3D, MPI and OpenMP, particles, embedded boundaries,
linear solvers, FFT (FFTW) and the Fortran interfaces, `AMReX_MPI_THREAD_MULTIPLE` off (the
default), a shared library with line tables (`-O2 -g1`), gcc 13, Open MPI 4.1.6 (`build.sh`, the
image of `Dockerfile`, 743 build steps with 8 jobs), MACHINE=a-p13, CPUs 0-7,40-47. What was read
before the pre-registration: `Tools/CMake/AMReXOptions.cmake` (options), `Tests/CMakeLists.txt`
(how a test is registered and launched: one rank with 2 OpenMP threads in an MPI+OpenMP build, 2
ranks in an MPI-only build), the test names and commands (`ctest --show-only=json-v1`), the names
of the source files that call wildcard receives or probes (the `grep` above), and the function
names and line numbers that `stretto sites` prints.

## Blind scan (pre-registration)

Recorded before any of AMReX's communication code was read (`Src/Base/AMReX_ParallelDescriptor*`,
`AMReX_FabArray*`, `AMReX_NFiles*`, `AMReX_VisMF*`, `Src/Particle`, `Src/AmrCore`); what was read
is listed above.

**What ran.** `scan.sh` (`RUNS=3 NPS="2 4"`), 1 Dec 12:06-14:42 +08, MACHINE=a-p13, CPUs
0-7,40-47, Open MPI 4.1.6: every test of the suite (159, as `ctest --show-only=json-v1` lists
them, each with its own arguments and input files) at 2 and 4 ranks of 2 OpenMP threads, 3
traced runs each: 954 runs. Each trace analysed at L1 (`stretto analyze --json`, with
`--no-order`; the first 354 analyses with the single-path explorer, the rest with `--no-sp`
after it took more than 10 minutes on some 4-rank traces) and its sites named (`stretto sites`;
a site the run's own naming missed is named from another run of the same object). Tables:
[scan-openmpi-runs.csv](scan-openmpi-runs.csv) (one row per run: exit status, trace size, report
status, findings by level and class, the analysis commit and the commit),
[scan-openmpi-sites.csv](scan-openmpi-sites.csv) (per run and site), and
[alt-calls-openmpi.csv](alt-calls-openmpi.csv) (`experiments/dolfinx/alt_calls.py`, on the 194
traces kept: whether each alternative gives its receive or probe a message of the same exchange
as its observed one).

Deviations: the host's free disk fell below the hunt's guard (10.7 GB, then 10.4 GB) five times
(other lanes' files); the container was stopped (later paused) and the scan resumed
(`RESUME=1`), keeping the runs and redoing the analyses it had cut. To free space, the traces of
runs 2 and 3 of every test and of every run without a finding were deleted after their analysis;
the four runs of `LinearSolvers_NodalProjectionWall` whose traces went before their analysis were
run again.

**The runs.** 945 of 954 exit 0. Three tests fail at 4 ranks in 3 of 3 runs, outside ctest's
process counts, as untraced runs do: `AsyncOut_multifab` aborts as it says it must without
`MPI_THREAD_MULTIPLE` at 4 ranks, `Particles_Redistribute_3d_LocalNoMaskUnevenMPI` fails its
check of the mask lookup (ctest runs it at 2 ranks), and `Base_CompensatedSum` fails its
precision check on rank 2 (untraced: 2 ranks pass, 4 fail). The 18 runs of the three Fortran
programs (`FortranInterface_*`, `LinearSolvers_ABecLaplacian_F`) leave no trace: their MPI
calls come from Fortran, which Open MPI routes past the C interposition (the known limit).

**Findings, by site.** 930 complete reports, 6 degraded only by the explorer's event limit (the
explorer-on part), no observed finding but the three tests' aborts.

| # | Site | Class, level | Tests (traces), ranks | Per trace |
|---|---|---|---|---|
| A1 | `ParticleCopyPlan::doHandShakeReduceScatter`, `Src/Particle/AMReX_ParticleCommunication.cpp:378` | `1f` at L1 | 14 (42), 4 ranks only | 6-3 600 |
| A2 | `SpMatrix<double>` and `<float>::prepare_comm_mv`, `Src/LinearSolvers/AMReX_SpMatrix.H:2263` | `probe-alt` at L1 (a wildcard probe could report another message, of another size) | 15 (45), 4 ranks only | 2-9 194 |
| A3 | `SpMatrix<double>` and `<float>::startComm_tr`, `AMReX_SpMatrix.H:1517` | `probe-alt` at L1 | 13 (39), 4 ranks only | 12-2 275 |
| A4 | `ParallelDescriptor::IProbe`, `Src/Base/AMReX_ParallelDescriptor.cpp:545`, and `ParallelDescriptor::Recv<int>`, `AMReX_ParallelDescriptor.H:904` (the wrappers; their caller is not named) | `probe-flip` (a failed `Iprobe` could have found a message), `probe-unflip`, `probe-alt`, `1f` at L1 | `Base_VisMFHeader` only (6), 2 and 4 ranks | 8 (2 ranks); 48-66 (4 ranks) |

Every count is the same in the three runs of a test but A4's (two of three 4-rank runs add
`probe-alt` and `probe-unflip`). No test at 2 ranks has an alternative but `Base_VisMFHeader`.
The other 125 tests have none at either count. Of the 14 351 alternatives of the kept
traces, 14 319 give their receive or probe a message of the same exchange as the observed one, 0
one of another exchange, and 32 (A4's failed probes, which observed no message) are not
classified.

**Questions for the reading.** A1: does the handshake take its sizes in any order (a count
received from any source, stored by source)? A2, A3: does the code size its receive from the
probe's status and name the source it reports, so that any order is right; and is the tag unique
per matrix and per exchange, so that a probe cannot report the next exchange's message (none was
predicted)? A4: which caller of the wrappers runs the dynamic writer selection of `VisMF`, and
what does it do when its `Iprobe` finds nothing or another message?

## Verdicts (after the pre-registration, from reading the code at the sites)

Read from 14:47 +08 (after 846af90): `Src/Particle/AMReX_ParticleCommunication.cpp:330-400`,
`Src/LinearSolvers/AMReX_SpMatrix.H:1430-1560` and `:2195-2300`, the callers of
`ParallelDescriptor::IProbe` and of wildcard `Recv` (`grep`), `Src/Base/AMReX_VisMF.cpp:1930-2075`,
and `ParallelDescriptor::SeqNum` (`AMReX_ParallelDescriptor.H:678`, `AMReX_ParallelContext.H`).
Line numbers are those of 1dfb2b7.

| # | Verdict | Why |
|---|---|---|
| A1 | harmless by design | `doHandShakeReduceScatter` (`:355-399`) learns how many ranks send to it from a blocking `MPI_Reduce_scatter`, posts that many `MPI_Irecv(MPI_ANY_SOURCE, SeqNum)` of one count each, and stores each count by its status's source (`Rcvs[Who]`): any order gives the same `Rcvs`. The tag is a fresh `SeqNum()` per call, the same on every rank, so a receive cannot take another call's count |
| A2 | harmless by design | `prepare_comm_mv` (`:2224-2289`): each rank sends the column indices it needs to their owners, and an owner takes as many messages as `set_num_neighbors`'s `MPI_Reduce_scatter` says, each by `MPI_Probe(MPI_ANY_SOURCE, tag)`, `MPI_Get_count` and an `MPI_Recv` from the probed source of the probed count, recording sender and count together (`send_to`, `send_counts`); any order gives the same plan, with the entries in another order. The tag is a fresh `SeqNum()` per call |
| A3 | harmless by design | `startComm_tr` (`:1437-1530`): the same pattern for the transpose's sizes (`MPI_Probe(MPI_ANY_SOURCE)` then a named `MPI_Recv` of two ints, recorded with the sender), a fresh `SeqNum()` tag, then the data with four more fresh tags from named sources |
| A4 | harmless by design | `VisMF::Read`'s dynamic scheduler (`AMReX_VisMF.cpp:1985-2075`): the coordinator hands out reads, reads its own share, and between its own reads polls `IProbe(MPI_ANY_SOURCE, doneTag)` only to stop reading and serve a finished reader; `Recv(MPI_ANY_SOURCE, doneTag)` takes whichever reader is done and frees that reader's file and slot. Any order, and either outcome of the poll, ends with every FAB read; the tags are fresh `SeqNum()`s per call |

**Forced replays** (`replay.sh`, 14:47-14:49 +08, [replay-openmpi.csv](replay-openmpi.csv)): 5
alternatives sampled from each of seven kept traces at 4 ranks and one at 2 (A1:
`Particles_InitRandom`, `Particles_RedistributeSingleBox`; A2, A3: `Algebra_SpGEMM`,
`Algebra_Transpose`, `LinearSolvers_NodalPoisson`; A4: `Base_VisMFHeader` at 2 and 4 ranks, with
the failed probes), 35 in all. 2 get no pins (`horizon_pins` returns none
for them: no single change, or not feasible at the threshold it pins at). The other 33 replays and their 33 controls all finish with exit status 0 and
no failed check in their output; 30 replays took every pin, and 3 of `Base_VisMFHeader` (a probe
flip, a probe report) ran past a pin that its scheduler's timing did not reach.

No bug found, by the tool or by reading. The fresh tag per call (`ParallelDescriptor::SeqNum`,
an incremented counter of the parallel context) is what keeps every exchange of these sites
apart, which is why no alternative crosses an exchange.

## What the tool did here

The scan's alternatives are all steals and probe reports within one exchange of order-free
patterns: a count or a request taken from any source and stored by source. The explorer could
not be run on all traces in the time (`--no-sp` from the 355th analysis; tool limits in
docs/findings.md), and the Fortran tests are not traced under Open MPI (known).

## Files

`Dockerfile`, `build.sh` (AMReX and its CTest suite), `scan.sh` (the traced runs and their
analyses), `replay.sh` (forced replays, `replay-openmpi.csv`), and the tables named above (written by `experiments/dolfinx/scan_csv.py` and
`alt_calls.py`).
