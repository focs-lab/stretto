#!/usr/bin/env bash
# Trace DOLFINx's shipped MPI programs and analyse each trace: the C++ unit tests (`unittests`,
# which ctest runs at 1, 2 and 3 ranks; here at 2 and 3) and the demos that build without PETSc
# (custom_kernel, interpolation-io, interpolation_different_meshes; at 2 and 3 ranks), RUNS
# traced runs of each with Open MPI. Run inside a container of the image built from Dockerfile
# here, after build.sh, the work directory mounted at /h:
#   docker run --rm --name dfx-scan --cpuset-cpus 0-7,40-47 --memory 32g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/dfx-work:/h -w /h dfx-exp:24.04 \
#     /h/repo/experiments/dolfinx/scan.sh /h/scan
# Settings: RUNS (3), NPS ("2 3"), PROGS (all of the above), TIMEOUT (seconds per run, 900),
# MAXMB (traces above it are not analysed, 600), KEEPMB (traces above it are deleted after their
# analysis, 200), ATIMEOUT (seconds per analysis, 3600), JOBS (analyses at once, 3), VARIANT
# (plain: the build of build.sh to run), RESUME (1: keep the runs and analyses already done).
# Each run leaves WORK/<prog>-np<n>-<i>/ with cmd, out.log, rc, the trace (rank-*.jsonl),
# trace.mb, report.json, report.rc, report.err, sites.txt.
set -u
W=${1:?usage: scan.sh WORK}
RUNS=${RUNS:-3}; NPS=${NPS:-2 3}; TIMEOUT=${TIMEOUT:-900}; MAXMB=${MAXMB:-600}; KEEPMB=${KEEPMB:-200}
ATIMEOUT=${ATIMEOUT:-3600}; JOBS=${JOBS:-3}; VARIANT=${VARIANT:-plain}
PROGS=${PROGS:-unittests custom_kernel interpolation-io interpolation_different_meshes}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
B=/h/build/dolfinx-$VARIANT
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
export PYTHONPATH=$REPO/analysis LD_LIBRARY_PATH=/h/inst/dolfinx-$VARIANT/lib:/h/inst/basix/lib
make -s -C "$REPO/tracer" MPI=openmpi > /dev/null && make -s -C "$REPO/replay" MPI=openmpi > /dev/null
TRACER=$REPO/tracer/bin/openmpi/libstretto-trace.so
exe() { case $1 in unittests) echo "$B/test/unittests" ;; *) echo "$B/demo/$1/demo_$1" ;; esac; }
mkdir -p "$W"
for p in $PROGS; do
  for n in $NPS; do
    for i in $(seq 1 "$RUNS"); do
      d=$W/$p-np$n-$i
      [ "${RESUME:-0}" = 1 ] && [ -e "$d/trace.mb" ] && continue     # RESUME=1: keep the runs done
      rm -rf "$d"; mkdir -p "$d/run"
      e=$(exe "$p"); echo "mpirun -n $n $e" > "$d/cmd"
      # each run in a directory of its own: the demos and tests write their output files there
      # MPI-IO (the XDMF and HDF5 tests) recorded as barrier-shaped collectives (docs/threads.md §18)
      (cd "$d/run" && timeout "$TIMEOUT" /usr/bin/mpirun --bind-to none -n "$n" -x STRETTO_TRACE_DIR="$d" \
         -x STRETTO_MPIIO=coll -x LD_PRELOAD="$TRACER" -x LD_LIBRARY_PATH "$e" > "$d/out.log" 2>&1); echo $? > "$d/rc"
      rm -rf "$d/run"
      m=$(du -sm "$d" | cut -f1); echo "$m" > "$d/trace.mb"
      if ! ls "$d"/rank-*.jsonl > /dev/null 2>&1; then echo none > "$d/report.rc"
      elif [ "$m" -gt "$MAXMB" ]; then echo size > "$d/report.rc"; rm -f "$d"/rank-*.jsonl; fi
    done
  done
done
# the analyses, smallest trace first
for d in "$W"/*/; do [ -e "$d/report.rc" ] || echo "$(cat "$d/trace.mb") $d"; done | sort -n | awk '{print $2}' |
  xargs -r -P "$JOBS" -I{} sh -c '
    d={}; timeout '"$ATIMEOUT"' python3 -m stretto analyze --json --no-order "$d" > "$d/report.json" 2> "$d/report.err"
    echo $? > "$d/report.rc"
    python3 -m stretto sites "$d" > "$d/sites.txt" 2>> "$d/report.err"
    [ "$(cat "$d/trace.mb")" -gt '"$KEEPMB"' ] && rm -f "$d"/rank-*.jsonl; exit 0'
