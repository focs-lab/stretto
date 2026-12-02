# p4est: its own tests

A blind scan of 4 Dec 2026, a declared addition after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): the
tests p4est ships (with those of libsc, its submodule) are run, every launch traced, the traces
analysed, the findings committed (the pre-registration), and only then is the code read at the
reported sites. Chosen as a third of the day's candidates (DBCSR, p4est, ADIOS2, Nek5000/gslib,
preCICE, ParMETIS) after ParMETIS and gslib showed no wildcard or probe in their traces. libsc's
`sc_notify` was reported in October (outbox report 7: its NBX, NBXV and NARY modes, which are
used only when asked for); p4est's own exchanges are new here.

p4est develop 35d87aa (2 Dec 2026) with libsc c299758 (25 Nov), CMake with MPI, `-O2 -g1`, gcc 13
and Open MPI 4.1.6 (`build.sh`, image of [experiments/container/Dockerfile.scan](../container/Dockerfile.scan)),
ctest's `MPIEXEC_EXECUTABLE` the traced launcher [../petsc-suite/mpiexec](../petsc-suite/mpiexec).
Ran on apollo, CPUs 4-11,36-43. What was read before the pre-registration: the CMake files
(`test/CMakeLists.txt`, `cmake/config.cmake`: the tests run on 2 ranks), ctest's list of tests,
and what the analysis and `stretto sites` print.

## Blind scan (pre-registration)

**What ran.** `scan.sh`: ctest's 72 tests, which run on 2 ranks (3 tests at once, 300 s each),
every launch traced and analysed at L1 (`--no-order --no-sp`, 900 s). Then, since 2 ranks leave a
receive or probe from any source no other sender, the 69 tests that communicate were run again at
3 and 4 ranks by `../scan_cases.sh` over [cases-np34.tsv](cases-np34.tsv) (138 runs). Tables:
[scan-ctest-openmpi-runs.csv](scan-ctest-openmpi-runs.csv) and
[scan-np34-openmpi-runs.csv](scan-np34-openmpi-runs.csv), with their `-sites.csv`. Analysis of
cd2fbbf.

**The runs.** ctest: 72 of 72 pass; at 3 and 4 ranks 138 of 138 exit 0, and every analysis
finishes. No receive from any source in any trace; probes from any source in 29 tests (58 runs). At 2
ranks no finding. At 3 and 4 ranks 36 of 138 runs have findings, all probe alternatives (a probe
from any source could have seen another sender's message of the same tag first):

| # | Site | Tag | Runs (of 138) | Alternatives | Tests |
|---|---|---|---|---|---|
| P1 | `p4est_lnodes_recv` (`src/p4est_lnodes.c:2288`) | 316 | 18 | 406 | `test_lnodes2/3`, `test_ghost2/3`, `test_plex2/3`, `test_conn_complete2/3`, `test_all6` |
| P2 | `sc_notify` (`sc/src/sc_notify.c:2668`) | 229 | 23 | 61 | 22 p4est tests (balance, coarsen, ghost, iterate, lnodes, nodes, order, plex, replace, wrap, all6) and `sc_test_notify` |
| P3 | `p4est_nodes.c:879` and `:1163` | 312, 313 | 4 each | 9 each | `test_nodes2/3` |
| P4 | `sc_notify.c:1369` | 261 | 1 | 3 | `sc_test_notify` |

**Questions for the reading.** P1, P3: after the probe, is the message received from the probed
source (`status.MPI_SOURCE`) with a count from the probe, and stored by that source, so that any
order gives the same result? Are two calls of the routine kept apart (tags, a count, a barrier)?
P2, P4: which `sc_notify` variant is this (the default, used by p4est, or one of report 7's
modes), and is it the same as in October?

## Verdicts (after the pre-registration, e17fa33)

Read on 4 Dec: `src/p4est_lnodes.c:2270-2320`, `src/p4est_nodes.c:868-905` and `:1150-1185`,
`sc/src/sc_notify.c:937-1060` (`sc_notify_merge`), `:1355-1375` and `:2577-2700`
(`sc_notify_recursive`), `sc/src/sc_mpi.h:110-120` (the tags).

| # | Verdict | Why |
|---|---|---|
| P1 | harmless by design | `p4est_lnodes_recv` knows how many messages it gets and from whom (`num_recv_expect`, one per source), probes any source with its tag, receives from the probed source with the probed count into that source's buffer (`recv_buf[j]`) and processes it by source: any order gives the same result |
| P3 | harmless by design | the node queries and replies of `p4est_nodes_new`: the same shape, with a count of expected messages and a per-peer flag (`peer->expect_query`, `expect_reply`) |
| P2 | harmless by design | `sc_notify_recursive` takes a tag per level (`SC_TAG_NOTIFY_RECURSIVE + log2(length)`), probes for one of its two peers, then receives from the other by name, and merges both arrays with `sc_notify_merge`, a merge of sorted lists that gives the same output in either order |
| P4 | not read again | `sc_notify`'s n-ary variant (`sc_notify_recursive_nary`), which only `sc_test_notify` reached here; it is the NARY mode of outbox report 7 (October), whose defect is between consecutive calls; the alternatives here are within one call |

No bug found. p4est's own probe sites receive by the probed source and keep calls apart by tag
and count.
