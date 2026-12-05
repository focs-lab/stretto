#!/usr/bin/env bash
# Build ParMETIS (main, with GKlib and METIS main; shallow clones at /h/src/{GKlib,METIS,ParMETIS})
# and its test programs for the blind scan of 4 Dec 2026: gcc 13 and Open MPI 4.1.6, 32-bit
# indices, static libraries, its own flags with gdb=1 (-g, no optimisation). Run inside a container of the image of
# experiments/container/Dockerfile.scan, the work directory mounted at /h (build trees and the
# install prefix under /h/build/parmetis-plain):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 8g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/parmetis/build.sh
# JOBS (default 8) bounds the parallel jobs.
set -euo pipefail
JOBS=${JOBS:-8}
B=/h/build/parmetis-plain P=/h/build/parmetis-plain/prefix
rm -rf $B; mkdir -p $B
for c in GKlib METIS ParMETIS; do
  git -C /h/src/$c log -1 --format="$c %H %cd"
  cp -r /h/src/$c $B/$c; rm -rf $B/$c/.git
done
F=(-DCMAKE_C_FLAGS="-O2 -g1" -DCMAKE_BUILD_TYPE=None -DCMAKE_INSTALL_PREFIX=$P)
cmake -S $B/GKlib -B $B/GKlib/b -DCMAKE_C_COMPILER=/usr/bin/gcc "${F[@]}" > $B.cmake.log 2>&1
make -C $B/GKlib/b -j "$JOBS" install > $B.build.log 2>&1
make -C $B/METIS config cc=/usr/bin/gcc gdb=1 prefix=$P gklib_path=$P >> $B.cmake.log 2>&1
make -C $B/METIS/build -j "$JOBS" install >> $B.build.log 2>&1   # the top Makefile passes MAKEFLAGS on badly
make -C $B/ParMETIS config cc=/usr/bin/mpicc.openmpi gdb=1 prefix=$P gklib_path=$P metis_path=$P \
  >> $B.cmake.log 2>&1
make -C $B/ParMETIS/build/Linux-x86_64 -j "$JOBS" install >> $B.build.log 2>&1
ls $P/bin
