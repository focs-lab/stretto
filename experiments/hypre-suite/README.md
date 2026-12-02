# hypre master: the regression suite

A blind scan of 3 Dec 2026, a declared addition after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): the
shipped tests are traced and analysed first, the findings committed (the pre-registration), and
only then is the communication code read at the reported sites. The reason to look here: the
HYPRE 3.2.0 ParaSails bug ([experiments/hypre3](../hypre3)) was found by reading toward one
solver; the regression suite reaches the others (BoomerAMG options, ILU, FSAI, AMS, the
structured solvers), and hypre takes messages with `MPI_ANY_SOURCE` in its data exchange and
assumed partition.

hypre master 5249ac9 (30 Nov 2026), autotools build, gcc 13, Open MPI 4.1.6, no Fortran, with
the suite's drivers (`build.sh`, image of
[experiments/container/Dockerfile.scan](../container/Dockerfile.scan)). hypre calls MPI through
thin wrappers (`utilities/mpistubs.c`), so every call site would be the wrapper's; the build is
link-time optimised (`-flto`), which inlines them, and the tables name each site by the first
frame of addr2line's inline chain outside the wrappers (`../scan_tables.py --obj`). Ran on apollo,
CPUs 4-11,36-43, in place of a-p13, whose disk was full that day.

What was read before the pre-registration: `src/test/runtest.sh` (how a job file runs and how
its check script is called), the job files `TEST_*/*.jobs` (the commands), `test/Makefile`'s
targets, `configure --help`, the wrapper `hypre_MPI_Iprobe` in `utilities/mpistubs.c` (to see
why the sites were the wrapper's), and what the analysis and `stretto sites` print.

## Blind scan (pre-registration)

**What ran.** `scan.sh`, 3 Dec 00:45-01:50 +08 (two runs again at 02:04, below): every `mpirun`
line of the job files of `TEST_ij`, `ams`, `lobpcg`, `error`, `struct`, `sstruct`, `structmat` and
`sstructmat` at 2 to 8 ranks, traced once at its own process count from one copy of the test
directory per suite, and analysed at L1 (`--no-order --no-sp`); then each job file's check script
on the traced outputs. 862 runs: `ij` 322 of its 406 lines, `ams` 13 of 13, `lobpcg` 63 of 63,
`error` 9 of 9, `struct` 134 of 205, `sstruct` 241 of 400, `structmat` 64 of 133, `sstructmat` 16
of 32 (the rest run on 1 rank or on more than 8). Tables:
[scan-openmpi-runs.csv](scan-openmpi-runs.csv) (per run: its directory and job, ranks, exit
status, trace size, report status and findings) and
[scan-openmpi-sites.csv](scan-openmpi-sites.csv) (per run, site and class; `--no-tags`). The
traces were analysed at 07216fc.

Deviations: skipping the one-rank lines leaves out the runs that write the input files of later
lines of `TEST_ij/io.jobs` and `TEST_sstruct/io.jobs`, so 6 of those runs crash reading a missing
file (exit 139 or 255; `abort` and `2-blocked` in their reports); and the check scripts, which
compare with the saved outputs exactly and expect the skipped outputs, complain in most job files,
so they are no oracle here. Two runs of `struct/emptyproc` (6 and 7 ranks) were stopped by the
trace-size guard while their ranks were still writing (the trace directory holds more during the
run than after it); run again at 02:04 with a larger guard, they finish (186 and 147 MB). One run
(`ij/solvers`, 8 ranks) left a 405 MB trace, above the analysis bound, and is not analysed.

**The runs.** 856 of 862 exit 0; 849 reports degraded only by `--no-order`, 12 complete, 1 not
analysed.

**Findings, by site.**

| # | Site | Class | Runs (of 862) | Per run |
|---|---|---|---|---|
| H1 | `hypre_DataExchangeList`, `utilities/exchange_data.c:324` (a probe, the contact messages) | `probe-alt` (another sender's message of the same tag), `probe-flip`, `probe-unflip` | 719, 813, 849 | 1-11 106 |
| H2 | `hypre_DataExchangeList`, `utilities/exchange_data.c:413` (a probe, the responses) | `probe-alt`, `probe-flip`, `probe-unflip` | 358, 712, 542 | 1-4 766 |
| H3 | `hypre_LocateAssumedPartition`, `parcsr_mv/par_csr_assumed_part.c:259` (a receive from any source, tag 17) | `1f` (another sender of the same shape) | 87 | 1-151 |
| H4 | the six `io` runs that read a missing file | observed `abort`, `2-blocked` (the ranks left waiting for the one that crashed) | 6 | - |

H1 and H2 together: 771 879 findings in 855 of the 861 analysed runs. The probes' and the messages'
tags are always equal (1 000, 2 000, 3 000, 4 000 or 5 000 at both sites); no finding pairs a
probe with a message of another tag. Nothing is observed to need buffering (no `2-buffering`).

**Questions for the reading.** H1, H2: can a probe of one `hypre_DataExchangeList` call take a
message of the next call made with the same tag (the pattern of the 3.2.0 ParaSails bug), or does
each call finish only when every rank has received its messages; are contacts and responses
stored by their source? H3: does the assumed partition store what it receives by source, and do
consecutive calls stay apart (this site was shown safe for MGR on 26 Oct)?

## Files

`build.sh`, `scan.sh`, and the tables named above.
