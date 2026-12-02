#!/usr/bin/env bash
# Blind scans of 4 Dec 2026, any code: trace each case of a cases file under Open MPI and analyse
# its trace with Stretto, as experiments/sparta/scan.sh does for the LAMMPS family. Run inside a
# container of the image of experiments/container/Dockerfile.scan, the work directory at /h:
#   docker run --rm --name bscan-scan --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/scan_cases.sh CASES.tsv /h/scan-NAME
# CASES.tsv: one case per line, tab-separated: name, ranks, working directory (copied to a scratch
# directory first when COPY=1), and the command line (the program and its arguments, split on
# spaces). Lines starting with # are skipped. Settings: RUNS (1), PAR (4 cases at once),
# TIMEOUT (300 s per run), KILLMB (6000: a run whose trace passes it is killed), MAXMB (400: larger
# traces are not analysed), KEEPMB (40: larger traces are deleted after the analysis), ATIMEOUT
# (1800 s per analysis), AARGS ("--no-order --no-sp"), COPY (0).
# Each run leaves WORK/<name>-np<N>-<i>/ with cmd, np, rc, out.log, the trace, trace.mb,
# report.json, report.rc, report.err, sites.txt.
set -u
C=${1:?usage: scan_cases.sh CASES.tsv WORK}; W=${2:?}
RUNS=${RUNS:-1}; PAR=${PAR:-4}; TIMEOUT=${TIMEOUT:-300}; KILLMB=${KILLMB:-6000}; MAXMB=${MAXMB:-400}
KEEPMB=${KEEPMB:-40}; ATIMEOUT=${ATIMEOUT:-1800}; AARGS=${AARGS:---no-order --no-sp}; COPY=${COPY:-0}
REPO=$(cd "$(dirname "$0")/.." && pwd)
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null
mkdir -p "$W"; cp "$C" "$W/cases.tsv"
one() {   # one traced run and its analysis: trace directory, ranks, working directory, command
  local d=$1 np=$2 cwd=$3; shift 3
  [ -e "$d/report.rc" ] && return 0
  rm -rf "$d"; mkdir -p "$d"; echo "$np" > "$d/np"; echo "$*" > "$d/cmd"; echo "$cwd" > "$d/cwd"
  local run=$cwd
  if [ "$COPY" = 1 ]; then run=$d/x; cp -r "$cwd" "$run"; fi
  (cd "$run" && timeout "$TIMEOUT" /usr/bin/mpirun --bind-to none -n "$np" -x OMP_NUM_THREADS \
     -x STRETTO_TRACE_DIR="$d" -x LD_PRELOAD="$TRACER" "$@" < /dev/null > "$d/out.log" 2>&1) &
  local pid=$!
  while kill -0 $pid 2>/dev/null; do
    sleep 1
    if [ "$(du -sm --exclude=x "$d" | cut -f1)" -gt "$KILLMB" ]; then
      pkill -9 -f "STRETTO_TRACE_DIR=$d " ; kill $pid 2>/dev/null; sleep 2
      rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt; echo "trace above $KILLMB MB" > "$d/killed"
    fi
  done
  wait $pid; echo $? > "$d/rc"; rm -rf "$d/x"
  local m; m=$(du -sm "$d" | cut -f1); echo "$m" > "$d/trace.mb"
  if [ -e "$d/killed" ]; then echo killed > "$d/report.rc"; return 0; fi
  if ! ls "$d"/rank-1.jsonl > /dev/null 2>&1; then echo single > "$d/report.rc"; rm -f "$d"/rank-*.jsonl; return 0; fi
  if [ "$m" -gt "$MAXMB" ]; then echo size > "$d/report.rc"; rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt; return 0; fi
  timeout "$ATIMEOUT" python3 -m stretto analyze --json $AARGS "$d" > "$d/report.json" 2> "$d/report.err"
  echo $? > "$d/report.rc"
  python3 -m stretto sites "$d" > "$d/sites.txt" 2>> "$d/report.err"
  [ "$m" -gt "$KEEPMB" ] && rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt
  return 0
}
while IFS=$'\t' read -r name np cwd cmd; do
  case $name in ''|'#'*) continue;; esac
  for i in $(seq 1 "$RUNS"); do
    while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do sleep 1; done
    # shellcheck disable=SC2086
    one "$W/$name-np$np-$i" "$np" "$cwd" $cmd &
  done
done < "$C"
wait
