#!/usr/bin/env bash
# Build gslib (master, shallow clone at /h/src/gslib) and its C tests for the blind scan of 4 Dec
# 2026: gcc 13 and Open MPI 4.1.6, -O2 -g1, nonblocking collectives on (NBC=1, as the shipped
# tests/run_tests.sh builds them). Run inside a container of the image of
# experiments/container/Dockerfile.scan, the work directory mounted at /h (build tree
# /h/build/gslib-plain):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 8g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/gslib/build.sh
# JOBS (default 8) bounds the parallel jobs.
set -euo pipefail
JOBS=${JOBS:-8}
S=/h/src/gslib B=/h/build/gslib-plain
git -C $S log -1 --format="gslib %H %cd"
rm -rf $B; mkdir -p /h/build; cp -r $S $B; rm -rf $B/.git
make -C $B -j "$JOBS" CC=/usr/bin/mpicc.openmpi CFLAGS="-O2 -g1" NBC=1 tests > $B.build.log 2>&1 \
  || { tail -20 $B.build.log; exit 1; }
ls $B/tests | grep -v '\.' | tr '\n' ' '; echo
