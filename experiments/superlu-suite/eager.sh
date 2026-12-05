#!/usr/bin/env bash
# Untraced runs of tests whose traces have an observed 2-buffering (S3), with Open MPI's eager
# limit forced down to EAGER payload bytes (TCP on the loopback, the least limit Open MPI accepts
# being its 56-byte header, as experiments/zoltan/eager.sh) and at the defaults, RUNS times each,
# each test with its own command and environment from the scan's tests.tsv. A run passes when it
# exits 0 (the CI driver checks its errors and prints SLU_CI_RESULT) and fails otherwise; one
# that does not end within TIMEOUT seconds is a hang. Run inside a container of the image of
# experiments/container/Dockerfile.scan, after scan.sh:
#   docker run --rm --name bscan-eager --cpuset-cpus 4-11,36-43 --memory 16g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/superlu-suite/eager.sh /h/scan-superlu /h/eager-superlu.csv
# Settings: TESTS (names in tests.tsv), EAGER ("default 0"), RUNS (5), TIMEOUT (120).
set -u
S=${1:?usage: eager.sh SCANDIR OUT.csv}; OUT=${2:?}
TESTS=${TESTS:-pdtest_2x3_1_2_8_20_SP pdtest_5x1_3_2_8_20_SP ci_d_2d_2x3_modes ci_z_2d_3x1_modes ci_d_3d_2x1x2_modes_v0 ci_s_3d_1x1x4_modes_v1 pddrive}
EAGER=${EAGER:-default 0}; RUNS=${RUNS:-5}; TIMEOUT=${TIMEOUT:-120}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
COMMIT=$(python3 "$REPO/experiments/provenance.py")
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
[ -f "$OUT" ] || echo "test,np,eager,run,result,rc,seconds,commit" > "$OUT"
for i in $(seq 1 "$RUNS"); do
  for name in $TESTS; do
    IFS=$'\t' read -r _ wd np env cmd < <(awk -F'\t' -v t="$name" '$1 == t' "$S/tests.tsv")
    IFS=$'\t' read -r -a words <<< "$cmd"
    xs=(); IFS=, read -r -a es <<< "$env"
    for e in "${es[@]}"; do [ -n "$e" ] && [ "$e" != - ] && xs+=(-x "$e"); done
    for e in $EAGER; do
      mca=()
      [ "$e" != default ] && mca=(--mca btl self,tcp --mca btl_tcp_if_include lo
                                  --mca btl_tcp_eager_limit $((e + 56)) --mca btl_self_eager_limit $((e + 56)))
      t0=$(date +%s.%N)
      (cd "$wd" && timeout -k 10 "$TIMEOUT" /usr/bin/mpirun --bind-to none -np "$np" "${mca[@]}" \
         ${xs[@]+"${xs[@]}"} "${words[@]}") > /dev/null 2>&1 < /dev/null; rc=$?
      s=$(echo "$(date +%s.%N) - $t0" | bc)
      res=fail; [ $rc = 0 ] && res=pass; [ $rc = 124 ] && res=hang
      [ $rc = 137 ] && [ "$(echo "$s >= $TIMEOUT" | bc)" = 1 ] && res=hang
      echo "$name,$np,$e,$i,$res,$rc,$s,$COMMIT" >> "$OUT"
    done
  done
done
