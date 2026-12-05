#!/usr/bin/env bash
# The atomics comparison of results-atomics.csv (README, "With the atomics recorded") in one script:
# RUNS traced runs of `pre` built with gcc (atomics unseen) and of `pre` and `fix` built with
# clang's ThreadSanitizer instrumentation (atomics recorded), each analysed by run.sh, the
# wrong-worker alternatives split by I/O concentrator instance (instances.py), and the table
# assembled with the analysis commit (atomics_table.py). Run inside a container of the image of
# experiments/atomics/Dockerfile with the repository at /w and the tracer built for Open MPI:
#   experiments/subfiling/atomics.sh WORK OUT.csv
# Settings as run.sh: JOBS, RUNS (13), NP, SCRATCH, HDF5_SRC.
set -u
W=${1:?usage: atomics.sh WORK OUT.csv}; OUT=${2:?usage: atomics.sh WORK OUT.csv}
RUNS=${RUNS:-13}
HERE=$(cd "$(dirname "$0")" && pwd)
export RUNS
TSAN=0 VERSIONS=pre OUT=$W/results-gcc.csv "$HERE/run.sh" "$W" || exit 1
TSAN=1 VERSIONS="pre fix" OUT=$W/results-tsan.csv "$HERE/run.sh" "$W" || exit 1
python3 "$HERE/instances.py" --out "$W/instances-gcc.csv" "$W"/runs/pre/run*/trace || exit 1
python3 "$HERE/instances.py" --out "$W/instances-tsan.csv" "$W"/runs/pre-tsan/run*/trace "$W"/runs/fix-tsan/run*/trace || exit 1
python3 "$HERE/atomics_table.py" "$W" "$OUT"
