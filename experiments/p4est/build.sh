#!/usr/bin/env bash
# Build p4est (develop, shallow clone at /h/src/p4est with its libsc submodule) and its tests for
# the blind scan of 4 Dec 2026: CMake with MPI, gcc 13 and Open MPI 4.1.6, -O2 -g1, ctest's
# MPIEXEC_EXECUTABLE set to ../petsc-suite/mpiexec, the traced mpirun (scan.sh). Run inside a
# container of the image of experiments/container/Dockerfile.scan, the work directory mounted at
# /h (build tree /h/build/p4est-plain):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 16g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/p4est/build.sh
# JOBS (default 8) bounds the parallel jobs.
set -euo pipefail
JOBS=${JOBS:-8}
R=/h/repo S=/h/src/p4est B=/h/build/p4est-plain
git -C $S log -1 --format="p4est %H %cd"; git -C $S/sc log -1 --format="libsc %H %cd"
make -s -C $R/tracer MPI=openmpi > /dev/null
rm -rf $B; mkdir -p $B
cmake -S $S -B $B -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_C_FLAGS_RELWITHDEBINFO="-O2 -g1" \
  -DCMAKE_C_COMPILER=/usr/bin/mpicc.openmpi -Dmpi=ON -DMPIEXEC_EXECUTABLE=$R/experiments/petsc-suite/mpiexec \
  -DMPIEXEC_MAX_NUMPROCS=4 > $B.cmake.log 2>&1 || { tail -30 $B.cmake.log; exit 1; }
ninja -C $B -j "$JOBS" > $B.build.log 2>&1 || { tail -30 $B.build.log; exit 1; }
ctest --test-dir $B -N | tail -1
