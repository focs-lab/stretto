#!/usr/bin/env bash
# Forced replays of the scan's L1 alternatives: for each kept trace of the chosen runs, up to SAMPLE
# alternatives, each forced with the pins of its horizon and run with its control
# (experiments/replay_sample.py), the program's own output as the oracle: "hits" counts the lines
# that report a failed check or an error (GREP), and the exit status is kept. Run inside a
# container of the image built from Dockerfile here, after scan.sh:
#   docker run --rm --name dfx-replay --cpuset-cpus 0-7,40-47 --memory 32g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/dfx-work:/h -w /h dfx-exp:24.04 \
#     /h/repo/experiments/dolfinx/replay.sh /h/scan /h/replay
# Settings: RUNS (the scan's run directories, "custom_kernel-np3-1 ..."), SAMPLE (5), TIMEOUT
# (300 s), SEED, GREP, VARIANT (plain).
set -u
S=${1:?usage: replay.sh SCANDIR OUTDIR}; O=${2:?}
RUNS=${RUNS:-custom_kernel-np3-1 custom_kernel-np4-1 interpolation-io-np3-1 interpolation_different_meshes-np3-1 interpolation_different_meshes-np4-1 unittests-np2-1 unittests-np3-1}
SAMPLE=${SAMPLE:-5}; TIMEOUT=${TIMEOUT:-300}; VARIANT=${VARIANT:-plain}
GREP=${GREP:-'FAILED|[Ee]rror|terminate|Abort'}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
B=/h/build/dolfinx-$VARIANT L=/h/inst/dolfinx-$VARIANT/lib:/h/inst/basix/lib
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none LD_LIBRARY_PATH=$L
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$O"
out=$O/replay-openmpi.csv
for run in $RUNS; do
  d=$S/$run
  ls "$d"/rank-*.jsonl > /dev/null 2>&1 || { echo "no trace for $run" >&2; continue; }
  prog=${run%-np*}; np=${run#*-np}; np=${np%%-*}
  case $prog in unittests) exe=$B/test/unittests ;; *) exe=$B/demo/$prog/demo_$prog ;; esac
  python3 "$REPO/experiments/replay_sample.py" --mpi openmpi --sample "$SAMPLE" ${SEED:+--seed "$SEED"} \
    --grep "$GREP" --timeout "$TIMEOUT" --env LD_LIBRARY_PATH="$L" --env STRETTO_MPIIO=coll \
    --fresh-cwd "$O/cwd" --keep-output "$O/out/$run" --out "$O/$run.csv" "$d" "$np" "$exe" > "$O/$run.log" 2>&1
  [ -f "$out" ] || { head -1 "$O/$run.csv" | sed 's/^/run,/' > "$out"; }
  tail -n +2 "$O/$run.csv" | sed "s/^/$run,/" >> "$out"
done
