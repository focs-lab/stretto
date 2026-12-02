#!/usr/bin/env bash
# Apply (or, with -R, revert) fixes to the Trilinos source tree of build.sh and rebuild what they
# touch in /h/build/trilinos-plain (ninja), so that eager.sh can run the same tests with them: the
# build tree is the "fix" variant while they are applied. Run inside a container of the image of
# experiments/container/Dockerfile.scan, after build.sh:
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/trilinos/patch-build.sh [-R] zoltan|zoltan2 ...
# zoltan: ../zoltan/fix-buffering.patch (Zoltan_Comm_Exchange_Sizes and the RCB/RIB exchanges,
# report 17); zoltan2: fix-zoltan2-exchange-sizes.patch. JOBS (default 12).
set -euo pipefail
R=/h/repo S=/h/src/Trilinos/packages B=/h/build/trilinos-plain
rev=(); [ "${1:-}" = -R ] && { rev=(-R); shift; }
for p in "$@"; do
  case $p in
    zoltan) patch "${rev[@]}" -s -p1 -d $S/zoltan < $R/experiments/zoltan/fix-buffering.patch;;
    zoltan2) patch "${rev[@]}" -s -p1 -d $S/zoltan2 < $R/experiments/trilinos/fix-zoltan2-exchange-sizes.patch;;
    *) echo "no $p"; exit 2;;
  esac
done
ninja -C $B -j "${JOBS:-12}" > $B.patch-build.log 2>&1 || { tail -30 $B.patch-build.log; exit 1; }
grep -c 'Building' $B.patch-build.log || true
