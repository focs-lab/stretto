#!/usr/bin/env bash
# Untraced runs of the calls with an observed 2-buffering (T6: mat/tests ex75 -prob 1 at 3 ranks,
# -bs 3 and 5), with Open MPI's eager limit forced down to 0 payload bytes (TCP on the loopback,
# as experiments/zoltan/eager.sh) and at the defaults, RUNS times each, in the harness's test
# directory. A run passes when it exits 0; one that does not end within TIMEOUT seconds hangs.
# Run inside a container of the image of experiments/container/Dockerfile.scan, after scan.sh:
#   docker run --rm --name bscan-eager --cpuset-cpus 4-11,36-43 --memory 16g \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/petsc-suite/eager.sh /h/eager-petsc.csv
# Settings: CASES ("bs ..."), EAGER ("default 0"), RUNS (5), TIMEOUT (60).
set -u
OUT=${1:?usage: eager.sh OUT.csv}
CASES=${CASES:-3 5}; EAGER=${EAGER:-default 0}; RUNS=${RUNS:-5}; TIMEOUT=${TIMEOUT:-60}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
COMMIT=$(python3 "$REPO/experiments/provenance.py")
T=/h/build/petsc-plain/bscan/tests/mat/tests
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
[ -f "$OUT" ] || echo "case,eager,run,result,rc,seconds,commit" > "$OUT"
for i in $(seq 1 "$RUNS"); do
  for bs in $CASES; do
    for e in $EAGER; do
      mca=()
      [ "$e" != default ] && mca=(--mca btl self,tcp --mca btl_tcp_if_include lo
                                  --mca btl_tcp_eager_limit $((e + 56)) --mca btl_self_eager_limit $((e + 56)))
      t0=$(date +%s.%N)
      (cd "$T" && timeout -k 10 "$TIMEOUT" /usr/bin/mpirun --bind-to none -np 3 "${mca[@]}" ./ex75 -petsc_ci \
         -mat_ignore_lower_triangular -bs "$bs" -prob 1) > /dev/null 2>&1 < /dev/null; rc=$?
      s=$(echo "$(date +%s.%N) - $t0" | bc)
      res=fail; [ $rc = 0 ] && res=pass; [ $rc = 124 ] && res=hang
      echo "ex75-bs$bs,$e,$i,$res,$rc,$s,$COMMIT" >> "$OUT"
    done
  done
done
