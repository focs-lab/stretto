#!/usr/bin/env bash
# Blind scan of a code of the LAMMPS family (CODE: sparta, spparks or liggghts; build.sh): its
# shipped examples, each run traced at NP ranks from a copy of its directory, RUNS traced runs
# each, then each trace analysed by Stretto. The cases: SPARTA's examples/<dir>/in.<name> that ship
# a log of a run on 4 processes (log.<date>.mpi_4.<name>); SPPARKS's examples/<dir>/in.<name> that
# ship a log on 4 (log.<name>.<date>.<machine>.4); LIGGGHTS's examples/LIGGGHTS/Tutorials_public/
# <dir>/in.* (no logs shipped). Run inside a container of the image of
# experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-<code> --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -e CODE=sparta -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/sparta/scan.sh /h/scan-sparta
# Settings: CODE, NP (4), RUNS (1), CASES (a regular expression on <dir>-<name>, all), PAR (traced
# runs, each with its analysis, at once, 4), TIMEOUT (seconds per run, 300), KILLMB (6000), MAXMB
# (400), KEEPMB (40), ATIMEOUT (1800), VARIANT (plain), AARGS ("--no-order --no-sp"), NODUMPS
# (1: the inputs' dump commands are left out), EDIT (a sed -E script applied to each input).
# Each run leaves WORK/<dir>-<name>-np<N>-<i>/ with cmd, np, rc, out.log, log, the trace,
# trace.mb, report.json, report.rc, report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
CODE=${CODE:?CODE is sparta, spparks or liggghts}; NP=${NP:-4}; RUNS=${RUNS:-1}; CASES=${CASES:-.}
PAR=${PAR:-4}; TIMEOUT=${TIMEOUT:-300}; KILLMB=${KILLMB:-6000}; MAXMB=${MAXMB:-400}; KEEPMB=${KEEPMB:-40}
ATIMEOUT=${ATIMEOUT:-1800}; VARIANT=${VARIANT:-plain}; AARGS=${AARGS:---no-order --no-sp}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
B=/h/build/$CODE-$VARIANT
case $CODE in sparta) S=/h/src/sparta/examples;; spparks) S=/h/src/spparks/examples;;
              liggghts) S=/h/src/LIGGGHTS-PUBLIC/examples/LIGGGHTS/Tutorials_public;; esac
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so
export TIMEOUT KILLMB MAXMB KEEPMB ATIMEOUT AARGS B S
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$W"
(cd "$S" && for d in */; do d=${d%/}; for f in "$d"/in.*; do [ -f "$f" ] || continue; n=${f#"$d"/in.}
   case $CODE in
     sparta) ls "$d"/log.*.mpi_"$NP"."$n" > /dev/null 2>&1 || continue;;
     spparks) ls "$d"/log."$n".*."$NP" > /dev/null 2>&1 || continue;;
   esac
   printf '%s\t%s\t%s\n' "$d" "$n" "$NP"
 done; done) > "$W/cases.tsv"
one() {   # one traced run and its analysis: trace directory, example directory, input name, np
  local d=$1 ex=$2 n=$3 np=$4
  [ -e "$d/report.rc" ] && return 0
  rm -rf "$d"; mkdir -p "$d/x"; echo "$np" > "$d/np"; echo "$CODE -in in.$n ($ex)" > "$d/cmd"
  cp -r "$S/$ex" "$d/x/$ex"
  # NODUMPS=1: the input's dump commands are left out (LIGGGHTS's examples dump through VTK,
  # which the build leaves out)
  [ "${NODUMPS:-0}" = 1 ] && sed -i -E '/^[[:space:]]*(dump|undump|dump_modify)[[:space:]]/d' "$d/x/$ex/in.$n"
  # EDIT: a sed script (sed -E) applied to the input, for the targeted runs (README)
  [ -n "${EDIT:-}" ] && sed -i -E -e "$EDIT" "$d/x/$ex/in.$n"
  (cd "$d/x/$ex" && timeout "$TIMEOUT" /usr/bin/mpirun --bind-to none -n "$np" -x OMP_NUM_THREADS \
     -x STRETTO_TRACE_DIR="$d" -x LD_PRELOAD="$TRACER" "$B/exe" -in "in.$n" -log "$d/log" \
     < /dev/null > "$d/out.log" 2>&1) &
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
