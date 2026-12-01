#!/usr/bin/env bash
# Blind scan: Zoltan's regression tests (packages/zoltan/test: each directory's zdrive inputs,
# run by Zoltan's own harness ctest_zoltan.pl at the directory's process count, as Trilinos's
# ctest does) for the packages Zoltan (native methods) and ParMETIS, every mpiexec call traced
# (the mpiexec of this directory: a trace directory per call), RUNS runs of each directory, then
# each trace analysed by Stretto. Run inside a container of the DOLFINx image, after build.sh:
#   docker run --rm --name zol-scan --cpuset-cpus 0-7,40-47 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/zol-work:/h -w /h dfx-exp:24.04 \
#     /h/repo/experiments/zoltan/scan.sh /h/scan
# Settings: RUNS (2), DIRS (the test directories, all with zdrive inputs), PKGS ("Zoltan ParMETIS"),
# TIMEOUT (seconds per call, 300), MAXMB (traces above it are not analysed, 400), KEEPMB (traces
# above it are deleted after their analysis, 30), ATIMEOUT (seconds per analysis, 1800), JOBS
# (analyses at once, 4), VARIANT (plain), RESUME (1: keep the runs done), AARGS (the analysis's
# options, "--no-order --no-sp": the single-path explorer took over 13 minutes on a 1 500-record
# trace of the pilot).
# Each run leaves WORK/<dir>-<pkg>-<i>/ with log (the harness's output), its logfile and
# calls/<n>/ per mpiexec call with cmd, rc, the trace, trace.mb, report.json, report.rc,
# report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
RUNS=${RUNS:-2}; PKGS=${PKGS:-Zoltan ParMETIS}; TIMEOUT=${TIMEOUT:-300}; MAXMB=${MAXMB:-400}
KEEPMB=${KEEPMB:-30}; ATIMEOUT=${ATIMEOUT:-1800}; JOBS=${JOBS:-4}; VARIANT=${VARIANT:-plain}
RESUME=${RESUME:-0}; AARGS=${AARGS:---no-order --no-sp}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
S=/h/src/zoltan/test B=/h/build/zoltan-$VARIANT
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none TIMEOUT
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
DIRS=${DIRS:-$(cd "$S" && for d in */; do ls "$d"zdrive.inp.* > /dev/null 2>&1 && echo "${d%/}"; done)}
mkdir -p "$W"
analyse() {
  local c=$1
  [ -e "$c/report.rc" ] && return 0
  timeout "$ATIMEOUT" python3 -m stretto analyze --json $AARGS "$c" > "$c/report.json" 2> "$c/report.err"
  echo $? > "$c/report.rc"
  python3 -m stretto sites "$c" > "$c/sites.txt" 2>> "$c/report.err"
  [ "$(cat "$c/trace.mb")" -gt "$KEEPMB" ] && rm -f "$c"/rank-*.jsonl
  return 0
}
for t in $DIRS; do
  np=$(sed -n 's/^ *SET(ZOLTANNUMPROCS \([0-9]*\)).*/\1/p' "$S/$t/CMakeLists.txt" | head -1)
  for pkg in $PKGS; do
    for i in $(seq 1 "$RUNS"); do
      d=$W/$t-$pkg-$i
      if [ "$RESUME" != 1 ] || [ ! -e "$d/done" ]; then     # RESUME=1: a directory's runs done, its analyses still to do
        rm -rf "$d"; mkdir -p "$d/calls"
        cp -r "$S/$t" "$d/$t"    # the harness names its files after the directory
        (cd "$d/$t" && TRACES=$d/calls perl "$S/ctest_zoltan.pl" --np "$np" --pkg "$pkg" --debug 0 \
           --mpiexec "$REPO/experiments/zoltan/mpiexec" --mpiexecarg -n --zdrive "$B/src/driver/zdrive.exe") \
           > "$d/log" 2>&1
        echo $? > "$d/harness.rc"
        cp "$d/$t"/*.logfile "$d/" 2>/dev/null; rm -rf "${d:?}/$t"
        for c in "$d"/calls/*/; do
          c=${c%/}; m=$(du -sm "$c" | cut -f1); echo "$m" > "$c/trace.mb"
          if [ -e "$c/killed" ]; then echo killed > "$c/report.rc"
          elif ! ls "$c"/rank-*.jsonl > /dev/null 2>&1; then echo none > "$c/report.rc"
          elif [ "$m" -gt "$MAXMB" ]; then echo size > "$c/report.rc"; rm -f "$c"/rank-*.jsonl; fi
        done
        touch "$d/done"
      fi
      for c in "$d"/calls/*/; do
        while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do sleep 1; done
        analyse "${c%/}" &
      done
    done
  done
done
wait
