#!/usr/bin/env bash
# Blind scan: SuperLU_DIST's CTest suite (the tests of build.sh), every test traced at its own
# process count, RUNS traced runs each, then each trace analysed by Stretto. Run inside a
# container of the image built from experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-slu --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/superlu-suite/scan.sh /h/scan-superlu
# Settings: RUNS (1), TESTS (a regular expression on the test names, all), MINNP (tests on fewer
# ranks are skipped, 2), PAR (traced runs, each with its analysis, at once, 4), TIMEOUT (seconds
# per run, 300), KILLMB (a run whose trace passes it is killed, 1500), MAXMB (traces above it are
# not analysed, 400), KEEPMB (traces above it are deleted after their analysis, 40), ATIMEOUT
# (seconds per analysis, 1800), VARIANT (plain), AARGS ("--no-order --no-sp").
# Each run leaves WORK/<test>-<i>/ with cmd, np, env, rc, out.log, the trace, trace.mb,
# report.json, report.rc, report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
RUNS=${RUNS:-1}; TESTS=${TESTS:-.}; MINNP=${MINNP:-2}; PAR=${PAR:-4}; TIMEOUT=${TIMEOUT:-300}
KILLMB=${KILLMB:-1500}; MAXMB=${MAXMB:-400}; KEEPMB=${KEEPMB:-40}; ATIMEOUT=${ATIMEOUT:-1800}
VARIANT=${VARIANT:-plain}; AARGS=${AARGS:---no-order --no-sp}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
B=/h/build/superlu-$VARIANT
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
export PYTHONPATH=$REPO/analysis TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so
export TIMEOUT KILLMB MAXMB KEEPMB ATIMEOUT AARGS
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$W"
# the tests: name, working directory, np, environment (VAR=value,...), command after the launcher;
# TSV names a file of such lines instead of the CTest suite (B and S stand for the build tree and
# the source; abglobal.tsv)
if [ -n "${TSV:-}" ]; then
  sed -e "s|\$B|$B|g" -e "s|\$S|/h/src/superlu_dist|g" "$TSV" | grep -v '^#' | grep -E "$TESTS" > "$W/tests.tsv"
else
(cd "$B" && ctest --show-only=json-v1) | python3 -c '
import json, re, sys
for t in json.load(sys.stdin)["tests"]:
    if not re.search(sys.argv[1], t["name"]):
        continue
    cmd = t["command"]
    if "mpi" not in cmd[0] or cmd[1] not in ("-n", "-np"):
        continue
    props = {p["name"]: p["value"] for p in t.get("properties", [])}
    env = ",".join(e for e in props.get("ENVIRONMENT", [])) or "-"   # never empty: read splits at tabs
    print("\t".join([t["name"], props.get("WORKING_DIRECTORY", "."), cmd[2], env] + cmd[3:]))' "$TESTS" > "$W/tests.tsv"
fi
one() {   # one traced run and its analysis: trace directory, working directory, np, env, command ...
  local d=$1 wd=$2 np=$3 env=$4; shift 4
  [ -e "$d/report.rc" ] && return 0
  rm -rf "$d"; mkdir -p "$d"; echo "$np" > "$d/np"; echo "$env" > "$d/env"; echo "$*" > "$d/cmd"
  local xs=() e
  IFS=, read -r -a es <<< "$env"
  for e in "${es[@]}"; do [ -n "$e" ] && [ "$e" != - ] && xs+=(-x "$e"); done
  (cd "$wd" && timeout "$TIMEOUT" /usr/bin/mpirun --bind-to none -n "$np" ${xs[@]+"${xs[@]}"} \
     -x STRETTO_TRACE_DIR="$d" -x LD_PRELOAD="$TRACER" "$@" < /dev/null > "$d/out.log" 2>&1) &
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
while IFS=$'\t' read -r name wd np env cmd; do
  [ "$np" -ge "$MINNP" ] || continue
  IFS=$'\t' read -r -a words <<< "$cmd"
  for i in $(seq 1 "$RUNS"); do
    while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do sleep 1; done
    one "$W/$name-$i" "$wd" "$np" "$env" "${words[@]}" &
  done
done < "$W/tests.tsv"
wait
