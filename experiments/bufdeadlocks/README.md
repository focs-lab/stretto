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

(below, once the runs have ended)
