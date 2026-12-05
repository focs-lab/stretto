#!/usr/bin/env bash
# Blind scan: LAMMPS's shipped examples (examples/<dir>/in.<name>) that ship a log of a parallel
# run (log.<date>.<name>.g++.<N>, N of 2 to 8: the first such N), each run traced at N ranks
# from a copy of its directory, RUNS traced runs each, then each trace analysed by Stretto. Run
# inside a container of the image built from experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-lmp --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/lammps-suite/scan.sh /h/scan-lammps
# Settings: RUNS (1), CASES (a regular expression on the case names <dir>-<name>, all), PAR
# (traced runs, each with its analysis, at once, 4), TIMEOUT (seconds per run, 300), KILLMB (a run
# whose trace passes it is killed, 1500), MAXMB (traces above it are not analysed, 400), KEEPMB
# (traces above it are deleted after their analysis, 40), ATIMEOUT (seconds per analysis, 1800),
# VARIANT (plain), AARGS ("--no-order --no-sp").
# Each run leaves WORK/<dir>-<name>-np<N>-<i>/ with cmd, np, rc, out.log, log.lammps, the trace,
# trace.mb, report.json, report.rc, report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
RUNS=${RUNS:-1}; CASES=${CASES:-.}; PAR=${PAR:-4}; TIMEOUT=${TIMEOUT:-300}; KILLMB=${KILLMB:-1500}
MAXMB=${MAXMB:-400}; KEEPMB=${KEEPMB:-40}; ATIMEOUT=${ATIMEOUT:-1800}; VARIANT=${VARIANT:-plain}
AARGS=${AARGS:---no-order --no-sp}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
B=/h/build/lammps-$VARIANT; S=/h/src/lammps
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so
export TIMEOUT KILLMB MAXMB KEEPMB ATIMEOUT AARGS B S
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$W"
(cd "$S/examples" && for d in */; do d=${d%/}; for f in "$d"/in.*; do [ -f "$f" ] || continue
   n=${f#"$d"/in.}
   for N in 2 3 4 5 6 7 8; do ls "$d"/log.*."$n".g++."$N" > /dev/null 2>&1 && { printf '%s\t%s\t%s\n' "$d" "$n" "$N"; break; }; done
 done; done) > "$W/cases.tsv"
one() {   # one traced run and its analysis: trace directory, example directory, input name, np
  local d=$1 ex=$2 n=$3 np=$4
  [ -e "$d/report.rc" ] && return 0
  rm -rf "$d"; mkdir -p "$d/x"; echo "$np" > "$d/np"; echo "lmp -in in.$n ($ex)" > "$d/cmd"
  # the example's directory at the depth of the source tree, so that ../../potentials resolves
  cp -r "$S/examples/$ex" "$d/x/$ex"; ln -s "$S/potentials" "$d/potentials"
  (cd "$d/x/$ex" && timeout "$TIMEOUT" /usr/bin/mpirun --bind-to none -n "$np" -x OMP_NUM_THREADS \
     -x STRETTO_TRACE_DIR="$d" -x LD_PRELOAD="$TRACER" "$B/lmp" -in "in.$n" -log "$d/log.lammps" \
     < /dev/null > "$d/out.log" 2>&1) &
  local pid=$!
  while kill -0 $pid 2>/dev/null; do
    sleep 1
    if [ "$(du -sm --exclude=x "$d" | cut -f1)" -gt "$KILLMB" ]; then
      pkill -9 -f "STRETTO_TRACE_DIR=$d " ; kill $pid 2>/dev/null; sleep 2
      rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt; echo "trace above $KILLMB MB" > "$d/killed"
    fi
  done
  wait $pid; echo $? > "$d/rc"; rm -rf "$d/x" "$d/potentials"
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
while IFS=$'\t' read -r ex n np; do
  [[ $ex-$n =~ $CASES ]] || continue
  for i in $(seq 1 "$RUNS"); do
    while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do sleep 1; done
    one "$W/$ex-$n-np$np-$i" "$ex" "$n" "$np" &
  done
done < "$W/cases.tsv"
wait
