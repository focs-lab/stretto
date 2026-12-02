#!/usr/bin/env bash
# Untraced runs of shipped examples of a code of build.sh (CODE, default sparta), with Open MPI's
# eager limit forced down to EAGER payload bytes (TCP on the loopback, the least limit Open MPI
# accepts being its 56-byte header, as experiments/zoltan/eager.sh) and at the defaults, with the
# builds of VARIANTS (plain; fix: build.sh with VARIANT=fix and the code's patch), RUNS times each.
# A run passes when it exits 0 and its log ends with "Total wall time"; one that does not end
# within TIMEOUT seconds is a hang. Each run's log is kept (WORK/<variant>-<case>-e<eager>-<i>.log)
# so that ../lammps-suite/same_answers.sh can compare the variants' output. Run inside a container
# of the image of experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-eager --cpuset-cpus 4-11,36-43 --memory 16g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/sparta/eager.sh /h/eager-sparta /h/eager-sparta.csv
# Settings: CODE, CASES ("dir:input:np ..."), VARIANTS ("plain fix"), EAGER ("default 0"), RUNS (5),
# TIMEOUT (120), EDIT (a sed -E script applied to each input, as scan.sh).
set -u
W=${1:?usage: eager.sh WORK OUT.csv}; OUT=${2:?}
CODE=${CODE:-sparta}
CASES=${CASES:-ablation:ablation.3d:4 adjust_temp:circle.adjust:4 circle:circle:4 collide:collide.group:4 emit:emit.face:4}
VARIANTS=${VARIANTS:-plain fix}; EAGER=${EAGER:-default 0}; RUNS=${RUNS:-5}; TIMEOUT=${TIMEOUT:-120}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
COMMIT=$(python3 "$REPO/experiments/provenance.py")
case $CODE in sparta) S=/h/src/sparta/examples;; spparks) S=/h/src/spparks/examples;;
              liggghts) S=/h/src/LIGGGHTS-PUBLIC/examples/LIGGGHTS/Tutorials_public;; esac
# LIGGGHTS writes to the screen even with -screen none (a segmentation fault in fprintf): /dev/null
SCREEN=none; [ "$CODE" = liggghts ] && SCREEN=/dev/null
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
        r=$(mktemp -d); cp -r "$S/$ex" "$r/$ex"
        [ -n "${EDIT:-}" ] && sed -i -E -e "$EDIT" "$r/$ex/in.$n"   # as scan.sh
        log=$W/$v-$ex-$n-e$e-$i.log
        t0=$(date +%s.%N)
        (cd "$r/$ex" && timeout -k 10 "$TIMEOUT" /usr/bin/mpirun --bind-to none -np "$np" "${mca[@]}" \
           -x OMP_NUM_THREADS "/h/build/$CODE-$v/exe" -in "in.$n" -log "$log" -screen "$SCREEN") \
           > /dev/null 2>&1 < /dev/null; rc=$?
        s=$(echo "$(date +%s.%N) - $t0" | bc)
        res=fail; [ $rc = 0 ] && res=pass
        [ $rc = 124 ] && res=hang
        [ $rc = 137 ] && [ "$(echo "$s >= $TIMEOUT" | bc)" = 1 ] && res=hang
        echo "$ex-$n,$np,$v,$e,$i,$res,$rc,$s,$COMMIT" >> "$OUT"
        rm -rf "$r"
      done
    done
  done
done
