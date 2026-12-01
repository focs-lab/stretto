#!/usr/bin/env bash
# Blind scan: Realm's integration tests (what ctest runs, on 2 ranks over Realm's MPI network,
# of the build of build.sh), every test traced at NPS ranks with its threads followed and the
# lock order and atomics recorded, RUNS traced runs each, then each trace analysed by Stretto.
# Run inside a container of the atomics image, after build.sh:
#   docker run --rm --name lgn-scan --cpuset-cpus 0-7,40-47 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/lgn-work:/h -w /h atm-clang:24.04 \
#     /h/repo/experiments/realm/scan.sh /h/scan
# Settings: MPI (openmpi), RUNS (3), NPS ("2 4"), TESTS (a regular expression on the test
# names, all), TIMEOUT (seconds per run, 600), KILLMB (a run whose trace passes it is
# killed, 1500), MAXMB (traces above it are not analysed, 400), KEEPMB (traces above it are deleted
# after their analysis, 60), ATIMEOUT (seconds per analysis, 1800), JOBS (analyses at once, 4),
# VARIANT (plain), RESUME (1: keep the runs already done).
# Each run leaves WORK/<test>-np<n>-<i>/ with cmd, out.log, rc, the trace, trace.mb, report.json,
# report.rc, report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
MPI=${MPI:-openmpi}; RUNS=${RUNS:-3}; NPS=${NPS:-2 4}; TESTS=${TESTS:-.}
TIMEOUT=${TIMEOUT:-600}; KILLMB=${KILLMB:-1500}; MAXMB=${MAXMB:-400}; KEEPMB=${KEEPMB:-60}
ATIMEOUT=${ATIMEOUT:-1800}; JOBS=${JOBS:-4}; VARIANT=${VARIANT:-plain}; RESUME=${RESUME:-0}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
B=/h/build/realm-$VARIANT
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
export PYTHONPATH=$REPO/analysis
make -s -C "$REPO/tracer" MPI="$MPI" > /dev/null && make -s -C "$REPO/replay" MPI="$MPI" > /dev/null
TRACER=$REPO/tracer/bin/$MPI/libstretto-trace.so
mkdir -p "$W"
# the tests: name, working directory, command (without a launcher of its own), one per line
(cd "$B" && ctest --show-only=json-v1) | python3 -c '
import json, re, sys
for t in json.load(sys.stdin)["tests"]:
    if not re.search(sys.argv[1], t["name"]):
        continue
    cmd = t.get("command")
    if not cmd:
        continue                                       # not built: the unit tests, the examples
    if "mpirun" in cmd[0] or "mpiexec" in cmd[0]:
        cmd = cmd[3:]                                  # "mpirun -n 2 prog ...": the scan launches
    wd = ([p["value"] for p in t.get("properties", []) if p["name"] == "WORKING_DIRECTORY"] or ["/h/build"])[0]
    print("\t".join([t["name"], wd] + cmd))' "$TESTS" > "$W/tests.tsv"
analyse() {
  local d=$1
  [ -e "$d/report.rc" ] && return
  timeout "$ATIMEOUT" python3 -m stretto analyze --json --no-order "$d" > "$d/report.json" 2> "$d/report.err"
  echo $? > "$d/report.rc"
  python3 -m stretto sites "$d" > "$d/sites.txt" 2>> "$d/report.err"
  [ "$(cat "$d/trace.mb")" -gt "$KEEPMB" ] && rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt
  return 0
}
export -f analyse; export ATIMEOUT KEEPMB
while IFS=$'\t' read -r name wd exe args; do
  for n in $NPS; do
    for i in $(seq 1 "$RUNS"); do
      d=$W/$name-np$n-$i
      [ "$RESUME" = 1 ] && [ -e "$d/rc" ] && continue
      rm -rf "$d"; mkdir -p "$d/run"
      # a copy of the test's directory without its programs: the test writes its output there
      # (Realm's tests read no input file: an empty directory)
      echo "mpirun -n $n $exe $args" > "$d/cmd"
      (cd "$d/run" && eval "timeout $TIMEOUT /usr/bin/mpirun --bind-to none -n $n \
         -x STRETTO_TRACE_DIR=$d -x STRETTO_SYNC_ORDER=1 \
         -x LD_PRELOAD=$TRACER $exe $args" < /dev/null > "$d/out.log" 2>&1) &
      pid=$!
      while kill -0 $pid 2>/dev/null; do
        sleep 2
        if [ "$(du -sm "$d" | cut -f1)" -gt "$KILLMB" ]; then
          pkill -9 -f "STRETTO_TRACE_DIR=$d " ; kill $pid 2>/dev/null; sleep 2
          rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt; echo "trace above $KILLMB MB" > "$d/killed"
        fi
      done
      wait $pid; echo $? > "$d/rc"
      rm -rf "$d/run"
      m=$(du -sm "$d" | cut -f1); echo "$m" > "$d/trace.mb"
      if [ -e "$d/killed" ]; then echo killed > "$d/report.rc"
      elif ! ls "$d"/rank-*.jsonl > /dev/null 2>&1; then echo none > "$d/report.rc"
      elif [ "$m" -gt "$MAXMB" ]; then echo size > "$d/report.rc"; rm -f "$d"/rank-*.jsonl "$d"/sync-*.txt; fi
    done
  done
  # this test's analyses before the next test, in the background, at most JOBS at once
  for d in "$W/$name"-np*-*/; do
    while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do sleep 1; done
    analyse "${d%/}" &
  done
done < "$W/tests.tsv"
wait
