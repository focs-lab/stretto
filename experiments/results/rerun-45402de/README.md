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
