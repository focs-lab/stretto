# SuperLU_DIST master: the CTest suite

A blind scan of 3 Dec 2026, a declared addition after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): the
shipped tests are traced and analysed first, the findings committed (the pre-registration), and
only then is the communication code read at the reported sites. The reason to look here: the
SuperLU_DIST 9.3.1 3D-solve bug ([experiments/superlu3d](../superlu3d)) was found by reading
toward one driver; the suite has since gained a CI driver (`TEST/p?test_ci`) that runs the 2D and
3D interfaces on many process grids and options, and the solves take messages with
`MPI_Recv(MPI_ANY_SOURCE, MPI_ANY_TAG)`.

SuperLU_DIST master cbe6fa1 (29 Nov 2026), CMake, MPI only (`enable_openmp=OFF`), single, double
and complex precision, Ubuntu's reference BLAS, no ParMETIS, gcc 13, Open MPI 4.1.6 (`build.sh`,
image of [experiments/container/Dockerfile.scan](../container/Dockerfile.scan)): 164 tests. Ran
on apollo, CPUs 4-11,36-43, in place of a-p13, whose disk was full that day.

What was read before the pre-registration: `CMakeLists.txt` (options), `TEST/CMakeLists.txt` and
`EXAMPLE/CMakeLists.txt` (how the tests are defined), the test list, and what the analysis and
`stretto sites` print.

## Blind scan (pre-registration)

**What ran.** `scan.sh` (`RUNS=1`), 3 Dec 00:47-02:11 +08: every test of `ctest --show-only` on 2
ranks or more (147 of 164; 17 run on one rank), at its own process count (2 to 15) and with its
own environment, traced once and analysed at L1 (`--no-order --no-sp`). Tables:
[scan-openmpi-runs.csv](scan-openmpi-runs.csv), [scan-openmpi-sites.csv](scan-openmpi-sites.csv)
(per run, site, class and tags), [cycles-openmpi.csv](cycles-openmpi.csv) (`../scan_cycles.py`,
the 85 cycles whose traces were kept). The traces were analysed at 07216fc.

**The runs.** 114 exit 0 and 33 exit 77, the CI driver's "skip" (options this build lacks, such
as ParMETIS orderings); two analyses ran past their 30-minute limit (`ci_d_2d_ilu0_gmres`,
`pdtest_5x3_3_2_8_20`, 15 ranks).

**Findings, by site.**

| # | Site | Class | Runs (of 147) | Per run |
|---|---|---|---|---|
| S1 | the L-solve's receive loop of the 2D solve, `SRC/*/p?gstrs.c` (`pdgstrs.c:2328`, `psgstrs.c:1884`, `pzgstrs.c:1807`), `MPI_Recv(ANY_SOURCE, ANY_TAG)` | `1f` and `1b`, the receive taking another message of the L-solve's tags 1 and 2 | 17 (grids with 3 or more process rows, or 2 x 3) | 936-78 339, S1 and S2 together |
| S2 | the U-solve's receive loop (`pdgstrs.c:3021`, `psgstrs.c:2577`, `pzgstrs.c:2508`) | `1f`, `1b`, tags 3 and 4 | the same 17 | |
| S3 | (no site: a cycle of records) | observed `2-buffering`: the observed run deadlocks below an eager limit of 12 to 496 bytes | 96 | 1 |

No S1 finding gives the L-solve's receive a message of the U-solve's tags (3, 4), and no S2
finding the reverse (the shape of the 3D-solve bug). Every S3 cycle that was kept (85) runs
through receives of the solves (`p?gstrs.c`, `p?gstrs3d.c:6121`) and wait nodes at the
communication trees (`comm_tree.c:161`, `:321`); all 599 of those wait nodes are successful
`MPI_Test`s, record by record.

**Questions for the reading.** S1, S2: does each loop take any message of its own phase in any
order (dispatch on the tag, data placed by block number), and does anything keep a U-solve
message out of the L-solve's loop here? S3: are the tests in `comm_tree.c` a polling loop, so that
without buffering the test returns false and the rank goes on to its receives (the tool's known
false alarm), and do untraced runs pass with the eager limit forced to 0?

## Verdicts (after the pre-registration, 4c079fa)

Read from 02:20 +08: `SRC/prec-independent/comm_tree.c:140-330` (`C_BcTree_forwardMessageSimple`,
`C_RdTree_forwardMessageSimple`, the `waitSendRequest`s) and the receive loops of
`SRC/double/pdgstrs.c` (2315-2360, 2525-2540, 3010-3060).

| # | Verdict | Why |
|---|---|---|
| S1, S2 | harmless by design | each loop receives a counted number of messages from any source with any tag, dispatches on the tag (`BC_L`, `RD_L` at `pdgstrs.c:2353`, `:2391`; `BC_U`, `RD_U` at `:3036`, `:3055`) and places each by the block number its first entry carries (`k = *recvbuf0`); the 2D solve puts an `MPI_Barrier` on the grid's communicator between the L-solve and the U-solve (`:2533`), so no U-solve message reaches the L-solve's loop, which the analysis confirms (no cross-phase alternative) |
| S3 | **false alarm, the tool's known one** (docs/findings.md, defects: StarPU-MPI's polling loop; MUMPS above) | the trees forward each message with `MPI_Isend` and then call `MPI_Test` once on it, ignoring the flag (`comm_tree.c:159-161`, `:316-321`); the sends are waited for only after the solve (`C_BcTree_waitSendRequest`, `:168-172`). Without buffering the test returns false and the rank goes on to its receives. Untraced, Open MPI's eager limit forced to 0 payload bytes (`eager.sh`, [eager-openmpi.csv](eager-openmpi.csv)): 30 of 30 runs of six tests with a cycle and 5 of 5 of one without exit 0, and 35 of 35 at the defaults. With `COMM_TREE_MPI_WAIT` set in the environment the same calls become `MPI_Wait`s, and these cycles would then be real; nothing in the suite sets it |

**Forced replays** (`replay.sh`, [replay-openmpi.csv](replay-openmpi.csv)): 10 sampled
alternatives of each of `ci_d_2d_3x1_modes`, `ci_z_2d_2x3_modes` and `pdtest_1x3_1_2_8_20`. 30 of
30 applied their pins and finished like their controls; the 20 CI replays pass the driver's own
checks (`SLU_CI_RESULT: PASS`), with errors that differ from the control's in the last digits
in 9 of them (another order of the received contributions), and the 10 `pdtest` replays print
what their controls print.

No bug found.

## Addition: the ABglobal drivers (3 Dec 02:24-02:40)

A declared addition, after the verdicts above and without a separate pre-registration: the
`EXAMPLE` drivers of the global-matrix interface (`p?drive*_ABglobal`), which the CTest suite
does not run and whose L- and U-solve share their tags (the 26 Oct screen's lead, never traced on
the current code). `scan.sh` with `TSV=abglobal.tsv`: `pddrive`, `pddrive1` to `pddrive3_ABglobal`
on `g20.rua` and `big.rua` at 3 x 1, 1 x 3, 2 x 2 and 2 x 3, and `pzdrive`, `pzdrive1_ABglobal` on
`cg20.cua` at 3 x 1 and 2 x 3: 36 runs, all exit 0
([abglobal-openmpi-runs.csv](abglobal-openmpi-runs.csv)). 97 960 receive alternatives in 28
runs (none at 2 x 2), no observed finding. `alt_sites.py`
([abglobal-alt-sites-openmpi.csv](abglobal-alt-sites-openmpi.csv)) names, for each, the sites
of the receive, of its observed message and of the alternative's: every alternative at the
L-solve's loops (`p?gstrs_Bglobal.c:415, :417`, `p?gstrs1.c:385, :386`) gives a message sent by
the L-solve (`dlsum_fmod`, `pdgstrs_lsum.c:149, :150, :206, :210`, and the solves' own sends),
and every one at the U-solve's loops (`:840, :847`; `:801, :803`) a message of the U-solve
(`dlsum_bmod`, `:320, :329, :370, :381`). Read for this: the function boundaries of
`pdgstrs_lsum.c` (a `grep`). As the 26 Oct screen argued, a crossing needs a matrix whose
elimination forest has several trees, which no shipped matrix has; none was found.

## Files

`build.sh`, `scan.sh` (`TSV=abglobal.tsv` for the addition), `abglobal.tsv`, `alt_sites.py`,
`eager.sh`, `replay.sh` (with `../hypre-suite/with-args.sh`), and the tables named above.
