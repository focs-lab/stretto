# Trilinos: Tpetra and Zoltan2's own tests

A blind scan of 4 Dec 2026, a declared addition after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): the
packages' own MPI tests are run by ctest, every MPI launch traced, the traces analysed, the
findings committed (the pre-registration), and only then is the code read at the reported sites.
Zoltan (the C library Zoltan2 builds on) had a real bug of this kind in October
([experiments/zoltan](../zoltan)); Tpetra's `Distributor` and Zoltan2's own code are new here.

Trilinos develop 6459926 (2 Dec 2026, shallow clone), Tpetra and Zoltan2 with what they need
(Kokkos serial, KokkosKernels, Teuchos, Zoltan, Xpetra), tests and examples, double scalars and
`long long` global ordinals only, gcc 13, Open MPI 4.1.6, `-O2 -g1`, shared libraries
(`build.sh`, image of [experiments/container/Dockerfile.scan](../container/Dockerfile.scan)),
ctest's `MPI_EXEC` set to the traced launcher [../petsc-suite/mpiexec](../petsc-suite/mpiexec).
Ran on apollo, CPUs 4-11,36-43. What was read before the pre-registration: Trilinos's CMake
options, ctest's list of test names, and what the analysis and `stretto sites` print.

## Blind scan (pre-registration)

**What ran.** `scan.sh`, 4 Dec: ctest's 437 tests are all MPI tests (282 TpetraCore, 13
TpetraTSQR, 142 Zoltan2); every Zoltan2 test and 150 of Tpetra's 295 drawn with seed 20261204
([tests.txt](tests.txt), 292), 3 tests at once, 300 seconds each; every launch traced: 292
launches ([calls-openmpi.csv](calls-openmpi.csv): 42 on 1 rank, 22 on 2, 10 on 3, 218 on 4).
The 250 on several ranks analysed at L1 (`--no-order --no-sp`, 900 seconds each), but for 2
that record nothing on ranks other than 0. Tables:
[scan-openmpi-runs.csv](scan-openmpi-runs.csv), [scan-openmpi-sites.csv](scan-openmpi-sites.csv)
(`--no-tags`), [cycles-openmpi.csv](cycles-openmpi.csv). Analysis of cd2fbbf (the wildcard-cycle
fix).

**The runs.** ctest: 292 of 292 pass. 243 analyses finished; 5 ran past their limit (`Zoltan2_TpetraCrsColorer` twice,
`Zoltan2_Bug9500`, `Zoltan2_directoryTest_Kokkos`, `TpetraCore_MatrixMatrix_UnitTests`).

**Sites.** The MPI calls of Tpetra and Zoltan2 go through Teuchos's wrappers in shared
libraries (`Teuchos::send`, `ireceive`, `MpiComm::receive`), and the tracer records one return
address: the sites below are those wrappers, not their callers. Calls are told apart by test and
tag.

| # | Site | Class | Calls (of 243) | In all |
|---|---|---|---|---|
| T1 | `Teuchos::ireceive` (`packages/teuchos/comm/src/Teuchos_CommHelpers.cpp:660`), a nonblocking receive from any source; with tag 0 (19 830 alternatives), 29140 (2 949) or 29137 (2 355) | `1f` | 145 (50 Tpetra, 95 Zoltan2) | 25 134 |
| T2 | `Zoltan_Comm_Invert_Map` (`packages/zoltan/src/Utilities/Communication/comm_invert_map.c:142`) | `1f` | 16 (Zoltan2 tests) | 16 338 |
| T3 | `Teuchos::send` (blocking, `Teuchos_CommHelpers.cpp:769`) then `MpiComm::receive` from a named source (`Teuchos_DefaultMpiComm_def.hpp:713`), tag 26000, 26001, 26002 or 26052, 4 bytes | observed `2-buffering` below 4 bytes: each rank sends to the others before it receives from them, head to head | 7 (Zoltan2: `test_driver` with `zoltanGraphAdapter`, `-Ewgt`, `-Vwgt` and `chacoGraphMetricsTest`; `TaskMappingTest`, `TaskMappingProblemTest`; `Metric`) | 1 each |
| T4 | `Zoltan_Comm_Exchange_Sizes` (`comm_exchange_sizes.c:47`/`:55`), tag 29995 | observed `2-buffering` below 4 bytes | 1 (`Zoltan2_PartitioningTree --inputFile=simple`) | 1 |

T2 and T4 are Zoltan's sites of October ([experiments/zoltan](../zoltan)): Z1, harmless by
design, and the confirmed bug of `Zoltan_Comm_Exchange_Sizes` (report 17); they are counted here
and not read again.

**Questions for the reading.** T3: which Zoltan2 (or Tpetra) routine sends 4-byte counts to every
other rank with blocking sends before it receives theirs, and do the tests hang untraced at 0
eager bytes? T1: which callers post `ireceive` from any source with these tags, and is each
message stored by its status's source, with a tag or a count that keeps two calls apart?
