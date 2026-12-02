#!/usr/bin/env bash
# Build Trilinos (develop, shallow clone at /h/src/Trilinos) for the blind scan of 4 Dec 2026:
# the packages Tpetra and Zoltan2 and what they need, with their tests, gcc 13 and Open MPI 4.1.6,
# -O2 -g1, Kokkos's serial back end, double scalars and long long global ordinals only (instantiations
# trimmed so that the tests build in reasonable time), and ctest's MPI launcher set to
# ../petsc-suite/mpiexec, the traced mpirun (scan.sh). Run inside a container of the image of
# experiments/container/Dockerfile.scan, the work directory mounted at /h (build tree
# /h/build/trilinos-plain):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 40g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/trilinos/build.sh
# JOBS (default 12: about 3 GB per compile of a Tpetra test) bounds the parallel jobs.
set -euo pipefail
JOBS=${JOBS:-12}
R=/h/repo S=/h/src/Trilinos B=/h/build/trilinos-plain
git -C $S log -1 --format="trilinos %H %cd"
make -s -C $R/tracer MPI=openmpi > /dev/null
rm -rf $B; mkdir -p $B
cmake -G Ninja -S $S -B $B \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_C_FLAGS_RELWITHDEBINFO="-O2 -g1" \
  -DCMAKE_CXX_FLAGS_RELWITHDEBINFO="-O2 -g1" \
  -DCMAKE_C_COMPILER=/usr/bin/mpicc.openmpi -DCMAKE_CXX_COMPILER=/usr/bin/mpicxx.openmpi \
  -DTrilinos_ENABLE_Fortran=OFF -DTPL_ENABLE_MPI=ON -DMPI_EXEC=$R/experiments/petsc-suite/mpiexec \
  -DMPI_EXEC_MAX_NUMPROCS=4 \
  -DTrilinos_ENABLE_ALL_OPTIONAL_PACKAGES=OFF -DTrilinos_ENABLE_SECONDARY_TESTED_CODE=OFF \
  -DTrilinos_ENABLE_Tpetra=ON -DTrilinos_ENABLE_Zoltan2=ON \
  -DTpetra_ENABLE_TESTS=ON -DZoltan2_ENABLE_TESTS=ON -DZoltan2_ENABLE_EXAMPLES=ON \
  -DTpetra_INST_DOUBLE=ON -DTpetra_INST_FLOAT=OFF -DTpetra_INST_COMPLEX_DOUBLE=OFF \
  -DTpetra_INST_COMPLEX_FLOAT=OFF -DTpetra_INST_INT_INT=OFF -DTpetra_INST_INT_LONG_LONG=ON \
  -DTpetra_INST_INT_LONG=OFF -DTpetra_INST_INT_UNSIGNED=OFF -DTpetra_INST_INT_UNSIGNED_LONG=OFF \
  -DTPL_ENABLE_BLAS=ON -DTPL_ENABLE_LAPACK=ON -DBUILD_SHARED_LIBS=ON \
  > $B.cmake.log 2>&1 || { tail -30 $B.cmake.log; exit 1; }
ninja -C $B -j "$JOBS" > $B.build.log 2>&1 || { tail -30 $B.build.log; exit 1; }
ctest --test-dir $B -N | tail -1
