#!/usr/bin/env bash
# Build AMReX (3D, MPI and OpenMP, particles, embedded boundaries, linear solvers, FFT, Fortran
# interfaces) with its whole CTest suite (AMReX_ENABLE_TESTS, AMReX_TEST_TYPE=All), gcc 13 and
# Open MPI 4.1.6 or MPICH 4.2.0, and the tracer and replay library for that MPI. Run inside a
# container of the image built from Dockerfile here, the work directory mounted at /h (source
# /h/src/amrex, the repository at /h/repo, build trees /h/build/amrex-<mpi>-<variant>):
#   docker run --rm --name amx-build --cpuset-cpus 0-7,40-47 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/amx-work:/h -w /h amx-exp:24.04 \
#     /h/repo/experiments/amrex/build.sh [openmpi|mpich ...]
# JOBS (default 8) bounds the parallel jobs. VARIANT (default plain) names the tree; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to a copy of the source.
set -euo pipefail
JOBS=${JOBS:-8} VARIANT=${VARIANT:-plain}
R=/h/repo
mpis=("$@"); [ ${#mpis[@]} = 0 ] && mpis=(openmpi)
git -C /h/src/amrex log -1 --format='AMReX %H %cd'
src=/h/src/amrex
if [ "$VARIANT" != plain ]; then
  src=/h/build/amrex-src-$VARIANT; rm -rf "$src"; cp -r /h/src/amrex "$src"; rm -rf "$src/.git"
  patch -s -d "$src" -p1 < "${PATCH:?PATCH names the patch of the variant}"
fi
for m in "${mpis[@]}"; do
  make -s -C $R/tracer MPI=$m > /dev/null
  make -s -C $R/replay MPI=$m > /dev/null
  B=/h/build/amrex-$m-$VARIANT
  rm -rf "$B"
  # a shared library and line tables only (-g1): the test programs fit the disk
  cmake -S "$src" -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo -DAMReX_BUILD_SHARED_LIBS=ON \
    -DCMAKE_C_FLAGS_RELWITHDEBINFO="-O2 -g1" -DCMAKE_CXX_FLAGS_RELWITHDEBINFO="-O2 -g1" \
    -DCMAKE_Fortran_FLAGS_RELWITHDEBINFO="-O2 -g1" \
    -DCMAKE_C_COMPILER=/usr/bin/gcc -DCMAKE_CXX_COMPILER=/usr/bin/g++ -DCMAKE_Fortran_COMPILER=/usr/bin/gfortran \
    -DMPI_C_COMPILER=/usr/bin/mpicc.$m -DMPI_CXX_COMPILER=/usr/bin/mpicxx.$m \
    -DMPI_Fortran_COMPILER=/usr/bin/mpif90.$m -DMPIEXEC_EXECUTABLE=/usr/bin/mpirun.openmpi \
    -DAMReX_SPACEDIM=3 -DAMReX_MPI=ON -DAMReX_OMP=ON -DAMReX_PARTICLES=ON -DAMReX_EB=ON \
    -DAMReX_LINEAR_SOLVERS=ON -DAMReX_FFT=ON -DAMReX_FORTRAN=ON -DAMReX_FORTRAN_INTERFACES=ON \
    -DAMReX_ENABLE_TESTS=ON -DAMReX_TEST_TYPE=All > "$B.cmake.log"
  ninja -C "$B" -j "$JOBS" > "$B.build.log"
  (cd "$B" && ctest -N) > "$B.tests.txt"
  tail -n 1 "$B.tests.txt"
done
