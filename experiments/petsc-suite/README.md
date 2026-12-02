# PETSc main: a sample of its own test harness

A blind scan of 4 Dec 2026, a declared addition after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): PETSc's
tests are run by its own harness, every `mpiexec` call traced, the traces analysed, the findings
committed (the pre-registration), and only then is the code read at the reported sites. PETSc
3.26's own wildcard sites were shown safe on KSP ex2's traces in October
([experiments/petsc](../petsc)); this samples the harness beyond that.

PETSc main 9a50b67 (2 Dec 2026), C only, no Fortran, no downloads, Ubuntu's BLAS and LAPACK,
gcc 13, Open MPI 4.1.6, `-O2 -g1`, shared libraries (`build.sh`, image of
[experiments/container/Dockerfile.scan](../container/Dockerfile.scan)). PETSc calls MPI through
inline wrappers (`MPIU_Send`, `MPIU_Recv` in `include/petscsys.h`); the tables name each site by
addr2line's inline chain outside that header (`../scan_tables.py --obj ... --skip`). Ran on
apollo, CPUs 4-11,36-43. What was read before the pre-registration: `configure --help`,
`config/petsc_harness.sh` and `config/gmakegentest.py` (how the harness calls mpiexec), a `grep`
listing the source files that use wildcards or probes, the counts of tests per search pattern,
and what the analysis and `stretto sites` print.

## Blind scan (pre-registration)

**What ran.** `scan.sh`, 3 Dec 03:36-04:44 +08: the harness (`make -f gmakefile test`, 3 tests at
once) on `vec_is_ao_tests*`, `vec_is_utils_tests*`, `vec_is_sf_tests*`, `sys_tests*`,
`ksp_pc_tests*` and 120 of the 832 `mat_tests*` drawn with seed 20261204
([searches.txt](searches.txt)), every `mpiexec` call traced (`mpiexec` of this directory,
through `PETSCMPIEXEC`): 639 calls ([calls-openmpi.csv](calls-openmpi.csv): the call, its test
directory, ranks and command); the 291 on 2 to 7 ranks analysed at L1 (`--no-order --no-sp`; 600
seconds each after the first 63, which had 1 800). Tables:
[scan-openmpi-runs.csv](scan-openmpi-runs.csv), [scan-openmpi-sites.csv](scan-openmpi-sites.csv),
[cycles-openmpi.csv](cycles-openmpi.csv). Analysis of 5a3b040 (the poll fix).

**The runs.** The harness reports 1 330 `ok` lines and no `not ok`. 281 analyses finished, 8 ran
past their limit (all `mat/tests` ex23), 2 ended with the finding below.

**Findings, by site.**

| # | Site | Class | Calls (of 291) | In all |
|---|---|---|---|---|
| T1 | `PetscCommBuildTwoSided_Allreduce` and `_RedScatter`'s receives (`src/sys/utils/mpits.c:163`, `:207`) | `1f` | 131, 1 | 17 724, 12 |
| T2 | `PetscGatherMessageLengths`, `_Private` and `2` (`src/sys/utils/mpimesg.c:107`, `:185`, `:258`) | `1f` | 46, 53, 2 | 4 278, 399, 6 |
| T3 | `AOMap_MemoryScalable_private` and `AOCreateMemoryScalable_private` (`src/vec/is/ao/impls/memscalable/aomemscalable.c:157`, `:323`), `MatCreateSubMatrices_MPIDense_Local` (`src/mat/impls/dense/mpi/mmdense.c:158`) | `1f` | 2 each | 63, 72, 36 |
| T4 | `PetscCommBuildTwoSided_Ibarrier` and `PetscCommBuildTwoSidedFReq_Ibarrier`'s probes (`mpits.c:99`, `:367`), `sys/tests` ex8 with `-build_twosided ibarrier` | `probe-alt`, flag flips | 1 | 4 + 16 at each |
| T5 | `MatGetRowMaxAbs_MPISBAIJ`, `src/mat/impls/sbaij/mpi/mpisbaij.c:3046`, a receive from any source with any tag | `1b` | 12 (all `mat/tests` ex75) | 12 |
| T6 | `mpisbaij.c:3037` (standard-mode sends of 120 or 200 bytes) and `:3046` | observed `2-buffering`: the observed run deadlocks below an eager limit of 120 (`-bs 3`) or 200 bytes (`-bs 5`): rank 0 sends to 1 and then to 2, rank 1 to 2 and then receives, rank 2 receives twice from any source, and in the observed run rank 2 took rank 0's message first | 2 (`mat/tests` ex75 `-prob 1`, 3 ranks) | 1 each |

**Questions for the reading.** T6: which routine sends with a blocking `MPI_Send` before its
wildcard receives, and does an untraced run hang when the library buffers nothing? Since rank 2's
receives take any source, it could take rank 1's message first and release the chain; is the
deadlock then only the observed matching's, not the program's? T1-T5: are the messages taken
from any source stored by source, with a tag of their own per call?

## Verdicts (after the pre-registration, 90bdd03)

Read from 04:50 +08 on 4 Dec: `src/sys/utils/mpits.c:70-170`, `src/sys/utils/mpimesg.c:95-115`,
`src/vec/is/ao/impls/memscalable/aomemscalable.c:150-160`, `src/mat/impls/dense/mpi/mmdense.c:150-160`
and `src/mat/impls/sbaij/mpi/mpisbaij.c:2985-3055`.

| # | Verdict | Why |
|---|---|---|
| T1-T4 | harmless by design | each call takes a fresh tag on PETSc's inner communicator (`PetscCommDuplicate`, `mpits.c:82`, `:144`), counts its messages (an `MPI_Allreduce` of the flags, `:155`) or ends with the `Ibarrier` consensus, posts its wildcard receives before its sends and stores what each brings by its status's source (`franks[i] = statuses[i].MPI_SOURCE`, `:167`) or by the index the message carries |
| T5 | harmless by design | `MatGetRowMaxAbs_MPISBAIJ` takes one message from each lower rank, from any source with any tag, and folds it into the row maxima with `max`, in any order |
| T6 | **false alarm, the tool's known one for cycles through wildcard receives** (docs/findings.md, defects: MADNESS's and GA's shape) | rank r sends to every higher rank with a blocking `MPIU_Send` (`mpisbaij.c:3037`) and then receives from every lower rank from any source (`:3046`); the sends go up the ranks only, so the highest rank only receives and the chain always moves. Without buffering, rank 2's first receive takes rank 1's message (rank 0 is still waiting for rank 1), which the observed matching did not; the observed matching is not realisable below 120 or 200 bytes, but the program does not deadlock. Untraced at 0 eager bytes (`eager.sh`, [eager-openmpi.csv](eager-openmpi.csv)): 10 of 10 runs pass, and 10 of 10 at the defaults |

No bug found. The scan was a sample: five groups and 120 of the 832 Mat tests.

## Re-check after the wildcard-cycle fix (4 Dec)

T6 is the case that led to the fix of the observed `2-buffering` class for cycles through
wildcard receives (cd2fbbf, docs/model.md section 4). The 24 ex75 tests were traced again
(`SEARCH="mat_tests-ex75*"`, `SAMPLE="mat_tests-ex75* 0"`, `KEEPMB=400`, same build of 9a50b67);
in two of the 12 runs on 3 ranks (`-bs 2 -prob 1`, `-bs 3 -prob 1`) rank 2 again took rank 0's
message first. `experiments/report_diff.py` (analysis of main, 6dc71fc, against cd2fbbf,
`STRETTO_COMMIT=compare`, `--no-sp`, [report-diff-ex75.txt](report-diff-ex75.txt)): those two
runs differ in all three modes and no other does. Before, `2-buffering` below 80 or 120 bytes;
after, no finding and the note "the observed matching is realisable only from B=80; at B in
0,4,12,16 an alternative at a wildcard receive on the cycle is realisable (recv(2, 37) ... <-
send(1, 69) ...), so the run need not deadlock there", which is what the untraced runs at 0 eager
bytes showed (10 of 10 pass).

## Files

`build.sh`, `mpiexec`, `scan.sh` (`ANALYSE_ONLY=1` analyses the traced calls), `searches.txt`,
`eager.sh`, `report-diff-ex75.txt`, and the tables named above.
