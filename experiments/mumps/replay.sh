#!/usr/bin/env bash
# Forced replays of the scan's L1 alternatives (M1-M3): for each chosen run, up to SAMPLE
# alternatives (with --flips: failed probes too), each forced with the pins of its horizon and
# run with its control (experiments/replay_sample.py), MPICH started by Open MPI's mpirun (the
# tool's default for MPICH). The drivers read their input on standard input, which
# replay_sample.py does not pass, so each rank runs a wrapper that execs the driver on its input
# (mumps-input.sh). The oracle is the exit status and the output: "hits" counts the lines that
# report an error (GREP); the solution line is kept with the output. Run inside a container of
# the image built from Dockerfile here, after scan.sh:
#   docker run --rm --name bscan-replay --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-mumps:24.04 \
#     /h/repo/experiments/mumps/replay.sh /h/scan-mumps /h/replay-mumps
# Settings: RUNS (the scan's run directories), SAMPLE (10), TIMEOUT (120 s), SEED, GREP.
set -u
S=${1:?usage: replay.sh SCANDIR OUTDIR}; O=${2:?}
RUNS=${RUNS:-c_example-np3-1 dsimpletest-grid40-np4-1 zsimpletest-grid20-np4-1 dsimpletest-grid20-np3-1}
SAMPLE=${SAMPLE:-10}; TIMEOUT=${TIMEOUT:-120}
GREP=${GREP:-'ERROR|[Ee]rror|[Aa]bort|SIGSEGV|Segmentation'}
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
E=/h/build/mumps-plain/examples
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
export PYTHONPATH=$REPO/analysis
make -s -C "$REPO/tracer" MPI=mpich > /dev/null && make -s -C "$REPO/replay" MPI=mpich > /dev/null
mkdir -p "$O"
out=$O/replay-mpich.csv
for run in $RUNS; do
  d=$S/$run
  ls "$d"/rank-*.jsonl > /dev/null 2>&1 || { echo "no trace for $run" >&2; continue; }
  np=$(cat "$d/np"); prog=$(cut -d' ' -f1 "$d/cmd"); in=$(cut -d' ' -f3 "$d/cmd")
  cmd=("$E/$prog"); [ "$in" != - ] && cmd=("$HERE/mumps-input.sh" "$S/inputs/$in" "$E/$prog")
  w=$O/cwd/$run; rm -rf "$w"; mkdir -p "$w"
  (cd "$w" && python3 "$REPO/experiments/replay_sample.py" --mpi mpich --sample "$SAMPLE" ${SEED:+--seed "$SEED"} \
     --flips --grep "$GREP" --timeout "$TIMEOUT" --keep-output "$O/out/$run" --out "$O/$run.csv" \
     "$d" "$np" "${cmd[@]}") > "$O/$run.log" 2>&1
  [ -f "$out" ] || { head -1 "$O/$run.csv" | sed 's/^/run,/' > "$out"; }
  tail -n +2 "$O/$run.csv" | sed "s/^/$run,/" >> "$out"
done
