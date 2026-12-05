#!/usr/bin/env bash
# Forced replays of the scan's L1 alternatives (P1-P4): for each chosen run, up to SAMPLE
# alternatives (with --flips: failed probes too), each forced with the pins of its horizon and
# run with its control (experiments/replay_sample.py), from the scan's copy of the example
# graphs; the program's arguments go through with-args.sh. The oracle is the exit status and
# the output ("hits" counts error lines, GREP); the outputs are kept, and the edge cut of each
# replay is compared with its control's afterwards.
# Run inside a container of the image of experiments/container/Dockerfile.scan, after scan.sh:
#   docker run --rm --name bscan-replay --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/parhip/replay.sh /h/scan-parhip /h/replay-parhip
# Settings: RUNS (the scan's run directories), SAMPLE (10), TIMEOUT (300 s), SEED, GREP.
set -u
S=${1:?usage: replay.sh SCANDIR OUTDIR}; O=${2:?}
RUNS=${RUNS:-parhip-rgg_n_2_15_s0-fastmesh-np4-1 parhip-delaunay_n15-ultrafastsocial-np4-1 parhip-rgg_n_2_15_s0-bgf-fastsocial-np2-1 kaffpaE-rgg_n_2_15_s0-np4-1}
SAMPLE=${SAMPLE:-10}; TIMEOUT=${TIMEOUT:-300}
GREP=${GREP:-'[Ee]rror|[Aa]bort|terminate called|Segmentation'}
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
B=/h/build/kahip-plain
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
export PYTHONPATH=$REPO/analysis
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$O"
out=$O/replay-openmpi.csv
for run in $RUNS; do
  d=$S/$run
  ls "$d"/rank-*.jsonl > /dev/null 2>&1 || { echo "no trace for $run" >&2; continue; }
  np=$(cat "$d/np"); read -r prog args < "$d/cmd"
  exe=$B/parallel/parallel_src/$prog; [ -x "$exe" ] || exe=$B/$prog
  # shellcheck disable=SC2086
  (cd "$S/examples" && python3 "$REPO/experiments/replay_sample.py" --mpi openmpi --sample "$SAMPLE" ${SEED:+--seed "$SEED"} \
     --flips --grep "$GREP" --timeout "$TIMEOUT" --env OMP_NUM_THREADS=1 --env KAHIP_ARGS="$args" \
     --keep-output "$O/out/$run" --out "$O/$run.csv" "$d" "$np" "$HERE/with-args.sh" "$exe") > "$O/$run.log" 2>&1
  [ -f "$out" ] || { head -1 "$O/$run.csv" | sed 's/^/run,/' > "$out"; }
  tail -n +2 "$O/$run.csv" | sed "s/^/$run,/" >> "$out"
done
