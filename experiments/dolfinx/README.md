# DOLFINx: the NBX consensus and its cancelled listener

The lead of docs/findings.md ("Not yet traced", 29 Oct screen): DOLFINx a7b1840's
`compute_graph_edges_nbx` (`cpp/dolfinx/common/MPI.cpp:182-290`) ends each call with an
`Irecv(MPI_ANY_SOURCE)` listener still posted, which it cancels after its `Ibarrier`; two
readings disagreed whether that listener can take a message of the next call. This hunt (1 Dec
2026) traces DOLFINx's shipped MPI programs and settles the lead from the traces, with the
protocol of the blind scans ([experiments/athena](../athena/README.md),
[experiments/starpu](../starpu/README.md)): trace, analyse, commit the findings, then read the
code at the reported sites.

DOLFINx main a7b1840 (25 Oct 2026), with Basix 737b7b0, UFL 0d23dd32 and FFCx b3a4d493 (the last
commits of their main branches before it), C++ library, unit tests and the demos that build
without PETSc, gcc 13, Open MPI 4.1.6, ParMETIS 4.0.3 as the only graph partitioner (Ubuntu's
PT-SCOTCH has no CMake configuration), no PETSc, SLEPc, ADIOS2 or KaHIP (`build.sh`, the image of
`Dockerfile`), MACHINE=a-p13, CPUs 0-7,40-47. What was read before the pre-registration: the
CMake files of the library, its tests and demos (options, dependencies, the test registration),
the lead's text in docs/findings.md (which names the function and its lines), and the function
names and line numbers that `stretto sites` prints.

## The tool first: neighbourhood collectives (db32b41)

DOLFINx's scatterers and its mesh and dof-map construction use neighbourhood collectives
(`MPI_Neighbor_alltoallv`, `MPI_Ineighbor_alltoall` and others on `MPI_Dist_graph_create_adjacent`
communicators). The tracer marked them as unmodelled, so the first scan's 57 analysed traces
(all four programs) were `degraded: unmodelled` and predicted nothing. Commit db32b41 records
them as collectives of their communicator with the sources of the topology, and gives them the
shape 'in' (a member's completion waits for its in-neighbours' issue, the data dependence;
docs/model.md section 2), with tests in `analysis/tests/test_checker.py` (C3). The unit tests'
MPI-IO (XDMF and HDF5) is traced as barrier-shaped collectives (`STRETTO_MPIIO=coll`, docs/threads.md
section 18). The scan below ran with db32b41.

## Scan (pre-registration)

Recorded before any of DOLFINx's communication code was read (`cpp/dolfinx/common/MPI.{h,cpp}`,
`IndexMap.cpp`, `Scatterer.h`, `graph/`, `mesh/`, `fem/`); what was read is listed above.

**What ran.** `scan.sh`, 1 Dec 12:05-12:08 +08 (the runs) and to 13:21 +08 (the analyses),
MACHINE=a-p13, CPUs 0-7,40-47, Open MPI 4.1.6: the unit tests (`unittests`, which ctest runs at
1, 2 and 3 ranks) and the three demos that build without PETSc (`custom_kernel`,
`interpolation-io`, `interpolation_different_meshes`), each at 2, 3 and 4 ranks, 10 traced runs
each: 120 runs. Each trace analysed at L1 (`stretto analyze --json --no-order`; the single-path
explorer skips every trace, since each has receives withdrawn by a successful cancel) and its
sites named (`stretto sites`). Tables: [scan-openmpi-runs.csv](scan-openmpi-runs.csv) (one row
per run: exit status, trace size, report status, findings by level and class, the analysis
commit and the commit) and [scan-openmpi-sites.csv](scan-openmpi-sites.csv) (per run and site).
Two more tables from the same traces, by scripts of this directory that use the analysis's
loader and happens-before (`stretto.hb.Clocks`):

- [alt-calls-openmpi.csv](alt-calls-openmpi.csv) (`alt_calls.py`): whether each reported
  alternative gives its receive a message of the same exchange as its observed one (an exchange
  numbered by the collectives the sender issued on the communicator before the send).
- [cancel-race-openmpi.csv](cancel-race-openmpi.csv) (`cancel_race.py`), the lead itself, which
  the analysis cannot predict: a receive whose cancel succeeded is withdrawn in every alternative
  (docs/model.md, cancellation), so a steal at it, in which its cancel would fail, is never a
  candidate. The script lists, for every withdrawn receive w, the sends to w's rank on w's
  communicator that w accepts, that were not taken before w was posted, and that are not causally
  after w's `MPI_Cancel`, and calls such a send *of a later call* when the receive that took it
  in the run was posted after w's cancel (the next call's listener). It does so twice: with
  communicator constructors and frees synchronising their members (as the analysis assumes),
  and with them synchronising nothing (the standard's minimum: only data dependences order).

Deviations: the first scan, with the tracer before db32b41, was discarded (all degraded). The
host's free disk fell below the hunt's 10.7 GB guard twice (other lanes' files, 12:15 and 12:35
+08), which stopped the container; the scan was resumed (`RESUME=1`), keeping the runs and
redoing the analyses it had cut. An analysis of a 3-rank unit-test trace takes 32 minutes, so 4
of the 10 traces at 3 ranks were analysed (runs 1, 2, 3, 10) and none of the 4-rank ones (outside
ctest's process counts; a third stop of the guard, at 13:48 +08, cut three of them after 25
minutes). 104 of the 120 traces have a report; the other 16 are kept, and `cancel_race.py`
covers all 120.

**The runs.** Every demo run and every unit-test run at 2 and 3 ranks passes. At 4 ranks, outside
ctest's process counts, the unit tests fail 6 assertions of "Interval mesh (parallel)"
(`test/mesh/generation.cpp:89`, "Cell partitioning failed on another rank") in 10 of 10 runs,
and untraced as well; not a race (deterministic, untraced; ParMETIS on an interval mesh of 4
parts).

**Findings, by site.** Every finding is of class `1f` at L1 (another sender of the same shape at
a wildcard receive); no other class, no observed finding, in any analysed trace.

| # | Site | Programs, ranks | Per trace |
|---|---|---|---|
| D1 | `compute_graph_edges_nbx` (3 arguments), `MPI.cpp:192` (`libdolfinx+0xa74c2`) | all, 2-4 ranks | 4 (demos, 2 ranks) to 843 (unit tests, 3 ranks) |
| D2 | `compute_graph_edges_nbx` (3 arguments), `MPI.cpp:236` (`+0xa7674`) | all, 3-4 ranks | 6 to 170 |
| D3 | `compute_graph_edges_nbx` (5 arguments), `MPI.cpp:192` (`+0xa85be`, `+0xa8586`) | all, 3-4 ranks | 2 to 86 |
| D4 | `compute_graph_edges_nbx` (5 arguments), `MPI.cpp:236` (`+0xa8881`) | demos, 4 ranks | 2 to 6 |
| D5 | `compute_graph_edges_pcx`, `MPI.cpp:149` (`+0xa8109`) | unit tests, 2-4 ranks | 10 (2 ranks), 45 (3 ranks) |

The counts per program and rank count are the same in every analysed run (the sites table).
All 12 306 alternatives of the 104 reports stay within one exchange: each gives its receive a
message of the same exchange as its observed one (`alt-calls-openmpi.csv`, 0 across exchanges).

**The lead (cancel-race-openmpi.csv).** Every run has withdrawn receives (42 to 112 per demo
trace, 1 147, 1 737 and 2 259 per unit-test trace at 2, 3 and 4 ranks). With constructors
synchronising, no send of the same or a later call is concurrent with any withdrawn receive's
cancel, in any of the 120 traces. With constructors synchronising nothing, the demos still have
none, and every unit-test trace has sends of a later call concurrent with a cancel, and none of
the listener's own call: 3 per trace at 2 ranks, 6 at 3 ranks and 15 at 4 ranks, in every run,
each an `Issend` at `MPI.cpp:210` (`+0xa75b0`) that the next call's listener took, against a
listener posted at `MPI.cpp:236` (`+0xa7674`); in each the sender's only constructor and free
between the end of its previous call and the send are an `MPI_Dist_graph_create_adjacent` and an
`MPI_Comm_free`, and nothing else it calls there (neighbourhood collectives on the new graph
communicator) waits for the listener's rank.

**Questions for the reading.** D1 to D5: are the NBX and PCX exchanges order-free (does the
result depend on which sender a wildcard receive takes first)? The lead: what does the code do
with a listener whose cancel fails (does it check `MPI_Test_cancelled`, or drop the message)?
Which caller runs two NBX calls on one communicator with only a graph communicator's creation
between them, and does anything else order them?

## Verdicts (after the pre-registration, from reading the code at the sites)

Read from 13:54 +08 (after a6b5435): `cpp/dolfinx/common/MPI.cpp:100-330` (the PCX and NBX
consensus), the documentation of both in `MPI.h:115-205`, the callers of
`compute_graph_edges_nbx` and `_pcx` (by `grep`), `io/utils.h:60-330`
(`distribute_entity_data`) and `MPI.h:500-780` (the post-office exchange). Line numbers are those
of a7b1840.

| # | Verdict | Why |
|---|---|---|
| D1-D4 | harmless by design | `nbx_consensus_rounds` (`MPI.cpp:179-290`) posts one `Irecv(MPI_ANY_SOURCE, tag)` listener per edge set, sends `MPI_Issend`s, drains the listener with `MPI_Test` (pushing each `MPI_SOURCE` and reposting, `:236`), and starts its `MPI_Ibarrier` once all its `Issend`s have completed: the result is the set of senders, whatever order they arrive in. The documentation says the order is not deterministic (`MPI.h:160`); callers that need an order sort (`io/utils.h:181,284`, `graph/sfc.cpp:107`), the others use the one list for both the graph communicator and their buffers |
| D5 | harmless by design | `compute_graph_edges_pcx` (`MPI.cpp:103-165`) counts its in-edges with an `MPI_Ireduce_scatter_block` and then takes exactly that many messages with `MPI_Recv(MPI_ANY_SOURCE, consensus_pcx)`, recording their sources; within one call the order does not matter (documented, `MPI.h:134`) |
| the lead | latent under the MPI standard, not reachable with Open MPI 4.1.6 or MPICH 4.2.0; no bug confirmed | the code checks the cancelled listener (`MPI.cpp:271-287`): when `MPI_Test_cancelled` says the cancel failed, the message's source is recorded as an in-edge of the current call. Within one call that is right (an `Issend` matched by the posted listener completes at its sender, who may reach the barrier before this rank tests the listener again). A message of the next call reaches the listener only if the next call's `Issend` can be issued before this rank's `MPI_Cancel`. In the shipped programs that needs exactly one pattern: two NBX calls on one communicator with the same tag separated by nothing but a graph communicator's creation and free, in `io::distribute_entity_data` (`io/utils.h`: `send_entities_to_postmaster`'s NBX at `:180`, its `MPI_Dist_graph_create_adjacent`, neighbourhood collectives at `:195-226` and `MPI_Comm_free`, then `indices_to_postoffice`'s NBX at `:283`, which `XDMFFile::read_meshtags` reaches; the traced pairs are those). There the steal would record the next call's sender as a source of the first call and drop it from the second, so the two graph communicators would disagree on their edges (erroneous neighbourhood collectives: a hang or wrong data). It needs `MPI_Dist_graph_create_adjacent` not to synchronise, which the standard allows (MPI 4.1 section 7.4) and neither MPI does: with `ctor_sync.c` (rank 0 of 3 enters an `MPI_Dist_graph_create_adjacent` of an empty graph 2 s late), the other ranks' calls take 2.0 s under Open MPI and MPICH alike, while `MPI_Comm_free` returns at once. The NBX documentation asks callers for "an implicit or explicit barrier before and after the call" or a tag of their own (`MPI.h:166-174`); these callers count the constructor as that implicit barrier. `MPI::distribute_to_postoffice` (`MPI.h:619-646`, an NBX followed by `postoffice_exchange`'s graph communicator) has the same shape, but no shipped program calls it twice in a row |

**Forced replays** (`replay.sh`, 13:56-14:14 +08, [replay-openmpi.csv](replay-openmpi.csv)): 5
alternatives sampled from each of six traces (`custom_kernel` at 3 and 4 ranks, `interpolation-io`
at 3, `interpolation_different_meshes` at 3 and 4, the unit tests at 2), 30 in all (D1 18, D2 7,
D3 2, D4 1, D5 2), each forced with the pins of its horizon and run with its control. 30 of 30
replays took every pin, were runs of the program, and finished with exit status 0 (the unit
tests: all 123 test cases pass), and so did their 30 controls. The sample of a 3-rank unit-test
trace was cut by the disk guard during its re-analysis.

Also by reading, not by the tool, and not run: `compute_graph_edges_pcx` sends its messages with
`MPI_Isend` before it waits for its reduce-scatter, so in two calls in a row on one communicator a
rank that finished the first call (its sends buffered) can send its second call's messages while
another rank still receives the first call's, and that rank's `MPI_Recv(MPI_ANY_SOURCE)` can take
one (a wrong set of in-edges in both calls). Every library caller creates a graph communicator
right after the call (`graph/partition.cpp:441`, `graph/partitioners.cpp:137`, `graph/sfc.cpp:105`),
the same implicit barrier; unlike the NBX, the PCX documentation (`MPI.h:115-145`) asks for no
separation. A lead for a driver over the public API, not traced.

## What the tool did here

The first scan predicted nothing: neighbourhood collectives were outside the modelled fragment
(db32b41 adds them). With them, the 12 306 alternatives the analysis reports are all within one
exchange and harmless, which the forced replays confirm. The lead itself is out of the
analysis's reach by design: a receive whose cancel succeeded in the run is withdrawn in every
alternative, so the analysis never asks whether its cancel could fail; the happens-before survey
(`cancel_race.py`) asked it, and the answer turns on the synchronisation of communicator
constructors, which the analysis takes as a barrier (the sound direction for acceptance,
docs/model.md section 2), so it could not have predicted the steal even with withdrawn receives
as candidates. Both are recorded as limits in docs/findings.md.

## Files

`Dockerfile`, `build.sh` (Basix, UFL, FFCx and DOLFINx with its tests and demos), `scan.sh` (the
traced runs and their analyses), `scan_csv.py` (the runs and sites tables; also used for the
other scans of this hunt), `alt_calls.py` (alternatives within or across exchanges),
`cancel_race.py` (sends concurrent with a withdrawn listener's cancel), `replay.sh` (forced
replays), `ctor_sync.c` (does a graph communicator's creation synchronise), and the tables named
above.
