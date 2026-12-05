#!/usr/bin/env bash
# Untraced runs of the cases whose traces have an observed 2-buffering (M4), and of one without,
# with the Open MPI build of build.sh (MPI=openmpi), Open MPI's eager limit forced down to EAGER
# payload bytes (TCP on the loopback, the least limit Open MPI accepts being its 56-byte header,
# as experiments/zoltan/eager.sh) and at the defaults, RUNS times each. A run passes when it exits
# 0 and prints the right solution (all ones for the generated grids, (1, 2) for c_example); a run
# that does not end within TIMEOUT seconds is a hang. Run inside a container of the image built
# from Dockerfile here, after scan.sh (its WORK/inputs):
#   docker run --rm --name bscan-eager --cpuset-cpus 4-11,36-43 --memory 16g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-mumps:24.04 \
#     /h/repo/experiments/mumps/eager.sh /h/scan-mumps /h/eager-mumps.csv
# Settings: CASES ("name:np:program:input ..."), EAGER ("default 0"), RUNS (5), TIMEOUT (120).
set -u
W=${1:?usage: eager.sh SCANWORK OUT.csv}; OUT=${2:?}
CASES=${CASES:-c_example:3:c_example:- dsimpletest-grid40:3:dsimpletest:grid40 dsimpletest-grid40:4:dsimpletest:grid40 zsimpletest-grid20:4:zsimpletest:grid20-cmplx dsimpletest-grid20:4:dsimpletest:grid20 dsimpletest-grid20:2:dsimpletest:grid20}
EAGER=${EAGER:-default 0}; RUNS=${RUNS:-5}; TIMEOUT=${TIMEOUT:-120}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
COMMIT=$(python3 "$REPO/experiments/provenance.py")
E=/h/build/mumps-plain-openmpi/examples
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
[ -f "$OUT" ] || echo "case,np,eager,run,result,rc,seconds,commit" > "$OUT"
for i in $(seq 1 "$RUNS"); do
  for c in $CASES; do
    IFS=: read -r name np prog in <<< "$c"
    inp=/dev/null; [ "$in" != - ] && inp=$W/inputs/$in
    for e in $EAGER; do
      mca=()
      [ "$e" != default ] && mca=(--mca btl self,tcp --mca btl_tcp_if_include lo
                                  --mca btl_tcp_eager_limit $((e + 56)) --mca btl_self_eager_limit $((e + 56)))
      log=$(mktemp)
      t0=$(date +%s.%N)
      timeout -k 10 "$TIMEOUT" /usr/bin/mpirun --bind-to none -np "$np" "${mca[@]}" "$E/$prog" < "$inp" > "$log" 2>&1; rc=$?
      s=$(echo "$(date +%s.%N) - $t0" | bc)
      res=fail
      if [ $rc = 0 ]; then
        if [ "$prog" = c_example ]; then grep -q 'Solution is : (    1.00      2.00)' "$log" && res=pass
        else
          # every value of the solution line within 1e-8 of 1 (the complex drivers print pairs
          # with imaginary parts 0)
          tr -s ' (),' '\n' < <(grep 'Solution is' "$log" | sed 's/Solution is//') |
            awk 'NF && $1+0 == $1 { if ($1 != 0 && ($1 < 1 - 1e-8 || $1 > 1 + 1e-8)) bad = 1; n++ }
                 END { exit !(n > 0 && !bad) }' && res=pass
        fi
      fi
      [ $rc = 124 ] && res=hang
      [ $rc = 137 ] && [ "$(echo "$s >= $TIMEOUT" | bc)" = 1 ] && res=hang
      echo "$name,$np,$e,$i,$res,$rc,$s,$COMMIT" >> "$OUT"
      rm -f "$log"
    done
  done
done
