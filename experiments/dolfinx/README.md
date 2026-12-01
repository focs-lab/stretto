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

## Files

`Dockerfile`, `build.sh` (Basix, UFL, FFCx and DOLFINx with its tests and demos), `scan.sh` (the
traced runs and their analyses), `scan_csv.py` (the runs and sites tables; also used for the
other scans of this hunt), `alt_calls.py` (alternatives within or across exchanges),
`cancel_race.py` (sends concurrent with a withdrawn listener's cancel), and the tables named
above.
