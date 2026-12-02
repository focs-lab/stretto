#!/usr/bin/env bash
# Build SuperLU_DIST (master) with its CTest suite (TEST: the CI drivers p?test_ci and the
# p?test grids; EXAMPLE: the drivers on the shipped matrices), MPI only (no OpenMP), single,
# double and complex precision, Ubuntu's reference BLAS, no ParMETIS, gcc 13 and Open MPI 4.1.6,
# and the tracer and replay library. Run inside a container of the image built from
# experiments/container/Dockerfile.scan, the work directory mounted at /h (source
# /h/src/superlu_dist, the repository at /h/repo, the build tree /h/build/superlu-<variant>):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/superlu-suite/build.sh
# JOBS (default 16) bounds the parallel jobs. VARIANT (default plain) names the tree; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to a copy of the source.
set -euo pipefail
JOBS=${JOBS:-16} VARIANT=${VARIANT:-plain}
R=/h/repo
git -C /h/src/superlu_dist log -1 --format='SuperLU_DIST %H %cd'
make -s -C $R/tracer MPI=openmpi > /dev/null
make -s -C $R/replay MPI=openmpi > /dev/null
src=/h/src/superlu_dist
if [ "$VARIANT" != plain ]; then
  src=/h/build/superlu-src-$VARIANT; rm -rf "$src"; cp -r /h/src/superlu_dist "$src"; rm -rf "$src/.git"
  patch -s -d "$src" -p1 < "${PATCH:?PATCH names the patch of the variant}"
fi
B=/h/build/superlu-$VARIANT
rm -rf "$B"
cmake -S "$src" -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DCMAKE_C_FLAGS_RELWITHDEBINFO="-O2 -g1" -DCMAKE_CXX_FLAGS_RELWITHDEBINFO="-O2 -g1" \
  -DCMAKE_C_COMPILER=/usr/bin/mpicc.openmpi -DCMAKE_CXX_COMPILER=/usr/bin/mpicxx.openmpi \
  -DMPIEXEC_EXECUTABLE=/usr/bin/mpirun.openmpi -Denable_openmp=OFF -Denable_python=OFF \
  -DXSDK_ENABLE_Fortran=OFF -DTPL_ENABLE_PARMETISLIB=OFF -DTPL_ENABLE_INTERNAL_BLASLIB=OFF \
  -DTPL_BLAS_LIBRARIES=/usr/lib/x86_64-linux-gnu/libblas.so -DBUILD_SHARED_LIBS=ON \
  -Denable_tests=ON -Denable_examples=ON > "$B.cmake.log"
ninja -C "$B" -j "$JOBS" > "$B.build.log"
(cd "$B" && ctest -N) > "$B.tests.txt"
tail -n 1 "$B.tests.txt"
