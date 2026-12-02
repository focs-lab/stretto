#!/usr/bin/env bash
# Blind scan of 4 Dec 2026: p4est's own tests (ctest, all of them, libsc's included), every MPI
# launch traced (MPIEXEC_EXECUTABLE is ../petsc-suite/mpiexec, set by build.sh; the tests run on
# 4 ranks), then each trace of a launch on 2 ranks or more analysed by Stretto, as
# ../trilinos/scan.sh. Run inside a container of the image of
# experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-p4est --cpuset-cpus 4-11,36-43 --memory 32g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/p4est/scan.sh /h/scan-p4est
# Settings: CJOBS (tests at once, 3), JOBS (analyses at once, 4), TIMEOUT (300), MAXMB (400),
# KEEPMB (40), ATIMEOUT (900), AARGS ("--no-order --no-sp"), ANALYSE_ONLY.
set -u
W=${1:?usage: scan.sh WORK}
CJOBS=${CJOBS:-3}; JOBS=${JOBS:-4}; TIMEOUT=${TIMEOUT:-300}
MAXMB=${MAXMB:-400}; KEEPMB=${KEEPMB:-40}; ATIMEOUT=${ATIMEOUT:-900}; AARGS=${AARGS:---no-order --no-sp}
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
B=/h/build/p4est-plain
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so TIMEOUT
export TRACES=$W/calls
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null
mkdir -p "$TRACES"
if [ "${ANALYSE_ONLY:-0}" != 1 ]; then
  ctest --test-dir $B -j "$CJOBS" --timeout "$TIMEOUT" > "$W/ctest.log" 2>&1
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
