#!/usr/bin/env bash
# Second real application: Nekbone's communication suite (study/apps/Nekbone/test/nek_comm,
# PPLIST=NEKCOMM), the build in which the wildcard-source wrappers of src/comm_mpi.f (crecv,
# irecv: MPI_ANY_SOURCE with the tag as the only selector) are reached: by the ping-pong and
# message-volume tests, whose tags make the sender unique, and by the binary-tree global
# operation (gop), whose children share one tag and can arrive in either order. Built
# with the MPICH wrappers, since Open MPI's Fortran bindings bypass C interposition, traced at
# 8 ranks and analysed. Writes experiments/results/nekbone/{trace8,report8.txt,analyze8.err,
# summary8.txt,run8.log}; summary8.txt is committed. sample: 30 alternatives replayed with the
# pins of their whole horizon and with controls (experiments/replay_sample.py, which analyses
# the trace again), written to replay_sample.csv (committed). With KEEP_TRACES set, the trace is
# kept as nekbone/trace8 and the replays and controls under nekbone/replay_sample (stretto.keep).
# usage: experiments/nekbone/run.sh [build|trace|analyse|summary|sample|all]
set -uo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$R"
MPI=mpich; source scripts/env.sh
source experiments/harness.sh
D=experiments/results/nekbone; mkdir -p "$D"
SRC=study/apps/Nekbone; CASE=$SRC/test/nek_comm; EXE=$CASE/nekbone
export OMP_NUM_THREADS=1 OMPI_MCA_hwloc_base_binding_policy=none
step_build() {
    [ -d "$SRC/src" ] || { echo "$SRC missing: third_party/fetch.sh apps" >&2; return 1; }
    # makenek fixes the compilers and the source path inside the script: a local copy sets them
    sed -e "s|^SOURCE_ROOT=.*|SOURCE_ROOT=\"$R/$SRC/src\"|" -e 's|^F77=.*|F77="mpif77.mpich"|' -e 's|^CC=.*|CC="mpicc.mpich"|' \
        "$CASE/makenek" > "$CASE/makenek.local"
    (cd "$CASE" && rm -f nekbone && bash makenek.local nekbone > "$R/$D/build.log" 2>&1)
    [ -x "$EXE" ] && echo "built $EXE" || { echo "build failed: $(tail -n 3 "$D/build.log")" >&2; return 1; }
}
step_trace() {
    [ -x "$EXE" ] || { echo "$EXE missing: $0 build" >&2; return 1; }
    need_lib "$TRACER" tracer
    rm -rf "$D/trace8"; mkdir -p "$D/trace8"
    local s0=$SECONDS rc res
    (cd "$CASE" && TIMEOUT=600 mpi_run 8 "STRETTO_TRACE_DIR=$R/$D/trace8" "LD_PRELOAD=$TRACER" "OMP_NUM_THREADS=1" -- ./nekbone data > "$R/$D/run8.log" 2>&1)
    rc=$?
    res=$(TIMEOUT=600 MPI_RUN_SECONDS=$((SECONDS - s0)) classify_rc $rc "$D/run8.log")
    keep_trace "$D/trace8" nekbone trace8 || return 1
    echo "traced run: $res, $(cat "$D"/trace8/rank-*.jsonl 2>/dev/null | wc -l) records"
    # a traced run that did not finish is no trace of Nekbone's run: the steps after it would analyse a fragment
    [ "$res" = FINISHED ] || { echo "HARNESS-ERROR: the traced run ended $res (log: $D/run8.log)" >&2; return 1; }
}
step_analyse() {
    /usr/bin/time -f 'analysis %e s, %M KB' python3 -m stretto analyze --no-sp --verbose "$D/trace8" > "$D/report8.txt" 2> "$D/analyze8.err"
    # 0 or 1 (an error class found) is an analysis; 2 and 3 are failures, and summary8.txt, which is
    # committed, is not written from them
    local rc=$?
    [ $rc -le 1 ] || { echo "HARNESS-ERROR: the analysis exited with status $rc (log: $D/analyze8.err)" >&2; return 1; }
    step_summary
}
step_summary() {
    # summary8.txt is what docs/results.md reads and what is committed
    { grep -m1 '^trace:' "$D/report8.txt"
      echo "findings by class: $(grep -o '^\[ *[0-9a-z-]* *\]' "$D/report8.txt" | tr -d '[] ' | sort | uniq -c | awk '{printf "%s %s, ", $2, $1}' | sed 's/, $//')"
      echo "rejected alternatives: $(grep -c "^  x " "$D/report8.txt")"
      echo "rejected by reason: $(grep "^  x " "$D/report8.txt" | sed 's/.*: //' | sort | uniq -c | awk '{n=$1; $1=""; printf "%s%s %s", s, substr($0, 2), n; s="; "}')"
      echo "records: $(cat "$D"/trace8/rank-*.jsonl | wc -l)"
      echo "host: $(hostname), one process; $(tail -1 "$D/analyze8.err")"
      echo "analysis commit: ${STRETTO_COMMIT:-$(python3 experiments/provenance.py)}"
    } > "$D/summary8.txt"
    cat "$D/summary8.txt"
}
step_sample() {
    need_lib "$PINLIB" replay
    # the replays run ./nekbone data from the case directory, as the traced run did
    # FROM_CSV: replay the alternatives of that earlier sample instead (its finding column), into
    # SAMPLE_OUT (default the committed table's place)
    (cd "$CASE" && python3 "$R/experiments/replay_sample.py" --sample 30 --timeout 600 --mpi mpich \
        ${FROM_CSV:+--from-csv "$R/$FROM_CSV"} --out "$R/${SAMPLE_OUT:-$D/replay_sample.csv}" "$R/$D/trace8" 8 ./nekbone data)
}
for step in "${@:-all}"; do
    case "$step" in
        build) step_build;; trace) step_trace;; analyse) step_analyse;; summary) step_summary;;
        sample) step_sample;;
        all) step_build && step_trace && step_analyse && step_sample;;
        *) echo "usage: $0 [build|trace|analyse|summary|sample|all]" >&2; exit 2;;
    esac || exit 1
done
