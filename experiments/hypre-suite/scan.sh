#!/usr/bin/env bash
# Blind scan: hypre's regression suite (src/test/TEST_<dir>/<job>.jobs, the mpirun lines that
# runtest.sh runs), every run traced at its own process count, then each trace analysed by
# Stretto, and each job file's check script (<job>.sh, which compares the outputs with the
# saved ones) run on the traced outputs. Run inside a container of the image built from
# experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-scan --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/hypre-suite/scan.sh /h/scan-hypre
# Settings: DIRS (the TEST_ directories, "ij ams lobpcg error struct sstruct structmat
# sstructmat"), MINNP and MAXNP (runs at fewer or more ranks are skipped, 2 and 8: one rank has
# no message to race), PAR (traced runs, each with its analysis, at once, 4), RTOL and ATOL (the
# check scripts' tolerances, 0 as in runtest.sh), TIMEOUT (seconds per run, 300), KILLMB (a run
# whose trace directory passes it is killed, 1500; the directory holds more while the ranks
# write than when they are done), MAXMB (traces above it are not analysed, 400), KEEPMB (traces
# above it are deleted after their analysis, 40), ATIMEOUT (seconds per analysis, 1800),
# VARIANT (plain), AARGS ("--no-order --no-sp").
# Each run leaves WORK/<dir>/<job>-<k>/ with cmd, np, rc, the trace, trace.mb, report.json,
# report.rc, report.err, sites.txt; WORK/<dir>/run/ holds the outputs and WORK/<dir>/<job>.check
# the check script's complaints (empty: the outputs agree with the saved ones).
set -u
W=${1:?usage: scan.sh WORK}
DIRS=${DIRS:-ij ams lobpcg error struct sstruct structmat sstructmat}; MINNP=${MINNP:-2}; MAXNP=${MAXNP:-8}
PAR=${PAR:-4}; RTOL=${RTOL:-0}; ATOL=${ATOL:-0}; TIMEOUT=${TIMEOUT:-300}; KILLMB=${KILLMB:-1500}; MAXMB=${MAXMB:-400}
KEEPMB=${KEEPMB:-40}; ATIMEOUT=${ATIMEOUT:-1800}; VARIANT=${VARIANT:-plain}
AARGS=${AARGS:---no-order --no-sp}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
T=/h/build/hypre-$VARIANT/src/test
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so
export TIMEOUT KILLMB MAXMB KEEPMB ATIMEOUT AARGS
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
one() {   # one traced run and its analysis: trace directory, run directory, np, command ...
  local d=$1 cwd=$2 np=$3; shift 3
  [ -e "$d/report.rc" ] && return 0
  rm -rf "$d"; mkdir -p "$d"; echo "$np" > "$d/np"; echo "$*" > "$d/cmd"
  local out; out=$(sed -n 's/.*> *\([^ ]*\) *$/\1/p' "$d/cmd")
  local cmd; cmd=$(sed 's/ *>.*$//' "$d/cmd")
  (cd "$cwd" && eval "timeout $TIMEOUT /usr/bin/mpirun --bind-to none -n $np -x STRETTO_TRACE_DIR=$d \
     -x LD_PRELOAD=$TRACER $cmd" < /dev/null > "$cwd/${out:-/dev/null}" 2> "$d/err.log") &
  local pid=$!
  while kill -0 $pid 2>/dev/null; do
    sleep 1
    if [ "$(du -sm "$d" | cut -f1)" -gt "$KILLMB" ]; then
      pkill -9 -f "STRETTO_TRACE_DIR=$d " ; kill $pid 2>/dev/null; sleep 2
      rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt; echo "trace above $KILLMB MB" > "$d/killed"
    fi
  done
  wait $pid; echo $? > "$d/rc"
  local m; m=$(du -sm "$d" | cut -f1); echo "$m" > "$d/trace.mb"
  if [ -e "$d/killed" ]; then echo killed > "$d/report.rc"; return 0; fi
  if ! ls "$d"/rank-*.jsonl > /dev/null 2>&1; then echo none > "$d/report.rc"; return 0; fi
  if [ "$m" -gt "$MAXMB" ]; then echo size > "$d/report.rc"; rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt; return 0; fi
  timeout "$ATIMEOUT" python3 -m stretto analyze --json $AARGS "$d" > "$d/report.json" 2> "$d/report.err"
  echo $? > "$d/report.rc"
  python3 -m stretto sites "$d" > "$d/sites.txt" 2>> "$d/report.err"
  [ "$m" -gt "$KEEPMB" ] && rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt
  return 0
}
export -f one
mkdir -p "$W"
for t in $DIRS; do
  S=$T/TEST_$t; R=$W/$t/run
  mkdir -p "$R"
  cp -r --update=none "$S"/. "$R"/
  for x in ij ij_assembly struct struct_migrate structmat sstruct sstructmat ams_driver; do ln -sf "$T/$x" "$R/$x"; done
  # the runs of every job file: a line per run (continuation lines joined), at most MAXNP ranks
  for jf in "$S"/*.jobs; do
    j=$(basename "$jf" .jobs)
    sed -e ':a' -e '/\\$/N; s/\\\n//; ta' "$jf" | grep -E '^ *mpirun ' | awk '{print NR-1 "\t" $0}' |
      while IFS=$'\t' read -r k line; do
        np=$(echo "$line" | sed -n 's/^ *mpirun *-np *\([0-9]*\) .*/\1/p')
        [ -n "$np" ] && [ "$np" -ge "$MINNP" ] && [ "$np" -le "$MAXNP" ] || continue
        printf '%s\0%s\0%s\0%s\0' "$W/$t/$j-$k" "$R" "$np" "$(echo "$line" | sed 's/^ *mpirun *-np *[0-9]* *//')"
      done
  done | xargs -0 -n 4 -P "$PAR" bash -c 'one "$@"' _
  # the check scripts, on the traced runs' outputs
  for jf in "$S"/*.jobs; do
    j=$(basename "$jf" .jobs)
    [ -x "$R/$j.sh" ] || [ -f "$R/$j.sh" ] || continue
    (cd "$R" && bash "./$j.sh" "$RTOL" "$ATOL" > /dev/null 2> "$W/$t/$j.check")
  done
done
