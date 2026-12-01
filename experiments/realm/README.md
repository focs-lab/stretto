# Realm's MPI network: outside the modelled fragment

A candidate of the fourth hunt (1 Dec 2026), scouted for a blind scan like those of
[experiments/starpu](../starpu/README.md) and [experiments/madness](../madness/README.md), and
stopped before its scan: Realm's MPI network communicates through one-sided windows, which
Stretto does not model, so no trace of it can predict anything.

The reason to look here (docs/findings.md, "Not yet traced"): Realm's MPI network, in Legion's
MPI interoperation mode, posts wildcard receives with tag 1 on `MPI_COMM_WORLD`, and several of
Realm's threads call MPI. What was read: Legion's and Realm's `CMakeLists.txt` (options, the
test lists), and, by `grep`, which files of the tree name `MPI_ANY_SOURCE`, `MPI_Iprobe` or
`MPI_THREAD_MULTIPLE` (`realm/src/realm/mpi/am_mpi.cc`, `realm/src/realm/ucx/bootstrap`,
`examples/mpi_interop`, `examples/mpi_with_ctrl_repl`) and the thread level `am_mpi.cc` asks for
(`MPI_THREAD_MULTIPLE`).

## What was built and run

- Legion master 21c0afc (1 Dec 2026), MACHINE=a-p13, CPUs 0-7,40-47.
- A first build of Legion with the MPI network, its examples and tests (gcc 13, `-g1`, shared
  libraries) was stopped at 287 of 479 steps with 3.1 GB of build tree: the host had 11 GB free
  and the hunt's floor is 10 GB. Its tree was deleted.
- `build.sh`: Realm alone (`realm/` as a project of its own) with `REALM_ENABLE_MPI`, compiled by
  clang 18 with the instrumentation of atomics only (docs/threads.md section 17), in the atomics
  image (`experiments/atomics/Dockerfile`), its 40 integration tests (what ctest runs; the unit
  tests and the two examples were not built). 160 MB, a few minutes with 8 jobs.
- `scan.sh`, the scan as for AMReX ([experiments/amrex](../amrex/README.md)), run as a pilot on
  three tests (`barrier_reduce`, `alltoall`, `event_subscribe`), 2 ranks, one traced run each.

## Result of the pilot

Every run aborts at start with `MPI_ERR_WIN: invalid window` (exit 53), untraced too (Open MPI
4.1.6 in the experiment container). The traces record `MPI_Win_allocate` on both ranks, a call
outside the modelled fragment: each report is `degraded: unmodelled` with observed findings only
(the abort), as the soundness premise requires (docs/model.md, "σ records every communication
call of the run"). Realm's MPI network moves payloads by one-sided puts into windows, so a run
that did start would degrade the same way. Making it start (another one-sided component of Open
MPI, or MPICH) would not change that.

**Stopped: not analysable by Stretto** until one-sided communication is modelled. No finding,
no bug. The interop question (Realm's wildcard receive on `MPI_COMM_WORLD` against an
application's own messages) stays open; Legion's `examples/mpi_interop` was not built.

## Files

`build.sh` (Realm with its MPI network and integration tests, atomics instrumented), `scan.sh`
(the scan, as run for the pilot), [pilot-openmpi-runs.csv](pilot-openmpi-runs.csv) and
`pilot-openmpi-sites.csv` (the pilot's three runs, written by `experiments/dolfinx/scan_csv.py`).
