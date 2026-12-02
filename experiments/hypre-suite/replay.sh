#!/usr/bin/env bash
# Forced replays of the scan's L1 alternatives at hypre_DataExchangeList (H1, H2) and the assumed
# partition (H3): for each chosen run, up to SAMPLE alternatives (with --flips: failed probes
# too), each forced with the pins of its horizon and run with its control
# (experiments/replay_sample.py), from the scan's copy of the test directory. The driver's
# options pass through with-args.sh (replay_sample.py would read some of them as its own). The
# oracle is the exit status and the output ("hits" counts error lines, GREP); the outputs are
# kept, and each replay's final residual and iteration count are compared with its control's.
# Run inside a container of the image of experiments/container/Dockerfile.scan, after scan.sh:
#   docker run --rm --name bscan-replay --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/hypre-suite/replay.sh /h/scan-hypre /h/replay-hypre
# Settings: RUNS (the scan's run directories, <dir>/<job>-<k>), SAMPLE (8), TIMEOUT (300 s),
# SEED, GREP.
set -u
S=${1:?usage: replay.sh SCANDIR OUTDIR}; O=${2:?}
RUNS=${RUNS:-ij/agg_interp-7 sstruct/solvers-54 struct/smgvcycle-0 ams/solvers-4 lobpcg/ijoptions-18 sstructmat/sstructmat-29}
SAMPLE=${SAMPLE:-8}; TIMEOUT=${TIMEOUT:-300}
GREP=${GREP:-'[Ee]rror|[Aa]bort|Segmentation|nan'}
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
export PYTHONPATH=$REPO/analysis
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$O"
out=$O/replay-openmpi.csv
for run in $RUNS; do
  d=$S/$run; dir=${run%%/*}; tag=${run//\//-}
  ls "$d"/rank-*.jsonl > /dev/null 2>&1 || { echo "no trace for $run" >&2; continue; }
  np=$(cat "$d/np"); cmd=$(sed 's/ *>.*$//' "$d/cmd"); read -r prog args <<< "$cmd"
  (cd "$S/$dir/run" && python3 "$REPO/experiments/replay_sample.py" --mpi openmpi --sample "$SAMPLE" ${SEED:+--seed "$SEED"} \
     --flips --grep "$GREP" --timeout "$TIMEOUT" --env RUN_ARGS="$args" --keep-output "$O/out/$tag" \
     --out "$O/$tag.csv" "$d" "$np" "$HERE/with-args.sh" "$S/$dir/run/$prog") > "$O/$tag.log" 2>&1
  [ -f "$out" ] || { head -1 "$O/$tag.csv" | sed 's/^/run,/' > "$out"; }
  tail -n +2 "$O/$tag.csv" | sed "s|^|$run,|" >> "$out"
done
