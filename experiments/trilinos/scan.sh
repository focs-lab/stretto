#!/usr/bin/env bash
# Blind scan of 4 Dec 2026: Trilinos's own tests of Tpetra and Zoltan2 (ctest), every MPI launch
# traced (ctest's MPI_EXEC is ../petsc-suite/mpiexec, set by build.sh), then each trace of a
# launch on 2 ranks or more analysed by Stretto. Run inside a container of the image of
# experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-trilinos --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/trilinos/scan.sh /h/scan-trilinos
# The tests: every MPI test of Zoltan2 and a sample of Tpetra's (SAMPLE, 150, drawn with seed
# 20261204 from ctest's list), written to WORK/tests.txt before any runs. Settings: SAMPLE, CJOBS
# (tests ctest runs at once, 4), JOBS (analyses at once, 4), TIMEOUT (seconds per launch, 300),
# MAXMB (400), KEEPMB (40), ATIMEOUT (900), AARGS ("--no-order --no-sp"), ANALYSE_ONLY (1: the
# launches are traced, analyse the rest).
# WORK/ctest.log is ctest's output; WORK/calls/call-*/ hold cmd, cwd, rc, the trace, trace.mb,
# report.json, report.rc, report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
SAMPLE=${SAMPLE:-150}; CJOBS=${CJOBS:-4}; JOBS=${JOBS:-4}; TIMEOUT=${TIMEOUT:-300}
MAXMB=${MAXMB:-400}; KEEPMB=${KEEPMB:-40}; ATIMEOUT=${ATIMEOUT:-900}; AARGS=${AARGS:---no-order --no-sp}
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
B=/h/build/trilinos-plain
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so TIMEOUT
export TRACES=$W/calls
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null
mkdir -p "$TRACES"
if [ "${ANALYSE_ONLY:-0}" != 1 ]; then
  # the MPI tests (ctest's label or a name ending in _MPI_<n>)
  ctest --test-dir $B -N | sed -n 's/^ *Test *#[0-9]*: //p' | grep -E '_MPI_[0-9]+$' > "$W/all-tests.txt"
  { grep '^Zoltan2_' "$W/all-tests.txt"
    grep '^Tpetra' "$W/all-tests.txt" |
      python3 -c 'import random, sys; t = sys.stdin.read().split(); random.Random(20261204).shuffle(t); print("\n".join(sorted(t[:int(sys.argv[1])])))' "$SAMPLE"
  } > "$W/tests.txt"
  # one ctest call over the list, by exact names
  ctest --test-dir $B -j "$CJOBS" --timeout "$TIMEOUT" \
    -R "^($(paste -sd'|' "$W/tests.txt"))\$" > "$W/ctest.log" 2>&1
fi
analyse() {
  local c=$1
  [ -e "$c/report.rc" ] && return 0
  local m; m=$(du -sm "$c" | cut -f1); echo "$m" > "$c/trace.mb"
  if [ -e "$c/killed" ]; then echo killed > "$c/report.rc"; return 0; fi
  if ! ls "$c"/rank-1.jsonl > /dev/null 2>&1; then echo single > "$c/report.rc"; rm -f "$c"/rank-*.jsonl; return 0; fi
  if [ "$m" -gt "$MAXMB" ]; then echo size > "$c/report.rc"; rm -f "$c"/rank-*.jsonl; return 0; fi
  timeout "$ATIMEOUT" python3 -m stretto analyze --json $AARGS "$c" > "$c/report.json" 2> "$c/report.err"
  echo $? > "$c/report.rc"
  python3 -m stretto sites "$c" > "$c/sites.txt" 2>> "$c/report.err"
  [ "$m" -gt "$KEEPMB" ] && rm -f "$c"/rank-*.jsonl
  return 0
}
export -f analyse; export MAXMB KEEPMB ATIMEOUT AARGS
ls -d "$TRACES"/call-* | xargs -P "$JOBS" -I{} bash -c 'analyse {}'
