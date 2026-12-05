#!/usr/bin/env bash
# Blind scan: KaHIP's MPI programs on its shipped example graphs (cases.tsv: the commands of
# KaHIP's README.md, parhip with every preconfiguration, kaffpaE and dspac, at 2 to 8 ranks),
# RUNS traced runs each, then each trace analysed by Stretto. Run inside a container of the
# image built from experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-parhip --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/parhip/scan.sh /h/scan-parhip
# Settings: RUNS (2), CASES (a regular expression on the case names, all), PAR (traced runs, each
# with its analysis, at once, 3), TIMEOUT (seconds per run, 300), KILLMB (a run whose trace passes
# it is killed, 1500), MAXMB (traces above it are not analysed, 400), KEEPMB (traces above it are
# deleted after their analysis, 40), ATIMEOUT (seconds per analysis, 1800), VARIANT (plain),
# AARGS ("--no-order --no-sp").
# Each run leaves WORK/<case>-<i>/ with cmd, np, rc, out.log, the trace, trace.mb, report.json,
# report.rc, report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
RUNS=${RUNS:-2}; CASES=${CASES:-.}; PAR=${PAR:-3}; TIMEOUT=${TIMEOUT:-300}; KILLMB=${KILLMB:-1500}
MAXMB=${MAXMB:-400}; KEEPMB=${KEEPMB:-40}; ATIMEOUT=${ATIMEOUT:-1800}; VARIANT=${VARIANT:-plain}
AARGS=${AARGS:---no-order --no-sp}
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
B=/h/build/kahip-$VARIANT
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so
export TIMEOUT KILLMB MAXMB KEEPMB ATIMEOUT AARGS
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$W/examples"
cp -r --update=none /h/src/KaHIP/examples/. "$W/examples/"
[ -e "$W/examples/rgg_n_2_15_s0.bgf" ] || "$B/parallel/parallel_src/graph2binary" "$W/examples/rgg_n_2_15_s0.graph" "$W/examples/rgg_n_2_15_s0.bgf" > /dev/null
one() {   # one traced run and its analysis: trace directory, np, program, arguments ...
  local d=$1 np=$2 prog=$3; shift 3
  [ -e "$d/report.rc" ] && return 0
  local exe=$B/parallel/parallel_src/$prog; [ -x "$exe" ] || exe=$B/$prog
  rm -rf "$d"; mkdir -p "$d/run"; echo "$np" > "$d/np"; echo "$prog $*" > "$d/cmd"
  (cd "$W/examples" && timeout "$TIMEOUT" /usr/bin/mpirun --bind-to none -n "$np" -x OMP_NUM_THREADS \
     -x STRETTO_TRACE_DIR="$d" -x LD_PRELOAD="$TRACER" "$exe" "$@" < /dev/null > "$d/out.log" 2>&1) &
  local pid=$!
  while kill -0 $pid 2>/dev/null; do
    sleep 1
    if [ "$(du -sm "$d" | cut -f1)" -gt "$KILLMB" ]; then
      pkill -9 -f "STRETTO_TRACE_DIR=$d " ; kill $pid 2>/dev/null; sleep 2
      rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt; echo "trace above $KILLMB MB" > "$d/killed"
    fi
  done
  wait $pid; echo $? > "$d/rc"; rmdir "$d/run" 2>/dev/null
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
while IFS=$'\t' read -r name np prog args; do
  [[ $name =~ $CASES ]] || continue
  for i in $(seq 1 "$RUNS"); do
    while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do sleep 1; done
    # shellcheck disable=SC2086
    one "$W/$name-$i" "$np" "$prog" $args &
  done
done < <(grep -v "^#" "$HERE/cases.tsv")
wait
