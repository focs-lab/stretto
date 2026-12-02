#!/usr/bin/env bash
# Blind scan: PETSc's own test harness (`make -f gmakefile test`) on the test groups of SEARCH,
# every mpiexec call traced (the mpiexec of this directory, through PETSCMPIEXEC), then each trace
# of a call on 2 ranks or more analysed by Stretto. Run inside a container of the image of
# experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-petsc --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/petsc-suite/scan.sh /h/scan-petsc
# Settings: SEARCH (the harness's search patterns, "vec_is_ao_tests* vec_is_utils_tests*
# vec_is_sf_tests* sys_tests* ksp_pc_tests*"), SAMPLE (a further search pattern and a number:
# that many of its tests drawn with seed 20261204, "mat_tests* 120"), HJOBS (tests the harness
# runs at once, 4), JOBS (analyses at once, 4), TIMEOUT (seconds per call, 300), MAXMB (400),
# KEEPMB (40), ATIMEOUT (1800), AARGS ("--no-order --no-sp").
# WORK/harness.log is the harness's output (its ok / not ok lines); WORK/calls/call-*/ hold cmd,
# cwd, rc, the trace, trace.mb, report.json, report.rc, report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
SEARCH=${SEARCH:-vec_is_ao_tests* vec_is_utils_tests* vec_is_sf_tests* sys_tests* ksp_pc_tests*}
SAMPLE=${SAMPLE:-mat_tests* 120}; HJOBS=${HJOBS:-4}; JOBS=${JOBS:-4}; TIMEOUT=${TIMEOUT:-300}
MAXMB=${MAXMB:-400}; KEEPMB=${KEEPMB:-40}; ATIMEOUT=${ATIMEOUT:-1800}; AARGS=${AARGS:---no-order --no-sp}
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
export PETSC_DIR=/h/build/petsc-plain PETSC_ARCH=bscan
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so TIMEOUT
export TRACES=$W/calls PETSCMPIEXEC=$HERE/mpiexec
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$TRACES"
if [ "${ANALYSE_ONLY:-0}" != 1 ]; then   # ANALYSE_ONLY=1: the calls are traced, analyse the rest
read -r spat sn <<< "$SAMPLE"
(cd "$PETSC_DIR" && make -s -f gmakefile print-test search="$spat" 2>/dev/null) | tr ' ' '\n' | grep . |
  python3 -c 'import random, sys; t = sys.stdin.read().split(); random.Random(20261204).shuffle(t); print(" ".join(sorted(t[:int(sys.argv[1])])))' "$sn" \
  > "$W/sample.txt"
for s in $SEARCH $(cat "$W/sample.txt"); do echo "$s"; done > "$W/searches.txt"
# one harness call per pattern (its search takes one glob)
while read -r s; do
  (cd "$PETSC_DIR" && make -f gmakefile -j "$HJOBS" test search="$s" TIMEOUT="$TIMEOUT") >> "$W/harness.log" 2>&1
done < "$W/searches.txt"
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
