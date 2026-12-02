#!/usr/bin/env bash
# Blind scan: MUMPS's example drivers (examples/README: c_example and multiple_arithmetics_example
# at 3 ranks, ?simpletest at 2 ranks on the shipped inputs), and ?simpletest on larger inputs of
# the same format (gen_input.py: a G x G grid; a declared deviation, since the shipped inputs have
# 5 unknowns) at 2 to 4 ranks, MPICH, RUNS traced runs each (cases.tsv), then each trace analysed
# by Stretto. Run inside a container of the image built from Dockerfile here, after build.sh:
#   docker run --rm --name bscan-mumps --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-mumps:24.04 \
#     /h/repo/experiments/mumps/scan.sh /h/scan-mumps
# Settings: RUNS (3), CASES (a regular expression on the case names, all), PAR (traced runs, each
# with its analysis, at once, 3), TIMEOUT (seconds per run, 300), KILLMB (1500), MAXMB (400),
# KEEPMB (40), ATIMEOUT (1800), VARIANT (plain), AARGS ("--no-order --no-sp").
# Each run leaves WORK/<case>-<i>/ with cmd, np, rc, out.log, the trace, trace.mb, report.json,
# report.rc, report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
RUNS=${RUNS:-3}; CASES=${CASES:-.}; PAR=${PAR:-3}; TIMEOUT=${TIMEOUT:-300}; KILLMB=${KILLMB:-1500}
MAXMB=${MAXMB:-400}; KEEPMB=${KEEPMB:-40}; ATIMEOUT=${ATIMEOUT:-1800}; VARIANT=${VARIANT:-plain}
AARGS=${AARGS:---no-order --no-sp}
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
E=/h/build/mumps-$VARIANT/examples
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/mpich/libstretto-trace.so
make -s -C "$REPO/tracer" MPI=mpich > /dev/null && make -s -C "$REPO/replay" MPI=mpich > /dev/null
mkdir -p "$W/inputs"
cp "$E"/input_simpletest_real "$E"/input_simpletest_cmplx "$W/inputs/"
for g in 20 40; do
  python3 -I "$HERE/gen_input.py" $g > "$W/inputs/grid$g"
  python3 -I "$HERE/gen_input.py" $g --complex > "$W/inputs/grid$g-cmplx"
done
one() {   # one traced run and its analysis: trace directory, np, program, standard input
  local d=$1 np=$2 prog=$3 in=$4
  [ -e "$d/report.rc" ] && return 0
  rm -rf "$d"; mkdir -p "$d"; echo "$np" > "$d/np"; echo "$prog < $in" > "$d/cmd"
  local inp=/dev/null; [ "$in" != - ] && inp=$W/inputs/$in
  # Open MPI's mpirun starts the MPICH program: Ubuntu's MPICH is built with PMIx, and its own
  # hydra launcher starts every rank as a singleton (stretto.confirm.DEFAULT_LAUNCHERS)
  (cd "$d" && timeout "$TIMEOUT" /usr/bin/mpirun.openmpi --bind-to none -n "$np" -x STRETTO_TRACE_DIR="$d" \
     -x LD_PRELOAD="$TRACER" "$E/$prog" < "$inp" > "$d/out.log" 2>&1) &
  local pid=$!
  while kill -0 $pid 2>/dev/null; do
    sleep 1
    if [ "$(du -sm "$d" | cut -f1)" -gt "$KILLMB" ]; then
      pkill -9 -f "$E/$prog" ; kill $pid 2>/dev/null; sleep 2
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
while IFS=$'\t' read -r name np prog in; do
  [[ $name =~ $CASES ]] || continue
  for i in $(seq 1 "$RUNS"); do
    while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do sleep 1; done
    one "$W/$name-$i" "$np" "$prog" "$in" &
  done
done < <(grep -v '^#' "$HERE/cases.tsv")
wait
