# RQ1 to RQ4 rerun at one clean commit (5 Dec 2026)

The audit of 5 Dec found the tables behind RQ1 to RQ4 at `415a6ed-dirty` and `8ec4e74-dirty`
(`python3 experiments/provenance.py --audit`, artifact/README.md "Tables without a clean commit").
`artifact/reproduce.sh rq1 rq3 rq4 rq2` ran on apollo from a copy of 45402de (main) without
.git, with COMMIT and COMMIT.files written from that commit (every row says `45402de`), CPUS
4-11,36-43, JOBS=4, PREFIX=evalfix, MACHINE=apollo, the images already on the host
(`stretto-exp:24.04`, `mbb-must:latest`, `stretto-must:1.11.2`, MPI-PRV's by digest), the inputs
fetched by `third_party/fetch.sh corpora apps npb`.

`results/` holds the tables RQ1, RQ3 and RQ4 rewrote, kept apart from the committed ones, which
they do not replace (RQ1's claims fail, below). `logs/` holds the claims checks against the
paper's numbers of 45402de (`claims-rq*.log`; `~` a count that depends on the runs, `!` one the
inputs fix) and the unit tests of the corpus step. RQ2 (MUST 1.9.2 and 1.11.2, stress, guard,
repetitions, NINJA, MPI-PRV; about 20 hours) was still running when this was committed.

Times on 8 cores beside other jobs: the corpus step 1 h (build and unit tests 8 min, MBI 21 min,
MPI-BugBench 30 min), RQ1 4.3 h (E6 10 min and with read bounds 25 min, E3b 30 min, AMG and
Nekbone 3.3 h), RQ3 30 min,
RQ4 seconds (E3; E3b kept from RQ1).

What differs:

- **The corpus step's unit tests**: 1 of 716 failed (`test_buffers.Replays.test_38_openmpi`: a
  guard replay at the 3 999-byte side of a 4 000-byte boundary came out `changed`, expected
  `intact`), which makes `run_remaining.sh` exit 1 after MBI and MPI-BugBench ran in full; the
  corpus marker was then written by hand (`~/evalfix/rq6e-resume.sh`) so that the later targets
  did not rerun it. At the branch's head the same suite passes (716, 52 skipped).
- **RQ1, claims that fail**: `nEsixUnsound` 0 -> 36 and `nEsixLdeadUnsound` 0 -> 8 (and with read
  bounds 0 -> 72 and 0 -> 16). Every one is on a multithreaded idiom (`15_threads_*` to
  `51_threads_*`, `34_omp_tasks_one_tag`, `45_omp_tasks_lock_roles`), which the committed E6 table
  of 22 Oct predates; E6's explorer runs each rank as one straight-line program, which a rank with
  several threads is not. A guess, not checked: the comparison is out of its scope there, not the
  check unsound. Nekbone's sampled replays: 28 of 30 with pins not matched (replays and controls
  finished; their traces, over 1 GB, not judged), AMG 1 of 30; on 22 Oct all matched. Not
  explained. `nValidMBISamePins` 75 -> 40 and `nValidReadsSamePins` 67 -> 45: the replays of
  `experiments/results/valid/` (22 Oct) are compared with a new corpus run whose alternatives
  differ. Two numbers the inputs fix differ, `nValidMBICommitted` 76 -> 73 and
  `nValidReadsCommitted` 67 -> 63, for the same reason.
- **RQ1, counts that move**: E6 pairs 824 -> 868 (traces 197 -> 208, the new idioms), MBI replays
  74 -> 71 findings, 60 -> 61 confirmed, 14 -> 10 inconclusive, 0 not confirmed.
- **RQ3**: every claim holds; E2 traces 517 -> 556, alternatives 154 -> 176.
- **RQ4**: every claim holds; per-level counts move by one or two programs (MBI L1+SP 11 -> 10
  programs; read bounds' moved programs 11 -> 10).

## The differences explained (5 Dec 2026, later; declared additions)

`rerun_*.csv` are the rerun's own tables these rest on (E6 and E6 with read bounds, the AMG and
Nekbone samples, MBI's and the read bounds' replays, MBI's corpus table), copied from apollo.
The other tables here are new, each with its commit. Each item, its verdict, its fix and the new
numbers ([docs/findings.md](../../../docs/findings.md), "Rerun at one clean commit"):

1. **E6 on threaded idioms**: a defect of E6's comparison (its single-path explorer gives each
   chain a program of its own, to which no message is addressed), not of the check. Amendment,
   dated 5 Dec 2026 (experiments/RUNBOOK.md, E6): traces of several chains are judged by the
   explorer of several threads, and those outside its fragment are rows `out of scope` that
   name the reason. `e6_checker_vs_explorer.csv`, `e6_reads_never.csv`
   and `e6_reads_random.csv`: `run_remaining.sh e6 e6reads` at a42d3a5 on a-p13 (CPUs
   16-19,56-59), on the rerun's own traces (`traces/`, `experiments/results/{mbi,mbb}/*/trace`
   copied from apollo). 868 pairs, 0 unsound, 25 contained deadlocks confirmed
   and 0 not; the 832 single-chain rows are the rerun's; of 36 threaded pairs 24 are compared
   (all accepted, all realised) and 12 out of scope (idioms 16, 17: a probe; 47: a created
   communicator). With read bounds 0 unsound in 1 736 pairs, 294 contained deadlocks confirmed
   and 0 not.
2. **Nekbone's sampled replays**: a defect of the replay check (the report lines of oversized
   replays were read from mpirun's merged stderr, which cuts lines apart). Fixed by per-rank
   report files (bcad2a1). `nekbone_pinlog.csv`: the rerun's 30 alternatives replayed at a42d3a5
   on a-p13 with the rerun's trace (`FROM_CSV=<rerun_nekbone_replay_sample.csv>
   SAMPLE_OUT=<nekbone_pinlog.csv> experiments/nekbone/run.sh sample`). 30 of 30 matched their
   pins and finished, and so did their 30 controls (the rerun: 2 and 1 matched); every replay
   trace is still over the 200 MB a trace is read to, so none is judged as a run of the program
   (as in the rerun).
   `amg_pinlog.csv`: the same for AMG's 30 (`replay_sample.py --sample 30 --timeout 600
   --from-csv <rerun_amg_replay_sample.csv> --out <amg_pinlog.csv> experiments/results/amg/trace8
   8 study/apps/AMG/test/amg -P 2 2 2 -n 16 16 16 -problem 1`, the rerun's trace). 29 of 30
   matched, 30 finished, 30 controls matched and finished, all 60 runs of the program. The
   rerun's unmatched flip now matches; another flip, `iprobe(1, 29293)`, does not.
   `amg_flip_repeat.csv`: the two flips, 5 times each (the same command with the two rows,
   `--repeat 5 --keep-output`): 5 of 5 and 3 of 5 matched; in the other 2 the library reports
   "flip pin key=2509 unused" (the flipped call is named by the count of the rank's earlier
   calls other than failed polls, which differed). A limit of flip replays, not fixed.
3. **`nValid{MBI,Reads}Committed`**: run-to-run variation of the corpus run, which the claims
   check wrongly counted among the numbers the inputs fix (fixed, 49aadbd). `mbi_variation.csv`
   (`experiments/run_variation.py experiments/results/rerun-45402de/rerun_mbi.csv`, af91b47): 12
   programs differ, 11 of them already vary among the ten traced runs of `reps/`.
4. **`test_38_openmpi`**: not flaky; the container's single copy decides idiom 38's outcome below
   the limit (apollo: "changed", the experiment machine: "intact", 10 of 10 each). The test now
   expects the mode's outcome (94b60f3). The unit tests at a42d3a5 on a-p13 (`run_remaining.sh
   tests`): 752, 18 skipped, all pass.

**E6 taken from here (6 Dec 2026).** The tables `e6_checker_vs_explorer.csv`, `e6_reads_never.csv` and
`e6_reads_random.csv` of this directory, at the clean commit a42d3a5, replace those of 22 Oct in
`experiments/results/`: they cover every trace of the corpus, the threaded idioms included, and
name a clean commit. 868 pairs, 0 unsound; with read bounds 1 736, 0 unsound.
