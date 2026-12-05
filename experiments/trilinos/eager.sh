#!/usr/bin/env bash
# Untraced runs of the launches of a cases file (as ../scan_cases.sh: name, ranks, working
# directory, command), with Open MPI's eager limit forced down to EAGER payload bytes (TCP on the
# loopback, the least limit Open MPI accepts being its 56-byte header, as ../sparta/eager.sh) and
# at the defaults, RUNS times each. A run passes when it exits 0; one that does not end within
# TIMEOUT seconds is a hang. Run inside a container of the image of
# experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-eager --cpuset-cpus 4-11,36-43 --memory 16g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/trilinos/eager.sh CASES.tsv OUT.csv
# Settings: VARIANT (a label for the build in the table, plain), EAGER ("default 0"), RUNS (5),
# TIMEOUT (120). With BACKTRACE=1, each case instead runs once at the forced limit with every
# rank under gdb; after WAIT seconds (30) the ranks are interrupted and their stacks printed.
set -u
C=${1:?usage: eager.sh CASES.tsv OUT.csv}; OUT=${2:?}
VARIANT=${VARIANT:-plain}; EAGER=${EAGER:-default 0}; RUNS=${RUNS:-5}; TIMEOUT=${TIMEOUT:-120}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
COMMIT=$(python3 "$REPO/experiments/provenance.py")
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
forced() { echo --mca btl self,tcp --mca btl_tcp_if_include lo --mca btl_tcp_eager_limit $(($1 + 56)) \
              --mca btl_self_eager_limit $(($1 + 56)); }
if [ "${BACKTRACE:-0}" = 1 ]; then
  while IFS=$'\t' read -r name np cwd cmd; do
    case $name in ''|'#'*) continue;; esac
    o=$(mktemp -d); exe=${cmd%% *}
    # shellcheck disable=SC2046,SC2086
    (cd "$cwd" && timeout -k 5 $((${WAIT:-30} + 60)) /usr/bin/mpirun --bind-to none -np "$np" $(forced 0) \
       --output-filename "$o" gdb -q -batch -ex run -ex bt --args $cmd) > /dev/null 2>&1 < /dev/null &
    sleep "${WAIT:-30}"; pkill -INT -f "^$exe"; sleep 30
    echo "=== $name ($np ranks)"
    for f in "$o"/1/rank.*/stdout; do
      echo "== $(basename "$(dirname "$f")")"
      grep -E '^#' "$f" | grep -vE ' in (__|poll|epoll|opal_|ompi_|mca_|ucs_|ucp_)' | head -8 |
        sed 's/0x[0-9a-f]\{16\} in //; s/ (.*) at / at /'
    done
    pkill -9 -f "^$exe"; pkill -9 -x gdb; wait; rm -rf "$o"
  done < "$C"
  exit 0
fi
[ -f "$OUT" ] || echo "case,np,variant,eager,run,result,rc,seconds,commit" > "$OUT"
for i in $(seq 1 "$RUNS"); do
  while IFS=$'\t' read -r name np cwd cmd; do
    case $name in ''|'#'*) continue;; esac
    for e in $EAGER; do
      mca=(); [ "$e" != default ] && read -r -a mca <<< "$(forced "$e")"
      t0=$(date +%s.%N)
      # shellcheck disable=SC2086
      (cd "$cwd" && timeout -k 10 "$TIMEOUT" /usr/bin/mpirun --bind-to none -np "$np" "${mca[@]}" $cmd) \
        > /dev/null 2>&1 < /dev/null; rc=$?
      s=$(echo "$(date +%s.%N) - $t0" | bc)
      res=fail; [ $rc = 0 ] && res=pass; [ $rc = 124 ] && res=hang
      echo "$name,$np,$VARIANT,$e,$i,$res,$rc,$s,$COMMIT" >> "$OUT"
    done
  done < "$C"
done
