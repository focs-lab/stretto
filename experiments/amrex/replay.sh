#!/usr/bin/env bash
# Forced replays of the scan's L1 alternatives: for each kept trace of the chosen runs, up to
# SAMPLE alternatives (with --flips: failed probes too), each forced with the pins of its horizon
# and run with its control (experiments/replay_sample.py), from a copy of the test's directory as
# the traced run was; the oracle is the test's exit status and its output ("hits" counts the
# lines that report a failure, GREP). Run inside a container of the image built from Dockerfile
# here, after scan.sh:
#   docker run --rm --name amx-replay --cpuset-cpus 0-7,40-47 --memory 32g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/amx-work:/h -w /h amx-exp:24.04 \
#     /h/repo/experiments/amrex/replay.sh /h/scan /h/replay
# Settings: RUNS (the scan's run directories), SAMPLE (5), TIMEOUT (300 s), SEED, GREP, OMP (2).
set -u
S=${1:?usage: replay.sh SCANDIR OUTDIR}; O=${2:?}
RUNS=${RUNS:-Particles_InitRandom_3d-np4-1 Particles_RedistributeSingleBox_3d-np4-1 Algebra_SpGEMM_3d-np4-1 Algebra_Transpose_3d-np4-1 LinearSolvers_NodalPoisson_3d-np4-1 Base_VisMFHeader_3d-np4-1 Base_VisMFHeader_3d-np2-1}
SAMPLE=${SAMPLE:-5}; TIMEOUT=${TIMEOUT:-300}; OMP=${OMP:-2}
GREP=${GREP:-'[Aa]ssertion|[Aa]bort|FAIL|[Ee]rror'}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
mkdir -p "$O"
out=$O/replay-openmpi.csv
for run in $RUNS; do
  d=$S/$run
  ls "$d"/rank-*.jsonl > /dev/null 2>&1 || { echo "no trace for $run" >&2; continue; }
  test=${run%-np*}; np=${run#*-np}; np=${np%%-*}
  line=$(awk -F'\t' -v t="$test" '$1 == t' "$S/tests.tsv")
  wd=$(echo "$line" | cut -f2); cmd=$(echo "$line" | cut -f3- | tr '\t' ' ')
  w=$O/cwd/$run; rm -rf "$w"; mkdir -p "$w"
  (cd "$wd" && find . -maxdepth 1 -type f ! -name 'Test_*' -exec cp {} "$w/" \;)
  # shellcheck disable=SC2086
  (cd "$w" && python3 "$REPO/experiments/replay_sample.py" --mpi openmpi --sample "$SAMPLE" ${SEED:+--seed "$SEED"} \
     --flips --grep "$GREP" --timeout "$TIMEOUT" --env OMP_NUM_THREADS="$OMP" --env STRETTO_SYNC_ORDER=1 \
     --env STRETTO_OMP_CHAINS=thread --env STRETTO_MPIIO=coll --keep-output "$O/out/$run" --out "$O/$run.csv" \
     "$d" "$np" $cmd) > "$O/$run.log" 2>&1
  [ -f "$out" ] || { head -1 "$O/$run.csv" | sed 's/^/run,/' > "$out"; }
  tail -n +2 "$O/$run.csv" | sed "s/^/$run,/" >> "$out"
done
