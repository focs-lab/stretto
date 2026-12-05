# Re-check of the observed 2-buffering class after the fix of successful polls

The fix of 3 Dec 2026 (5a3b040, `analysis: Leave successful polls out of the deadlock edges`;
docs/model.md section 4) drops, from the guaranteed edges that decide an observed `2-buffering`
finding, the edge from a match into a completion recorded at a successful `MPI_Test*` or
`MPI_Request_get_status`. A cycle through such a node now gives a note (the threshold from which
the run is realisable "when its probes and successful tests report what they reported"), not a
deadlock claim. A declared addition after the uniform campaign.

**What ran.** The traces of the three blind scans whose `2-buffering` findings had been judged
false alarms of polling loops were gone (deleted after their analyses), so the runs were traced
again with the same scripts and builds, the traces kept, and each analysed by the fixed analysis
(the scan's report) and by main's (bccc49f) on the same trace (`../poll_recheck.py`; same options
as each scan: `--no-order --no-sp`, StarPU `--no-order`):

- MUMPS 5.9.2, MPICH: all 54 runs of `experiments/mumps/scan.sh` (apollo, 3 Dec);
- SuperLU_DIST cbe6fa1: the 96 tests whose scan had the finding (`experiments/superlu-suite/scan.sh`
  with `TESTS`, apollo);
- StarPU e736b00, Open MPI: the seven tests of the 2 Nov scan with the finding but `matrix2`
  (MPICH only), three modes, 3 runs each, 63 runs (`experiments/starpu/scan.sh`, a-p13);
- the controls with real cycles: LAMMPS's six RCB runs (`experiments/lammps-suite/scan.sh`,
  `CASES`). Zoltan's traces are gone too; its 258 cycles (`experiments/zoltan/cycles-openmpi.csv`)
  consist of blocking sends and receives only (3 256 nodes: 2 610 receives, 646 sends, no wait,
  test or probe), which the fix does not touch by construction; a unit test with its shape (a ring
  of blocking sends) keeps its finding.

**Results** ([recheck-mumps.csv](recheck-mumps.csv), [recheck-superlu-lammps.csv](recheck-superlu-lammps.csv),
[recheck-starpu.csv](recheck-starpu.csv); one row per run: the findings' bounds before and after,
whether every other finding is equal, whether the new note is there):

| Code | Runs | 2-buffering before | after | Other findings equal |
|---|---|---|---|---|
| MUMPS | 54 | 22 (`B < 4` 20, `B < 332` 2) | 0, all 22 with the note | 54 of 54 |
| SuperLU_DIST | 96 | 96 (`B < 12` to `B < 512`) | 0, all 96 with the note | 96 of 96 |
| StarPU | 63 | 32 | 20: `large_set` 9 (the real bug of report 13), `early_request` 9, `load_balancer` 2 | 63 of 63 |
| LAMMPS (RCB, real) | 6 | 6 (`B < 4`) | 6 (`B < 4`), unchanged | 6 of 6 |

The 12 StarPU findings that went (`insert_task` 5, `insert_task_seq` 6, `load_balancer` 1) are
the polling loop's false alarms of the 2 Nov scan. The 11 that stay outside `large_set` run
through the communication thread's blocking `MPI_Wait` on an envelope send
(`starpu_mpi_mpi.c:952`), not only through tests. `early_request`'s 9 are a real bug
([experiments/starpu](../starpu/README.md), "Correction of 4 Dec", the next commit);
`load_balancer`'s 2 have the same shape, but its untraced runs at the same limits pass (not
shown).

`report_diff.py` against main (bccc49f, `STRETTO_COMMIT` fixed for both) on the 503 corpus
traces of the last corpus run, the 16 idiom traces and the 84 golden traces, every mode: 1 809
comparisons, 0 differing. The unit tests pass in stretto-exp:24.04.
