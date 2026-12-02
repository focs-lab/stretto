#!/usr/bin/env bash
# The campaign's MBI pass over MBI's point-to-point programs outside the 115 (select.py,
# programs.csv), with the campaign's tools and settings (experiments/protocol/RULE.md, Section 5,
# amendments 15, 22, 23 and 44): Stretto's traced run (run_mbi.py), random delays D50 with one run
# (stress_baseline.py, seed 20261124 + pass), MUST 1.11.2 without ThreadSanitizer (suites.py must,
# --must:distributed --must:fanin 4), Open MPI 4.1.6 of stretto-exp:24.04, every rank bound to its
# own hardware thread, T = 30 s per run, R = 10 passes of one run per program. Each pass's table is
# annotated by adapters.py with the campaign's outcome rule and appended to
# results/mbi-p2p/openmpi-<block>.csv, with protocol_job "mbi-p2p|<n> programs|-|<tool>|<setting>|<pass>".
#
# Run on the experiment host from a deployed copy of the repository (COMMIT written, MBI under
# study/apps/MBI). Environment:
#   SLOTS    the CPU sets the jobs run on, separated by spaces; Stretto's and the delays' passes run
#            one per slot at a time, MUST's passes on all of them at once (its tool processes need
#            more than np threads) (default "12-13,44-45 14-15,46-47")
#   STATE    the work directory (default ~/tools/state)
#   MACHINE  the host's name in every row (required)
#   PASSES   the passes to run (default "1 2 3 4 5 6 7 8 9 10")
# usage: run.sh build | calibrate | pass TOOL K CPUS | all | collect
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
STATE="${STATE:-$HOME/tools/state}"
SLOTS="${SLOTS:-12-13,44-45 14-15,46-47}"
PASSES="${PASSES:-1 2 3 4 5 6 7 8 9 10}"
: "${MACHINE:?set MACHINE to the host name the rows carry}"
COMMIT="$(cat "$REPO/COMMIT" 2>/dev/null || git -C "$REPO" rev-parse HEAD)"
T=30                     # the campaign's MBI T for every tool (results/mbi/suite-timeouts.csv)
SEED0=20261124           # external.SUITE_SEED
SUITE=mbi-p2p
N=$(($(wc -l < "$REPO/experiments/mbi-p2p/programs.csv") - 1))
EXP=stretto-exp:24.04
MUSTIMG=stretto-must-u:24.04
BIND=(-e OMPI_MCA_hwloc_base_use_hwthreads_as_cpus=1 -e OMPI_MCA_rmaps_base_mapping_policy=hwthread
      -e OMPI_MCA_hwloc_base_binding_policy=hwthread -e OMPI_MCA_hwloc_base_mem_bind_failure_action=silent
      -e OMPI_MCA_btl_vader_single_copy_mechanism=none)
mkdir -p "$STATE"

# dock NAME IMAGE CPUS cmd...: one container, the campaign's options
dock() {
    local name="$1" image="$2" cpus="$3"; shift 3
    docker run --rm --name "tools-$name" --hostname "$MACHINE" --ulimit core=0 --network none \
        --cpuset-cpus "$cpus" --memory 16g --memory-swap 16g --shm-size 4g \
        --user "$(id -u):$(id -g)" -e HOME=/tmp -e MACHINE="$MACHINE" -e STRETTO_COMMIT="$COMMIT" \
        -e PROTOCOL_STATE=/state -e OMP_NUM_THREADS=2 "${BIND[@]}" \
        -v "$REPO:/w" -v "$STATE:/state" -w /w "$image" bash -c "$*"
}

regex() { echo "\"\$(python3 experiments/protocol/suites.py regex --suite $SUITE${1:+ $1})\""; }

annotate() {    # annotate KIND SRC DST extra-sets...
    local kind="$1" src="$2" dst="$3"; shift 3
    echo "python3 experiments/protocol/adapters.py annotate --kind $kind $src $dst --suite $SUITE --set host=$MACHINE commit=$COMMIT timeout=$T $*"
}

# one pass of one tool: tool in stretto delays must; the rows go to $STATE/rows/<block>-<k>.csv
pass() {
    local tool="$1" k="$2" cpus="$3" jobs="${4:-1}"
    local jd="/state/passes/$tool-$k" sets="cpus=$cpus jobs=$jobs"
    local cmd
    case "$tool" in
    stretto)
        sets+=" protocol_job='$SUITE|$N programs|-|stretto|traced|$k'"
        cmd="python3 experiments/mbi/run_mbi.py --corpus mbi --out $jd/mbi.csv --work $jd/work --jobs 1 --timeout $T --select $(regex)"
        cmd+=" && $(annotate corpus $jd/mbi.csv /state/rows/stretto-traced-$k.csv "$sets")"
        cmd+=" && rm -rf $jd/work"
        dock "stretto-$k" "$EXP" "$cpus" "rm -rf $jd /state/rows/stretto-traced-$k.csv; mkdir -p $jd /state/rows && $cmd" ;;
    delays)
        sets+=" seed=$((SEED0 + k)) protocol_job='$SUITE|$N programs|-|delays|D50|$k'"
        cmd="python3 experiments/stress_baseline.py /state/build/$SUITE.csv --mpi openmpi --runs 1 --jobs 1 --timeout $T"
        cmd+=" --seed $((SEED0 + k)) --out $jd/stress.csv"
        cmd+=" && $(annotate stress $jd/stress.csv /state/rows/delays-D50-$k.csv "$sets")"
        dock "delays-$k" "$EXP" "$cpus" "rm -rf $jd /state/rows/delays-D50-$k.csv; mkdir -p $jd /state/rows && $cmd" ;;
    must)
        sets+=" protocol_job='$SUITE|$N programs|-|must|1.11.2|$k'"
        cmd="python3 experiments/protocol/suites.py must --suite $SUITE --mpi openmpi --table /state/build/$SUITE.csv"
        cmd+=" --out $jd/must.csv --timeout $T --jobs 1"
        cmd+=" && $(annotate must $jd/must.csv /state/rows/must-1.11.2-$k.csv "$sets" --must-column must1112)"
        dock "must-$k" "$MUSTIMG" "$cpus" "rm -rf $jd /state/rows/must-1.11.2-$k.csv; mkdir -p $jd /state/rows && $cmd" ;;
    *) echo "run.sh: no tool $tool" >&2; return 2 ;;
    esac
}

case "${1:-}" in
build)
    # the tracer and the replay library of this commit, then the programs (as suites.py build does
    # for the campaign's suites)
    cpus="${SLOTS// /,}"
    dock build "$EXP" "$cpus" "make -s -C tracer -j 8 && make -s -C replay -j 8 \
        && python3 experiments/protocol/suites.py build --suite $SUITE --mpi openmpi --out /state/build --jobs 4" ;;
calibrate)
    # amendment 15 as a check of T: every program labelled correct once per tool, 300 s at most;
    # T = max(30 s, 10 x the slowest)
    cpus="${SLOTS%% *}"
    jd=/state/calibrate
    dock cal-stretto "$EXP" "$cpus" "mkdir -p $jd && python3 experiments/mbi/run_mbi.py --corpus mbi --out $jd/stretto.csv \
        --work $jd/work --jobs 1 --timeout 300 --select $(regex --correct); rm -rf $jd/work"
    dock cal-delays "$EXP" "$cpus" "python3 experiments/stress_baseline.py /state/build/$SUITE.csv --mpi openmpi --runs 1 --jobs 1 \
        --timeout 300 --seed $SEED0 --out $jd/delays.csv --select $(regex --correct)"
    dock cal-must "$MUSTIMG" "${SLOTS// /,}" "python3 experiments/protocol/suites.py must --suite $SUITE --mpi openmpi \
        --table /state/build/$SUITE.csv --out $jd/must.csv --timeout 300 --jobs 1 --select $(regex --correct)" ;;
pass)
    pass "$2" "$3" "$4" "${5:-1}" ;;
all)
    # Stretto's and the delays' passes, one per slot at a time; then MUST's, one at a time on every slot
    read -r -a slots <<< "$SLOTS"
    todo=()
    for k in $PASSES; do todo+=("stretto $k" "delays $k"); done
    i=0
    while [ $i -lt ${#todo[@]} ]; do
        pids=()
        for s in "${slots[@]}"; do
            [ $i -lt ${#todo[@]} ] || break
            # shellcheck disable=SC2086
            ( rc=0; pass ${todo[$i]} "$s" "${#slots[@]}" > "$STATE/log-${todo[$i]// /-}.txt" 2>&1 || rc=$?
              echo "${todo[$i]} rc=$rc $(date -u +%FT%TZ)" >> "$STATE/done.txt" ) &
            pids+=($!)
            i=$((i + 1))
        done
        wait "${pids[@]}"
    done
    for k in $PASSES; do
        rc=0; pass must "$k" "${SLOTS// /,}" 1 > "$STATE/log-must-$k.txt" 2>&1 || rc=$?
        echo "must $k rc=$rc $(date -u +%FT%TZ)" >> "$STATE/done.txt"
    done ;;
collect)
    # the passes' rows into the block tables of this directory, in pass order (rows.py's union of
    # their columns)
    dock collect "$EXP" "${SLOTS%% *}" "python3 - <<'PY'
import csv, glob, os, sys
sys.path.insert(0, 'experiments/protocol')
import rows
os.makedirs('experiments/mbi-p2p/results/$SUITE', exist_ok=True)
for b in ('stretto-traced', 'delays-D50', 'must-1.11.2'):
    fs = sorted(glob.glob('/state/rows/%s-*.csv' % b), key=lambda f: int(f.rsplit('-', 1)[1][:-4]))
    rs = [r for f in fs for r in rows.read(f)]
    if not rs:
        continue
    fields = []
    for r in rs:
        fields += [c for c in r if c not in fields]
    with open('experiments/mbi-p2p/results/$SUITE/openmpi-%s.csv' % b, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=fields, restval='', lineterminator='\\n')
        w.writeheader()
        w.writerows(rs)
    print(b, len(fs), 'passes', len(rs), 'rows')
PY" ;;
*)
    sed -n '2,22p' "$0"; exit 2 ;;
esac
