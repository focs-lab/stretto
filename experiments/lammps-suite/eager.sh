#!/usr/bin/env bash
# Untraced runs of shipped examples, with Open MPI's eager limit forced down to EAGER payload
# bytes (TCP on the loopback, the least limit Open MPI accepts being its 56-byte header, as
# experiments/zoltan/eager.sh) and at the defaults, with the builds of VARIANTS (plain: build.sh;
# fix: build.sh with VARIANT=fix PATCH=fix-rcb.patch), RUNS times each. A run passes when it
# exits 0 and writes its final "Total wall time" line; one that does not end within TIMEOUT
# seconds is a hang. Each run's log.lammps is kept (WORK/<variant>-<case>-e<eager>-<i>.log) to
# compare the variants' thermodynamic output (same_answers.sh). Run inside a container of the
# image of experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-eager --cpuset-cpus 4-11,36-43 --memory 16g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/lammps-suite/eager.sh /h/eager-lammps /h/eager-lammps.csv
# Settings: CASES ("dir:input:np ..."), VARIANTS ("plain fix"), EAGER ("default 0"), RUNS (5),
# TIMEOUT (120).
set -u
W=${1:?usage: eager.sh WORK OUT.csv}; OUT=${2:?}
CASES=${CASES:-balance:balance:2 balance:balance.bond.fast:2 balance:balance.neigh.rcb:2 grid:grid.2d:4 grid:grid.3d:4 balance:balance.clock.static:2 melt:melt:4}
VARIANTS=${VARIANTS:-plain fix}; EAGER=${EAGER:-default 0}; RUNS=${RUNS:-5}; TIMEOUT=${TIMEOUT:-120}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
COMMIT=$(python3 "$REPO/experiments/provenance.py")
S=/h/src/lammps
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
mkdir -p "$W"
[ -f "$OUT" ] || echo "case,np,variant,eager,run,result,rc,seconds,commit" > "$OUT"
for i in $(seq 1 "$RUNS"); do
  for c in $CASES; do
    IFS=: read -r ex n np <<< "$c"
    for v in $VARIANTS; do
      for e in $EAGER; do
        mca=()
        [ "$e" != default ] && mca=(--mca btl self,tcp --mca btl_tcp_if_include lo
                                    --mca btl_tcp_eager_limit $((e + 56)) --mca btl_self_eager_limit $((e + 56)))
        r=$(mktemp -d); mkdir -p "$r/x"; cp -r "$S/examples/$ex" "$r/x/$ex"; ln -s "$S/potentials" "$r/potentials"
        log=$W/$v-$ex-$n-e$e-$i.log
        t0=$(date +%s.%N)
        (cd "$r/x/$ex" && timeout -k 10 "$TIMEOUT" /usr/bin/mpirun --bind-to none -np "$np" "${mca[@]}" \
           -x OMP_NUM_THREADS "/h/build/lammps-$v/lmp" -in "in.$n" -log "$log" -screen none) \
           > /dev/null 2>&1 < /dev/null; rc=$?
        s=$(echo "$(date +%s.%N) - $t0" | bc)
        res=fail; [ $rc = 0 ] && grep -q "^Total wall time" "$log" && res=pass
        [ $rc = 124 ] && res=hang
        [ $rc = 137 ] && [ "$(echo "$s >= $TIMEOUT" | bc)" = 1 ] && res=hang
        echo "$ex-$n,$np,$v,$e,$i,$res,$rc,$s,$COMMIT" >> "$OUT"
        rm -rf "$r"
      done
    done
  done
done
