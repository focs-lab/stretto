#!/usr/bin/env bash
# The tracer's cost per call, before and after the mapped writer of 5 Dec 2026 (README.md).
# Every program runs plain, under the base tracer and under this repository's, in that order
# within each repetition, so that drift of the host spreads over the three.
#   BASE      a copy of the base commit with its tracer built (tracer/bin/mpich)
#   NPB_BIN   NPB 3.4.3 built with the MPICH wrappers (third_party/fetch.sh npb: is ep cg mg lu, S A)
#   OSU       osu-micro-benchmarks 7.4 built with mpicc.mpich (its build directory)
#   NPS       process counts (default 2 4 16), REPS repetitions (default 5)
#   BENCHES   NPB rows as bench.class (default: is ep cg mg lu, S and A)
#   CSV       the table (default experiments/results/perf/tracer.csv)
# usage: experiments/perf/tracer_overhead.sh       (inside stretto-exp:24.04, from the repository root)
# A row per run: program, class, np, rep, config (plain|base|new), wall_s (the launcher's),
# bench_s (NPB's "Time in seconds", in hundredths; OSU: the latency in microseconds at 8 bytes,
# 200 iterations after 20 warm-up ones when the ranks outnumber the processors), records and
# begins (lines of the trace, and of them begin records), bytes (the trace's), result (FINISHED,
# TIMEOUT or rc=N), commit, base_commit. The traces are deleted after each row.
set -uo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"
source "$R/experiments/harness.sh"
: "${BASE:?a copy of the base commit with its tracer built}" "${NPB_BIN:?NPB binaries}" "${OSU:?the OSU build}"
NEW="$R/tracer/bin/mpich/libstretto-trace.so"; OLD="$BASE/tracer/bin/mpich/libstretto-trace.so"
need_file "$NEW" && need_file "$OLD" || exit 1
CSV="${CSV:-$R/experiments/results/perf/tracer.csv}"; mkdir -p "$(dirname "$CSV")"
COMMIT="${STRETTO_COMMIT:-$(python3 "$R/experiments/provenance.py")}"
BCOMMIT="$(cat "$BASE/COMMIT")"
WORK="${WORK:-/tmp/stretto-perf}"; mkdir -p "$WORK"
export OMPI_MCA_rmaps_base_oversubscribe=1
PART="$CSV.part"
echo "program,class,np,rep,config,wall_s,bench_s,records,begins,bytes,result,commit,base_commit" > "$PART"
osu_exe() { [ "$1" = 2 ] && echo "$OSU/c/mpi/pt2pt/standard/osu_latency" || echo "$OSU/c/mpi/pt2pt/standard/osu_multi_lat"; }
for rep in $(seq 1 "${REPS:-5}"); do
for np in ${NPS:-2 4 16}; do
    rows="${BENCHES:-is.S is.A ep.S ep.A cg.S cg.A mg.S mg.A lu.S lu.A} osu.8"
    for row in $rows; do
        prog=${row%.*}; cls=${row#*.}
        if [ "$prog" = osu ]; then
            exe=$(osu_exe "$np"); args=(-m 8:8)
            # more ranks than processors: a message waits for its receiver's time slice (4 ms at
            # 16 ranks on 8 processors, 400 s a run at OSU's default 10 000 iterations)
            [ "$np" -gt "$(nproc)" ] && args+=(-i 200 -x 20)
        else exe="$NPB_BIN/$prog.$cls.x"; args=(); fi
        [ -x "$exe" ] || { echo "HARNESS-ERROR: missing $exe" >&2; exit 1; }
        for cfg in plain base new; do
            td="$WORK/trace"; rm -rf "$td"; log="$WORK/out.log"
            pre=(); [ $cfg = base ] && pre=(-x "LD_PRELOAD=$OLD"); [ $cfg = new ] && pre=(-x "LD_PRELOAD=$NEW")
            s0=$SECONDS; t0=$(date +%s.%N)
            timeout -k 5 1200 /usr/bin/mpirun.openmpi -np "$np" -x STRETTO_TRACE_DIR="$td" ${pre[@]+"${pre[@]}"} "$exe" "${args[@]}" > "$log" 2>&1
            res=$(run_result $? $((SECONDS - s0)) 1200); t1=$(date +%s.%N)
            wall=$(echo "$t1 - $t0" | bc)
            if [ "$prog" = osu ]; then bench=$(awk '$1 == 8 {print $2; exit}' "$log")
            else bench=$(sed -n 's/^ *Time in seconds *= *//p' "$log" | head -1); fi
            recs=0; begins=0; bytes=0
            if [ $cfg != plain ]; then
                recs=$(cat "$td"/rank-*.jsonl | wc -l); begins=$(cat "$td"/rank-*.jsonl | grep -c '"op":"begin"')
                bytes=$(cat "$td"/rank-*.jsonl | wc -c)
            fi
            rm -rf "$td"
            echo "$prog,$cls,$np,$rep,$cfg,$wall,$bench,$recs,$begins,$bytes,$res,$COMMIT,$BCOMMIT" | tee -a "$PART"
        done
    done
done
done
mv "$PART" "$CSV"
