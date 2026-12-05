# The paper's numbers about several threads, against the thread fixes

Checked 5 Dec 2026, paper `~/dev/stretto-paper` (its `generated/numbers.tex` is byte-identical
to `experiments/generated/numbers.tex` at 45402de).

The two fixes are 1544c79 (orientation in `threads.sender_orders`) and 56b8a47 (every
threshold in `report._profiles_generic`), both 6 Nov 2026, merged by 776515b on 22 Nov;
56b8a47 has 1544c79 as its parent. A CSV "postdates the fix" if
`git merge-base --is-ancestor <fix> <commit>` holds for both fixes, where `<commit>` is the
value of the CSV's `commit` column over its rows that are not superseded (`-dirty` and
`-unchecked` stripped). If a CSV has no commit column, `<commit>` is the commit that last
changed the file. Each macro used in `sections/*.tex` and `appendix/*.tex` was traced to its
CSV through `experiments/tables.py` and `experiments/campaign.py`. Hand-written numbers were
found by grepping the `.tex` files for thread subjects.

**Summary.** There are 45 thread macros in the paper text. 37 postdate both fixes: every
campaign cell of SLATE, PaRSEC, DLA-Future, Uintah, the L1+L lock replays and MPI-CorrBench's
OpenMP programs, plus StarPU-MPI's envelope series. 6 predate them: the 4 atomics numbers
(1 Nov) and the 2 line counts of the scans' fixes. 2 are partly before: the scan totals.
Only `nAtomicsHdfAltsBefore` and `nAtomicsHdfAltsGone` count predicted alternatives on ranks
with several chains, which the fixes can change, and no recheck covers those traces. The others
that predate the fixes are tracer timings, observed classes or patch sizes. In the evidence
table, the rows for the thread bugs postdate the fixes. Hand-written numbers are listed below
the table.

`docs/threads.md` §21 says the thread results "were not rerun". Two later steps supersede that
for most of them:

- the recheck of 23 Nov (`experiments/recheck`, rows at 8b4b344/83e2d3a) analysed each kept
  thread trace with the analysis before and after the fixes;
- the uniform campaign of 25-30 Nov (b4946e3, 4eda63f, ea6e64a) ran on the fixed code.

| macro | value | CSV | commit(s) | postdates fix | note |
|---|---|---|---|---|---|
| CampSlateSeriesOpenmpiWideTwoXTwoPlain | 39 | protocol/results/slate/series-openmpi.csv | b4946e3 (280 rows) | yes | untraced runs |
| CampParsecSeriesOpenmpiVpTwoMtPlain | 40 | protocol/results/parsec/series-openmpi.csv | b4946e3 (400) | yes | untraced runs |
| CampUintahOpenmpiNpFourNthreadsTwoPlain | 40 | protocol/results/uintah/series-openmpi.csv | b4946e3 (320) | yes | untraced runs |
| CampSlateTracedOpenmpiWideFourXOnePlainPredicted | 16 | protocol/results/slate/traced-openmpi.csv | b4946e3 (280) | yes | |
| CampSlateTracedOpenmpiWideFourXOnePlainClean | 16 | same | b4946e3 | yes | |
| CampParsecTracedOpenmpiVpTwoMtPlainClean | 40 | protocol/results/parsec/traced-openmpi.csv | b4946e3 (320) | yes | |
| CampParsecTracedOpenmpiVpTwoMtFourRanksPlainClean | 40 | same | b4946e3 | yes | |
| CampParsecReplayAfterConfirmed | 35 | protocol/results/parsec/replay-after.csv | 4eda63f (80) | yes | |
| CampParsecReplayAfterReplaysConfirmed | 61 | same | 4eda63f | yes | |
| CampParsecReplayAfterReplays | 80 | same | 4eda63f | yes | |
| CampSlateReplayAfterConfirmed | 7 | protocol/results/slate/replay-after.csv | 4eda63f (80) | yes | |
| CampSlateReplayAfterAlts | 40 | same | 4eda63f | yes | |
| CampDlafReplayAfterConfirmed | 0 | protocol/results/dlaf/replay-after.csv | 4eda63f (80) | yes | |
| CampDlafReplayAfterAlts | 40 | same | 4eda63f | yes | |
| AtomicsOverheadPct | 12 | experiments/atomics/overhead-dlaf-2048.csv | no column; 342428a (1 Nov) | no | wall time of the tracer, no analysis involved |
| nAtomicsDlafFixedThreadMax | 17 | experiments/dlaf/traced-atomics-off.csv | no column; 342428a (1 Nov) | no | observed classes (`2-thread-collective`, `2-thread-wait`). The two fixes act on predicted alternatives. The recheck retraced "DLA-Future's atomics campaign" (50 traces, 0 reports differ); it does not say whether the atomics-off arm was among them |
| nAtomicsHdfAltsBefore | 60 | experiments/subfiling/results-atomics.csv | no column; 342428a (1 Nov) | no | predicted L1 data-tag alternatives of a worker pool (several chains), which the fixes can change. The recheck compared 20 HDF5 traces of the thread work directories (0 differ), not demonstrably the 39 traces of this table |
| nAtomicsHdfAltsGone | 55 | same | same | no | as above |
| nScanProjects | 22 | experiments/\<project\>/scan-\*-runs.csv (29 files) | thread projects: GA 2373196, Smilei 2436eb9, Athena++ fdb1968, MADNESS 7fdfcb7, StarPU bf6fbd8 (1-2 Nov); AMReX db32b41; the rest db32b41, 07216fc, 6dc71fc-dirty, 5a3b040-dirty (1-3 Dec) | partly | a count of projects, independent of the analysis |
| nScanTraces | 6 831 | same | same | partly | counts traced runs, independent of the analysis; the analyses of the 5 thread projects before the fixes stand behind the "No race" sentence (see below) |
| nScanFixLinesMin | 2 | ga/nbtest-progress.patch, smilei/envelope-gil.patch, starpu/large-set-dump.patch | 8a92977, 55e9d01, 490410c (1-2 Nov) | no | patch sizes; the hangs were located by observed findings |
| nScanFixLinesMax | 15 | same | same | no | as above |
| nScanStarpuEnvHang | 20 | experiments/starpu/eager-confirm-openmpi.csv | plain rows `unknown` (80), fix rows 5a3b040-unchecked (80); file added 0498fe0 (3 Dec) | yes (file) | untraced runs; the counted plain rows have no commit |
| nScanStarpuEnvRuns | 20 | same | same | yes (file) | as above |
| nScanStarpuEnvFixLines | 12 | experiments/starpu/fix-envelope-wait.patch | 0498fe0 | yes | patch size |
| CampLocksFindings | 50 | protocol/results/locks/replay.csv | 4eda63f (100) | yes | |
| CampLocksConfirmed | 36 | same | 4eda63f | yes | |
| CampLocksReplays | 100 | same | 4eda63f | yes | |
| CampLocksReplaysConfirmed | 63 | same | 4eda63f | yes | |
| CampOMPOPrograms | 103 | protocol/results/corrbench-openmp/openmpi-\*.csv | b4946e3 (every file) | yes | |
| CampOMPOErrors | 59 | same | b4946e3 | yes | |
| CampOMPOStrettoFoundMin, Max | 20, 23 | openmpi-stretto-traced.csv | b4946e3 (2 060) | yes | |
| CampOMPOStrettoFPMin | 3 | same | b4946e3 | yes | |
| CampOMPOMustTsanFoundMin, Max | 23, 31 | openmpi-must-1.11.2-tsan.csv | b4946e3 (1 030) | yes | MUST, not Stretto |
| CampOMPOMustTsanFPMin, Max | 5, 6 | same | b4946e3 | yes | MUST |
| CampOMPOSignMustStretto, Other, P | 15, 17, 0.86 | openmpi-stretto-traced.csv, openmpi-must-1.11.2-tsan.csv | b4946e3 | yes | |
| CampOMPMStrettoFoundMin, Max | 17, 22 | mpich-stretto-traced.csv | b4946e3 (2 060) | yes | |
| CampOMPMMustTsanFoundMin, Max | 17, 21 | mpich-must-1.11.2-tsan.csv | b4946e3 (1 030) | yes | MUST |
| (generated/evidence.tex) rows SLATE, DLA-Future, PaRSEC, Uintah | 7/0/33, 0/0/40, 35/0/5, -- | results/evidence/evidence.csv | 7786211 (3 Dec) | yes | built from the campaign's tables |

The four rows with two values hold two macros each and the Sign row three, so the table counts
45 macros.

Macros traced and found not to be about threads: `nEsix*` and `nReadsEsix*` come from
e6_checker_vs_explorer.csv and e6_reads_\*.csv at 415a6ed-dirty (23 Oct). That commit predates
the analysis of several threads (ec87793 is not its ancestor), so those traces have one chain
per rank. `CampRaw*`, `Triage*` and `CampOverhead*` cover only `campaign.BUGS`, which has no
thread subject. `nRecheck*` covers subjects that have no thread subject either. `nTsanLCfound`
counts MBB's local-concurrency errors.

## Hand-written thread numbers with no macro

| text (file) | number | source | postdates fix | how checked |
|---|---|---|---|---|
| "of 40 untraced runs", "of 40" (twice), "Of 40 sampled PaRSEC alternatives" (evaluation.tex RQ7) | 40 | N of RULE.md; the 40 alternatives equal `CampParsecReplayAfterAlts` = 40, a macro the paper does not use | yes | numbers.tex; the campaign CSVs above |
| DLA-Future "swaps tiles in all 40 runs of each of its five configurations" | 40, 5 | protocol/results/dlaf/series-openmpi.csv, b4946e3 | yes | tallied: 5 plain cells with 40/40 observed-reported, 2x2-offset-jitter (control) 0/40, fixed 0/40 |
| "reports DLA-Future's in every traced run, each of which went wrong; no trace of a fix or a control has a finding" | every | protocol/results/dlaf/traced-openmpi.csv, b4946e3 | yes | tallied outcomes: 3 plain cells 40/40, the fixed cells and controls 0/40 (outcome column only, not the findings column) |
| MUST-vc: "flag SLATE in every run", PaRSEC, "DLA-Future fails ... in every run", Uintah hangs | every | protocol/results/mustvc/\*.csv, b4946e3 and ea6e64a | yes | commit columns; MUST-vc, not Stretto |
| "three programs labelled correct that deadlock natively ... which L1+L reports" | 3 | experiments/mustvc/hangs.csv, hangs-ompi.csv (549036d, 31 Oct, untraced); Stretto's side in stretto-micro.csv (549036d), rechecked in stretto-micro-recheck.csv (8b4b344, 22 Nov) | partly | commit columns; the README's recheck section lists the differing traces, and none of the three is among them |
| "Four bugs", "three new races", "two of them also from runs that came out right", "forced replays confirm PaRSEC's" (abstract, intro, conclusion, RQ7) | 4, 3, 2 | results/evidence/evidence.csv, 7786211 | yes | file rows: SLATE 79/80, DLA-Future 120/120, PaRSEC 80/80 revealed; fix 0 |
| Blind scans: "No race", "three deterministic hangs", "seven new latent deadlocks" | 3, 7 | the scans above; the hangs are `SCAN_FIXES` in tables.py (GA, Smilei, StarPU large_set); the seven are the ledger's new rows in docs/findings.md (Zoltan, Zoltan2, LAMMPS, SPARTA, SPPARKS, LIGGGHTS, StarPU's envelope wait, of which only StarPU's involves threads) | partly | The 5 thread scans predate the fixes. The 23 Nov recheck finds no differing report on GA, Smilei and Athena++ where both analyses finish; 12 GA `threadsafec` traces exceed 3 h in both and were not compared. MADNESS and StarPU-MPI were not rechecked (traces deleted) |
| proofs.tex: the 64-byte monotonicity witness, "feasible at B=0, infeasible at B=1 ... from B=64" on random programs | 64, 1 | the fix's own investigation: docs/threads.md §21 and the unit test `C_Monotone` | is the fix | read |
| proofs.tex: L1+L "within 400 states" | 400 | `locks.SEARCH_BUDGET = 400` (analysis/stretto/locks.py:33) | code constant | grep |
| (not in the paper) e6_locks | - | results/e6_locks.csv has no commit column; last changed 5fdd932 (30 Oct) | no | §21 reports a rerun on 6 Nov with no unsound claim, not committed as a table |

## What would need rerunning

- HDF5 Subfiling with atomics (`nAtomicsHdfAltsBefore`, `nAtomicsHdfAltsGone`): analyse the 39
  traces of `experiments/subfiling/results-atomics.csv` again with the current analysis, or
  trace them again if they are gone.
- The MADNESS and StarPU-MPI blind scans: their predicted findings on ranks with several chains
  have not been checked after the fixes, as experiments/recheck/README.md itself says. They stand
  behind "No race" but behind no macro.
- Optional: DLA-Future's atomics-off traces (`nAtomicsDlafFixedThreadMax`). The value is an
  observed count, which the two fixes do not touch, but its commit predates them.
- Optional: GA's 12 `threadsafec` traces, not compared in the recheck.
- Bookkeeping: the plain rows of `starpu/eager-confirm-openmpi.csv` have commit `unknown`, and
  several non-thread scan CSVs carry `-dirty` commits (gslib, p4est, parmetis, petsc-suite,
  sparta, trilinos). Both break the rule of 5 Dec that every commit is clean.

## Update of 6 Dec 2026: the six macros that predated the fixes

- `nAtomicsHdfAltsBefore`, `nAtomicsHdfAltsGone` (and the other HDF5 atomics macros).
  - **Rerun** at da3b9af with `experiments/subfiling/atomics.sh`: 39 new traces, table
    `results-atomics-6dec.csv`, which `tables.py` now reads. New values:
    `nAtomicsHdfAltsBefore` 3 (was 60), `nAtomicsHdfAcrossBefore` 0 (was 56),
    `nAtomicsHdfAltsAfter` 5 (unchanged), `nAtomicsHdfAcrossAfter` 0, `nAtomicsHdfFixAfter` 0, and
    `nAtomicsHdfAltsGone` 0 (was 55).
  - **The analysis fixes are not the cause.** On the same traces the analysis before the fixes
    (2971d7d) and the current one give equal counts: 70 and 70 on traces of the 1 Nov tracer,
    3 and 3 on traces of the current tracer.
  - **The tracer is.** The change comes from its lock fix of 2 Nov, 04d9f71, found by bisection
    (`experiments/subfiling/tracer-bisect-6dec.csv`).
  - **Consequence for the paper:** the HDF5 sentence of the atomics evaluation (60 before, 5
    after, 55 gone) no longer holds. With the current tracer, recording the atomics removes
    nothing at HDF5.
- `nAtomicsDlafFixedThreadMax` (17): unaffected.
  - It counts observed findings (`threads.observed_findings`). These are read from
    happens-before (`threads.concurrent`) and use neither code path that the fixes change: the
    orientation in `thread_edges` and `sender_orders` of 1544c79, and the profiles of
    `report._profiles_generic` of 56b8a47 (`git diff 1544c79^ 56b8a47`).
  - The recheck of 23 Nov found 0 differing reports on DLA-Future's retraced atomics campaign
    (50 traces).
- `AtomicsOverheadPct`: unaffected. It is the tracer's wall time, and no analysis is involved.
- `nScanFixLinesMin`, `nScanFixLinesMax`: unaffected. They are line counts of patches.
