# Tracer and analysis cost (5 Dec 2026)

A systems audit of 5 Dec 2026 found the tracer slow per call and the analysis slow and large on
big traces: the tracer did a `malloc`, took the global lock and called `fflush` (a `write(2)`)
for every record, so a call cost microseconds and the small NPB kernels ran 5 to 7 times slower
under it (E4, `npb_slowdown` of `experiments/results/e4/e4.csv`); the analysis ran in one Python
process at about 1.7 kB per record (NPB LU at 256 processes: 102 GB and 2 174 s; AMG at 256
unfinished after 12 h; NPB MG 2.4.1 roughly quadratic, 5 908 s at 256). Three changes, each
measured here against the base commit 45402de. A declared addition after the uniform campaign:
no committed cell of the campaign changes.

1. **Tracer** (13e09a6, `tracer/mpitrace.c`, section "trace writer"). The rank's file is mapped a
   window at a time (64 KiB, doubling up to 8 MiB, allocated with `posix_fallocate`), and the
   `fflush` that ends each record copies into the mapping instead of calling `write(2)`; a record
   is built in the caller's frame unless it outgrows 512 bytes. A copied byte is in the page
   cache at once, so a run killed by any signal, SIGKILL included, keeps every record written
   before the kill, as with a `write(2)` per record: the harness reads an unpaired `begin` as the
   call a rank was blocked in (`stretto.trace._fold_begins`). The file is cut to its records at
   `MPI_Finalize`, `MPI_Abort`, `exit`, and on the signals that end a process (the timeout's
   SIGTERM, SIGINT, SIGHUP, SIGQUIT, SIGABRT, SIGBUS, SIGFPE, SIGILL, SIGSEGV, SIGXCPU), whose
   own action follows; after SIGKILL (or `_exit`) the window's zero tail stays, and the loader
   drops it. `STRETTO_TRACE_MMAP=0` keeps the plain writer. The record format is unchanged.
2. **Analysis workers** (2a8858a, `stretto analyze --workers N`, or `STRETTO_WORKERS`). The
   alternatives, probes and completion orders, and then the deadlocks contained in the
   alternatives' horizons, are judged in N forked processes; each item returns its profile and
   what it added to the shared state, taken in item order, so the report is the same for every
   N. Default 1; the count is always explicit. A worker ends on SIGTERM whatever handler it
   inherited (a pool inside a process that catches SIGTERM once hung in its `terminate`).
3. **Loader memory** (303b3d9, `stretto.trace.load`). A rank's lines are parsed by one
   `json.loads` (shared key strings) and folded at once, so the begin records of all ranks are
   never alive together.

## Checks

- **Record format.** `tests/test_tracer_writer.py` traces one program with the mapped writer and
  with `STRETTO_TRACE_MMAP=0` (3 ranks, 20 000 exchanges and a 160 000-byte payload record each,
  so several windows and a record larger than the stream's buffer): the files are equal byte for
  byte once the site records' addresses (address randomisation) are reduced to their offsets.
  Every idiom (53) traced with the base tracer and with the new one, Open MPI and MPICH builds,
  addresses masked the same way (the tracer before its last two guards, for forked children and
  an empty extension, which write nothing): 87 of 106 trace pairs equal. The 19 others are idioms whose
  traces differ between two runs of the base tracer (Open MPI 11, 28, 32, 35, 39, 40, 44, 46;
  MPICH 11, 28, 32, 39, 40, 44, 46, and 25, 35, 45, whose first two base traces agreed and whose
  6 further base runs gave 2 or 3 distinct traces among the 8), and MPICH's 42, a
  thread polling a flag every 10 ms under a mutex while the other waits 50 ms: the new trace has
  one more polling critical section, a matter of the tracer's speed (8 base runs agreed).
- **Killed runs.** The same test kills the ranks inside a receive that nobody serves: with
  SIGKILL every record up to each rank's `begin` is in its file, followed by zero bytes, and the
  loader reports the three blocked receives; with SIGTERM the file ends after the `begin`; a
  rank that calls `exit` without `MPI_Finalize` leaves its file cut after its last record.
- **Reports.** `tests/test_workers.py`: the reports (JSON and text, rejected alternatives
  included) with 2 and 3 workers equal those with 1 on the golden traces, 12 of E6's random
  programs (indexed, generic and full-profile checks) and 8 random probe runs, and so do the
  cross-check's records; a pool in a process that catches SIGTERM itself ends.
  `experiments/report_diff.py` against 45402de (`STRETTO_COMMIT` fixed for both), every mode
  (text, `--json`, `--full-profile --json`): the 603 corpus, idiom and golden traces of the gate
  of 3 Dec, 1 809 comparisons with one worker and 1 809 with `STRETTO_WORKERS=4`, and with
  `--no-sp` 100 of E6's random programs and 100 random probe runs (`--synthetic`), 600
  comparisons with four workers: none differing. The text reports of the scaling traces below
  equal the base's at every worker count. The analysis code of those gates is that of
  2a8858a and 303b3d9 except the SIGTERM guard of the pool, added after them.
- **Unit suite** (stretto-exp:24.04, tracer and replay library built): 720 tests at 13e09a6,
  726 at 2a8858a and 728 at 303b3d9, all passing, 52 skipped each (programs not built here; the
  writer tests failed once when two suites ran at the same time, whose Open MPI shared-memory
  files collide across containers with the host's IPC namespace, and passed alone).

## Tracer cost

`tracer_overhead.sh` on a-p13, in stretto-exp:24.04 on CPUs 16-19,56-59 (8 hardware threads;
another lane's container, `quirky_cerf`, held 16-23 and ran about two threads' worth of work
throughout, so runs on these CPUs were not alone), MPICH builds launched with Open MPI's
`mpirun`, every program plain, under the base tracer (45402de) and under the new one (13e09a6),
interleaved. Leg A ran 5 Dec 08:35-09:21Z (a-p13 clock): repetitions 1 to 3 whole, repetition 4
up to `cg.A` at 4 processes. **Void rows:** the host's disk filled at 09:21Z (another lane's core
dumps), and from `mg.S` at 4 processes on, the rest of repetition 4 and all of repetition 5 of
`tracer.csv` failed (`rc=1`, or no timer in the output; 77 rows); `summarise.py` leaves them out.
Repetitions 4 and 5 ran again whole, 11:55-12:21Z, in `tracer-reps45.csv` (its `rep` 1 and 2).
Medians over the valid repetitions (5 or 6):

| program | np | reps | wall ratio base / new | bench ratio base / new | us/call base / new | MB/rank/s base / new | calls/rank |
|---|---|---|---|---|---|---|---|
| cg.A | 2 | 6 | 1.01 / 1.01 | 1.05 / 1.02 | - | 1.9 / 1.9 | 5054 |
| cg.A | 4 | 6 | 1.01 / 1.00 | - | - | - | 5054 |
| cg.A | 16 | 5 | 1.00 / 1.01 | 1.00 / 0.99 | - | 0.2 / 0.2 | 8846 |
| cg.S | 2 | 6 | 1.01 / 1.00 | - | - | - | 5054 |
| cg.S | 4 | 6 | 1.01 / 1.01 | - | - | - | 5054 |
| cg.S | 16 | 5 | 1.03 / 1.04 | 1.03 / 1.04 | - | 0.2 / 0.2 | 8846 |
| ep.A | 2 | 6 | 1.01 / 1.01 | 1.02 / 1.04 | - | 0.0 / 0.0 | 14 |
| ep.A | 4 | 6 | 0.99 / 0.99 | 0.97 / 0.98 | - | 0.0 / 0.0 | 14 |
| ep.A | 16 | 5 | 1.03 / 1.02 | 1.02 / 0.97 | - | 0.0 / 0.0 | 14 |
| ep.S | 2 | 6 | 1.00 / 1.00 | - | - | - | 14 |
| ep.S | 4 | 6 | 1.00 / 1.00 | - | - | - | 14 |
| ep.S | 16 | 5 | 1.02 / 1.03 | - | - | - | 14 |
| is.A | 2 | 6 | 1.00 / 1.00 | - | - | - | 51 |
| is.A | 4 | 6 | 1.00 / 1.00 | - | - | - | 52 |
| is.A | 16 | 5 | 1.03 / 1.02 | 1.10 / 1.01 | - | 0.0 / 0.0 | 54 |
| is.S | 2 | 6 | 1.00 / 1.00 | - | - | - | 51 |
| is.S | 4 | 6 | 1.00 / 1.00 | - | - | - | 52 |
| is.S | 16 | 5 | 1.03 / 1.03 | 1.02 / 0.93 | - | 0.0 / 0.0 | 54 |
| lu.A | 2 | 6 | 1.00 / 1.00 | 1.00 / 1.00 | - | 0.4 / 0.4 | 31924 |
| lu.A | 4 | 5 | 1.03 / 1.07 | 1.04 / 1.10 | 7.21 / 16.77 | 1.6 / 1.5 | 63812 |
| lu.A | 16 | 5 | 1.09 / 1.07 | 1.10 / 1.07 | 28.00 / 19.96 | 0.9 / 1.0 | 95699 |
| lu.S | 2 | 6 | 1.00 / 1.00 | - | - | - | 1220 |
| lu.S | 4 | 5 | 1.00 / 1.00 | - | - | - | 2404 |
| lu.S | 16 | 5 | 0.99 / 1.02 | 0.95 / 0.99 | - | 0.3 / 0.3 | 3587 |
| mg.A | 2 | 6 | 1.00 / 1.00 | 0.98 / 0.97 | - | 0.7 / 0.7 | 2256 |
| mg.A | 4 | 5 | 1.01 / 1.02 | - | - | - | 2256 |
| mg.A | 16 | 5 | 1.03 / 1.07 | 1.06 / 1.21 | - | 0.3 / 0.2 | 2181 |
| mg.S | 2 | 6 | 1.00 / 1.00 | - | - | - | 1446 |
| mg.S | 4 | 5 | 1.00 / 1.00 | - | - | - | 1446 |
| mg.S | 16 | 5 | 1.04 / 1.03 | 0.94 / 1.00 | - | 0.4 / 0.3 | 1371 |
| osu_latency | 2 | 6 | 1.02 / 1.01 | 5.57 / 3.96 | 1.86 / 1.21 | 1.1 / 1.1 | 20209 |
| osu_multi_lat | 4 | 5 | 1.04 / 1.03 | 5.84 / 4.39 | 2.83 / 1.98 | 1.6 / 1.6 | 30317 |
| osu_multi_lat | 16 | 5 | 0.99 / 1.03 | 1.02 / 1.01 | 33.98 / 16.78 | 0.0 / 0.0 | 677 |

- **Per call** (OSU, the clean measure: 10 000 ping-pongs of 8 bytes): the base tracer added
  1.86 us per call at 2 processes and 2.83 at 4, the new one 1.21 and 1.98: the `write(2)` per
  record was about a third of a record's cost. The rest is building the record (field by field
  with `vsnprintf`, the lock taken several times, the type and communicator lookups): a guess
  from reading the code, not profiled.
- **NPB** at 2 and 4 processes: no slowdown of either tracer outside the noise. Wall times are
  within 1.00-1.07 of plain (they include about 4.3 s of `mpirun` start-up); the timed sections
  of the A kernels that last over 0.5 s within 0.97-1.10, and the plain runs themselves spread
  by up to 25% between repetitions here (LU A at 4: 10.3 to 13.5 s). NPB's timer prints
  hundredths, so the S kernels (0.00 to 0.04 s) give no ratio: E4's "5-7x" for small kernels at
  16 processes (`cg.S.16` 0.01 s plain, 0.06 s traced) is that resolution, not a measured cost.
- **16 processes on 8 hardware threads** are oversubscribed: MPICH's polling ranks wait for each
  other's time slices (an OSU ping-pong takes about 3 ms; LU A took 23 to 27 s plain here and 95 s in
  an aborted earlier run), and traced runs are
  as often faster as slower than plain. These rows measure the scheduler, not the tracer.
- **MB per rank per second** written: at most about 2 (CG and LU A), so the writer's bandwidth
  is far from any limit here; LU A at 16 processes writes 425 MB.

## Analysis time and memory

`analysis_scaling.sh` (leg B, 5 Dec 10:05-11:55Z on the a-p13 clock, one repetition; base 45402de,
new 303b3d9; `stretto analyze --no-sp`, text report; `../results/perf/analysis.csv`). Traces
from this repository's tracer on a-p13 (MPICH builds for NPB, Open MPI for AMG with 16^3 points
a process, the E5 problem; 64 processes on 8 processors oversubscribed: the trace, not the run's
speed, is what matters here). Peak is the largest single process (`/usr/bin/time`); PSS the
peak of the proportional set size summed over the analysis and its workers (pages a fork shares
counted once). Every report is the base's, byte for byte (column `same`).

| Trace | lines | base | new, 1 worker | 4 workers | 8 workers | peak base / new | PSS 1 / 4 / 8 workers |
|---|---|---|---|---|---|---|---|
| NPB MG 2.4.1 S, 64 | 143 776 | 86 s | 84 s | 46 s | 46 s | 653 / 578 MB | 0.56 / 2.0 / 4.0 GB |
| NPB LU A, 16 | 3 049 940 | 97 s | 94 s | 94 s | 93 s | 5.1 / 2.7 GB | 2.6 / 2.7 / 2.6 GB |
| AMG, 64 | 2 546 585 | 1 172 s | 1 120 s | 940 s | 936 s | 8.6 / 7.5 GB | 7.5 / 18.7 / 29.3 GB |
| NPB LU A, 64 | 14 232 316 | 474 s | 440 s | 440 s | 445 s | 23.1 / 11.7 GB | 11.4 / 11.7 / 11.7 GB |

The workers shorten only the judging of the items. On NPB MG at 64 that was 248 of 290 s of a
profiled run (cProfile, `--no-sp`): 4 workers halve the time, 8 do no better, since what
remains (the candidates' enumeration, about 25 s profiled, the observed run's graphs and clocks,
which each worker also builds for the thresholds it judges, and the contained-deadlock search's
share) runs in the parent or once per worker. NPB LU has no wildcard receive, hence no item:
workers change nothing, and its cost is the loader and the observed run's profile. AMG at 64:
4 workers save 180 of 1 120 s. A profile at 16 processes (cProfile, 124 s; AMG traced the same
way, 16^3 points a process) has 69 s in the items (25 478 probes 20 s, 420 completion orders
35 s, 10 alternatives 14 s), 21 s in the candidates' enumeration, 12 s loading and 20 s building
the observed run's graphs and vector clocks at two thresholds. That a pool gains so little at 64
is not explained by a profile at 64 (not made); a guess: each worker builds the graphs and
clocks of the thresholds its items need again, a cost that grows faster than the items, and the
workers' memory (PSS 18.7 GB at 4) competes for the host's caches. Building them in the parent
before the fork is the next step, not tried. Memory: a worker copies the pages it writes, Python's reference counts included, so
the PSS grows with each worker by up to the trace's size (AMG at 64: 3 to 3.7 GB a worker); choose the
count by memory as well as by processors.

## Where the memory of a loaded trace goes

`loader_memory.py` on three of the traces above (a-p13, one process, base 45402de and 303b3d9;
the peak resident set of `stretto.trace.load` and the objects the loaded trace holds, counted by
`sys.getsizeof`; `../results/perf/loader.csv`):

| Trace | Records kept (lines) | Base peak | New peak | Objects held | Largest kinds, bytes per kept record |
|---|---|---|---|---|---|
| NPB LU A, 16 | 1 531 052 (3 049 940) | 4 415 MB | 1 977 MB | 1 036 MB | Send 181, Recv 172, Rec 109, `sends`/`recvs` dicts 69 each |
| AMG, 64 | 2 416 109 (2 546 585) | 5 207 MB | 3 727 MB | 2 464 MB | wait records' dicts 263, Send 173, Recv 163, the rest of Trace 139, Rec 109 |
| NPB MG 2.4.1 S, 64 | 84 768 (143 776) | 213 MB | 111 MB | 66 MB | wait records' dicts 231, Recv 127, Send 119, Rec 109 |

The base loader's peak was the parsed JSON records, not the loaded trace: a dictionary per line
with its own key strings (each `json.loads` call makes them anew), about 1.45 kB per line, and
every rank's lines alive at once before any was folded; LU's begin records, half its lines, are
dropped by the fold. Parsing a rank's lines with one `json.loads` (one string per key) and
folding each rank as it is read halves LU's peak (2.2 times smaller) and cuts AMG's by 1.4 and
MG's by 1.9. What remains is the loaded trace itself, already in `__slots__` classes: a Send or
Recv object is 120 to 180 bytes, a Rec 109 (its dictionary is dropped for point-to-point and
collective records), each entry of the key-to-object dictionaries 55 to 69, and the dictionaries
the wait, test and probe records keep (AMG's `Waitall` records with long request lists: 263
bytes per kept record, 636 MB). A columnar layout (arrays per field) would make the objects
smaller (by how much was not measured), but every part of the analysis reads them as objects;
that is not done here. The loaded trace is what the workers of `--workers` share by fork; each
worker also builds the vector clocks of the thresholds it judges.

## Files

| File | What |
|---|---|
| [tracer_overhead.sh](tracer_overhead.sh) | plain, base-tracer and new-tracer runs of NPB 3.4.3 (MPICH build: is, ep, cg, mg, lu, classes S and A) and the OSU latency tests, interleaved; `../results/perf/tracer.csv` and `tracer-reps45.csv` |
| [summarise.py](summarise.py) | the medians of that table, as below |
| [analysis_scaling.sh](analysis_scaling.sh) | the base analysis and this one at 1, 4 and 8 workers, time and peak memory and the report's hash; `../results/perf/analysis.csv` |
| [loader_memory.py](loader_memory.py) | the resident set of a load and what the loaded trace holds, by kind of object; `../results/perf/loader.csv` |
