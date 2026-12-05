# MUST and forced eager limits on the blind scans' buffering deadlocks

A declared addition of 5 Dec 2026, after the blind scans of 1-4 Dec (docs/findings.md, the
table of real bugs; experiments/zoltan, trilinos, lammps-suite, sparta, starpu). Those scans found
seven deadlocks that need MPI's buffering of small messages to be avoided: Zoltan's and Zoltan2's
size exchanges, LAMMPS's and SPARTA's recursive bisection, SPPARKS's and LIGGGHTS's count
exchanges (reached with a sorted dump) and StarPU-MPI's wait for an envelope. Stretto reported
each as an observed `2-buffering` from a run that finished. Two questions:

- Does MUST 1.11.2 report them from runs at the default eager limits, where no run hangs? MUST
  treats a standard send as one that may block, so a cycle of sends that only buffering lets
  finish is a deadlock to it (the campaign's LAMMPS rows: MUST 80 of 80).
- Do plain runs hang at a forced eager limit of 0, as the scans' `eager.sh` found?

## What runs

[cases.tsv](cases.tsv): one shipped case per code, one its directory showed hanging at a forced
limit; [build.sh](build.sh) builds the codes with their committed build scripts in the image of
the [Dockerfile](Dockerfile) (MUST 1.11.2 of `stretto-must-u:24.04` with the scans' packages);
[run.py](run.py) runs each case N = 10 times under `mustrun` at the default limits (distributed
layout at fan-in 4, as the campaign) and untraced at each forced limit of the case (TCP on the
loopback, as the scans), every rank unbound on the container's processors, and writes one row per
run with the commit. A MUST run's verdicts: `deadlock` (MUST_ERROR_DEADLOCK in its JSON report)
and `at_site` (one of that error's calls has the bug's site, the case's regular expression, in
its stack).

Differences from the scans' runs: Zoltan is built from the Trilinos of the Zoltan2 scan
(6459926, 2 Dec) rather than 6c620af (30 Nov), as no checkout of 6c620af was at hand; Zoltan2
runs from the scan's own Trilinos build, mounted read-only; StarPU is built with gcc and no
ThreadSanitizer stub (`TSAN=0`), since nothing here is traced; SPPARKS's and LIGGGHTS's sorted
dumps are the edits the SPARTA README describes, written out as `sed` scripts in cases.tsv (the
scans' exact scripts were given on the command line and not kept).

```bash
# apollo, node0's processors 12-15,44-47; sources under ~/evalfix/bd/src (the scans' copies, LAMMPS
# 298d749 and StarPU e736b00 fetched again), the repository at ~/evalfix/bd/repo
docker build -t bufdl-must:24.04 experiments/bufdeadlocks
docker run --rm --cpuset-cpus 12-15,44-47 --memory 24g --user $(id -u):$(id -g) -e HOME=/tmp \
  -v ~/evalfix/bd:/h -w /h bufdl-must:24.04 /h/repo/experiments/bufdeadlocks/build.sh
docker run --rm --hostname apollo --cpuset-cpus 12-15,44-47 --memory 24g --user $(id -u):$(id -g) \
  -e HOME=/tmp -e MACHINE=apollo -v ~/evalfix/bd:/h -v ~/bscan/build/trilinos-plain:/h/build/trilinos-plain:ro \
  -w /h bufdl-must:24.04 python3 /h/repo/experiments/bufdeadlocks/run.py /h/repo/experiments/bufdeadlocks/cases.tsv \
  /h/runs.csv --runs 10 --timeout 120 --must-timeout 900 --keep /h/keep
```

## Result

5 Dec 2026, apollo (12-15,44-47), commit 5d827f1: [runs.csv](runs.csv) (150 rows) and MUST's
JSON reports ([must/](must/)); the table and its macros (`BufDl*`) are `experiments/tables.py`'s
(docs/results.md, E15b), which counts a deadlock report as at the bug's site when one of its calls
has a frame in a file the code's fix changes (run.py's `at_site` used the narrower expressions of
cases.tsv: on Zoltan MUST names `Zoltan_RB_reduce` in `par_median.c`, which the fix changes too).

| code | MUST at the default limits: deadlock reported | at the fix's files | plain at 0 bytes: hang | plain at 16 bytes |
|---|---|---|---|---|
| Zoltan (`ch_bug`, `zdrive.inp.rcb-ts`, 3 ranks) | 10 / 10 | 10 | 10 / 10 | |
| Zoltan2 (`chacoGraphMetricsTest`, 4) | 10 / 10 | 10 | 10 / 10 | |
| LAMMPS RCB (`balance`, 2) | 10 / 10 | 10 | 10 / 10 | |
| SPARTA (`circle`, 4) | 10 / 10 | 10 | 10 / 10 | |
| SPPARKS (`ising`, sorted dump, 4) | 10 / 10 | 10 | 10 / 10 | |
| LIGGGHTS (`cohesion`, sorted dump, 4) | 10 / 10 | 10 | 10 / 10 | |
| StarPU-MPI (`early_request`, 4) | 0 / 10: every run hangs until T (600 s) | 0 | 0 / 10 | 10 / 10 |

So MUST 1.11.2 reports six of the seven from every run at the default eager limits, where no
plain run hangs: these are deadlocks of blocking sends that buffering hides, which MUST's
deadlock check assumes may block. It cannot run StarPU-MPI: under MUST the MPI library offers
`MPI_THREAD_FUNNELED` only (StarPU warns "MPI only has funneled thread support, not serialized"),
and every run hangs until T with no report. StarPU's deadlock is not a cycle of blocking sends
but an `MPI_Wait` on a nonblocking send's envelope, and needs an eager limit between the data's 12
and the envelope's 32 bytes: at 0 no run hangs, at 16 every run does. A first smoke run of Zoltan
used `zdrive.inp.rcb`, which does not reach the exchange (it passes at 0 bytes, as in
experiments/zoltan/eager-openmpi.csv); cases.tsv was corrected to `zdrive.inp.rcb-ts` before the
counted runs.
