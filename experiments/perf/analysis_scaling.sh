#!/usr/bin/env bash
# The analysis's time and peak memory with 1, 4 and 8 workers, and the base commit's alone, on
# the traces named (README.md). Each analysis runs alone under /usr/bin/time, as
# `python3 -m stretto analyze --no-sp` (the scale series' setting), with its text report kept.
#   BASE      a copy of the base commit (its analysis directory is used)
#   WORKERS   worker counts of this repository's analysis (default 1 4 8)
#   REPS      repetitions (default 1); each repetition runs every setting once, in turn
#   SKIP_BASE trace names whose base analysis is not run (it would not fit the memory)
#   CSV       the table (default experiments/results/perf/analysis.csv)
# usage: experiments/perf/analysis_scaling.sh <name>=<trace dir> ...
# A row per analysis: trace, records (lines of the trace), code (base|new), workers, rep,
# seconds, peak_mb (the maximum resident set of one process, /usr/bin/time), pss_mb (the peak,
# sampled each second, of the proportional set size summed over the analysis and its workers:
# memory a fork shares is counted once), status (the analysis's exit status), report_md5 (of the
# text report), same (1: the report equals the base's of the same repetition; empty without a
# base run), commit, base_commit.
set -uo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"
: "${BASE:?a copy of the base commit}"
CSV="${CSV:-$R/experiments/results/perf/analysis.csv}"; mkdir -p "$(dirname "$CSV")"
COMMIT="${STRETTO_COMMIT:-$(python3 "$R/experiments/provenance.py")}"
BCOMMIT="$(cat "$BASE/COMMIT")"
WORK="${WORK:-/tmp/stretto-perf}"; mkdir -p "$WORK"
[ -f "$CSV" ] || echo "trace,records,code,workers,rep,seconds,peak_mb,pss_mb,status,report_md5,same,commit,base_commit" > "$CSV"
pss() {   # the summed PSS (kB) of the processes of group $1
    local s=0 p v
    for p in $(pgrep -g "$1"); do
        v=$(awk '/^Pss:/ {print $2}' "/proc/$p/smaps_rollup" 2>/dev/null) && s=$((s + ${v:-0}))
    done
    echo $s
}
for rep in $(seq 1 "${REPS:-1}"); do
for spec in "$@"; do
    name=${spec%%=*}; dir=${spec#*=}
    recs=$(cat "$dir"/rank-*.jsonl | wc -l)
    base_md5=
    settings="base:1"; case " ${SKIP_BASE:-} " in *" $name "*) settings=;; esac
    for setting in $settings $(for w in ${WORKERS:-1 4 8}; do echo new:$w; done); do
        code=${setting%:*}; w=${setting#*:}
        src="$R/analysis"; [ "$code" = base ] && src="$BASE/analysis"
        out="$WORK/$name.$code.$w.txt"
        args=(--no-sp); [ "$code" = new ] && args+=(--workers "$w")
        PYTHONPATH="$src" STRETTO_COMMIT=fixed setsid /usr/bin/time -f '%e %M' -o "$WORK/time" \
            python3 -m stretto analyze "${args[@]}" "$dir" > "$out" 2> "$WORK/err" &
        pid=$!; peak=0
        while kill -0 "$pid" 2> /dev/null; do
            s=$(pss "$pid"); [ "$s" -gt "$peak" ] && peak=$s
            sleep 1
        done
        wait "$pid"; st=$?
        read -r secs kb < <(tail -1 "$WORK/time")
        md5=$(md5sum < "$out" | cut -c1-12)
        [ "$code" = base ] && base_md5=$md5
        same=; [ -n "$base_md5" ] && same=$([ "$md5" = "$base_md5" ] && echo 1 || echo 0)
        echo "$name,$recs,$code,$w,$rep,$secs,$((${kb:-0} / 1024)),$((peak / 1024)),$st,$md5,$same,$COMMIT,$BCOMMIT" | tee -a "$CSV"
    done
done
done
