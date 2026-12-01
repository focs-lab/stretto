#!/usr/bin/env bash
# Untraced zdrive runs of the inputs whose traces have an observed 2-buffering (the scan's O1 and
# O2), with Open MPI's eager limit forced down to EAGER payload bytes (TCP on the loopback, the
# least limit Open MPI accepts being its 56-byte header, as experiments/starpu/eager.sh) and at the
# defaults, at the test directory's process count, RUNS times each. A run that does not end within
# TIMEOUT seconds is a hang (exit 124, or 137 when mpirun itself had to be killed 10 s later). Run
# inside a container of the DOLFINx image, after build.sh:
#   docker run --rm --name zol-eager --cpuset-cpus 0-7,40-47 --memory 16g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/zol-work:/h -w /h dfx-exp:24.04 \
#     /h/repo/experiments/zoltan/eager.sh /h/eager.csv
# Settings: CASES ("dir:input ..."), EAGER ("default 0"), RUNS (5), TIMEOUT (60), VARIANT (plain:
# the build of build.sh; a patched build with its own VARIANT).
set -u
OUT=${1:?usage: eager.sh OUT.csv}
CASES=${CASES:-ch_bug:zdrive.inp.rcb ch_bug:zdrive.inp.rib ch_bug:zdrive.inp.hsfc ch_simple:zdrive.inp.rcb}
EAGER=${EAGER:-default 0}; RUNS=${RUNS:-5}; TIMEOUT=${TIMEOUT:-60}; VARIANT=${VARIANT:-plain}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
COMMIT=$(python3 "$REPO/experiments/provenance.py")
S=/h/src/zoltan/test Z=/h/build/zoltan-$VARIANT/src/driver/zdrive.exe
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
[ -f "$OUT" ] || echo "dir,input,variant,eager,run,result,rc,seconds,commit" > "$OUT"
for i in $(seq 1 "$RUNS"); do
  for c in $CASES; do
    t=${c%%:*} inp=${c#*:}
    np=$(sed -n 's/^ *SET(ZOLTANNUMPROCS \([0-9]*\)).*/\1/p' "$S/$t/CMakeLists.txt" | head -1)
    for e in $EAGER; do
      w=$(mktemp -d); cp -r "$S/$t" "$w/$t"
      mca=()
      [ "$e" != default ] && mca=(--mca btl self,tcp --mca btl_tcp_if_include lo
                                  --mca btl_tcp_eager_limit $((e + 56)) --mca btl_self_eager_limit $((e + 56)))
      t0=$(date +%s.%N)
      (cd "$w/$t" && timeout -k 10 "$TIMEOUT" mpirun --bind-to none -np "$np" "${mca[@]}" "$Z" "$inp") \
        > "$w/log" 2>&1 < /dev/null; rc=$?
      s=$(echo "$(date +%s.%N) - $t0" | bc)
      res=fail; [ $rc = 0 ] && res=pass; [ $rc = 124 ] && res=hang
      [ $rc = 137 ] && [ "$(echo "$s >= $TIMEOUT" | bc)" = 1 ] && res=hang
      echo "$t,$inp,$VARIANT,$e,$i,$res,$rc,$s,$COMMIT" >> "$OUT"
      rm -rf "$w"
    done
  done
done
