#!/usr/bin/env bash
# Forced replays of the scan's L1 alternatives at the 2D solve's receive loops (S1, S2): for each
# chosen test, up to SAMPLE alternatives, each forced with the pins of its horizon and run with
# its control (experiments/replay_sample.py), in the test's own directory and environment. The
# driver's options pass through ../hypre-suite/with-args.sh. The oracle is the exit status and
# the output ("hits" counts error lines, GREP); the outputs are kept. Run inside a container of
# the image of experiments/container/Dockerfile.scan, after scan.sh:
#   docker run --rm --name bscan-replay --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/superlu-suite/replay.sh /h/scan-superlu /h/replay-superlu
# Settings: TESTS (names in tests.tsv), SAMPLE (10), TIMEOUT (300 s), SEED, GREP.
set -u
S=${1:?usage: replay.sh SCANDIR OUTDIR}; O=${2:?}
TESTS=${TESTS:-ci_d_2d_3x1_modes ci_z_2d_2x3_modes pdtest_1x3_1_2_8_20_SP}
SAMPLE=${SAMPLE:-10}; TIMEOUT=${TIMEOUT:-300}
GREP=${GREP:-'FAIL|[Ee]rror|[Aa]bort|Segmentation|nan'}
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
export PYTHONPATH=$REPO/analysis
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$O"
out=$O/replay-openmpi.csv
for name in $TESTS; do
  d=$S/$name-1
  ls "$d"/rank-*.jsonl > /dev/null 2>&1 || { echo "no trace for $name" >&2; continue; }
  IFS=$'\t' read -r _ wd np env cmd < <(awk -F'\t' -v t="$name" '$1 == t' "$S/tests.tsv")
  exe=${cmd%%$'\t'*}; args=${cmd#*$'\t'}; args=${args//$'\t'/ }
  envs=(); IFS=, read -r -a es <<< "$env"
  for e in "${es[@]}"; do [ -n "$e" ] && [ "$e" != - ] && envs+=(--env "$e"); done
  (cd "$wd" && python3 "$REPO/experiments/replay_sample.py" --mpi openmpi --sample "$SAMPLE" ${SEED:+--seed "$SEED"} \
     --grep "$GREP" --timeout "$TIMEOUT" ${envs[@]+"${envs[@]}"} --env RUN_ARGS="$args" \
     --keep-output "$O/out/$name" --out "$O/$name.csv" "$d" "$np" "$REPO/experiments/hypre-suite/with-args.sh" "$exe") \
     > "$O/$name.log" 2>&1
  [ -f "$out" ] || { head -1 "$O/$name.csv" | sed 's/^/run,/' > "$out"; }
  tail -n +2 "$O/$name.csv" | sed "s/^/$name,/" >> "$out"
done
