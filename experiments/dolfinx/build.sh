#!/usr/bin/env bash
# Build DOLFINx's C++ library, its unit tests (cpp/test, the program `unittests` that ctest runs
# at 1, 2 and 3 ranks) and the demos that build without PETSc, with Open MPI 4.1.6 and gcc 13;
# Basix (C++ and Python), UFL and FFCx (which the tests' and demos' forms need) from source,
# into a venv of the work directory. Run inside a container of the image built from Dockerfile
# here, the work directory mounted at /h (sources /h/src/{dolfinx,basix,ufl,ffcx}, the
# repository at /h/repo, venv /h/venv, build trees /h/build, installs /h/inst):
#   docker run --rm --name dfx-build --cpuset-cpus 0-7,40-47 --memory 32g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/dfx-work:/h -w /h dfx-exp:24.04 \
#     /h/repo/experiments/dolfinx/build.sh
# JOBS (default 8) bounds the parallel jobs. VARIANT (default plain) names the DOLFINx tree; for
# any other VARIANT, PATCH names a patch applied with patch -p1 to a copy of the source.
set -euo pipefail
JOBS=${JOBS:-8} VARIANT=${VARIANT:-plain}
export CMAKE_BUILD_PARALLEL_LEVEL=$JOBS CC=/usr/bin/gcc CXX=/usr/bin/g++
for r in dolfinx basix ufl ffcx; do git -C /h/src/$r log -1 --format="$r %H %cd"; done
if [ ! -x /h/venv/bin/ffcx ]; then
  python3 -m venv /h/venv
  /h/venv/bin/pip install -q 'numpy>=2' cffi 'setuptools>=77' wheel 'scikit-build-core[pyproject]>=0.11' 'nanobind>=2.5'
  cmake -S /h/src/basix/cpp -B /h/build/basix -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DCMAKE_INSTALL_PREFIX=/h/inst/basix > /h/build/basix.cmake.log
  ninja -C /h/build/basix -j "$JOBS" install > /h/build/basix.build.log
  CMAKE_PREFIX_PATH=/h/inst/basix /h/venv/bin/pip install -q --no-build-isolation --no-deps /h/src/basix/python
  /h/venv/bin/pip install -q --no-build-isolation --no-deps /h/src/ufl /h/src/ffcx
fi
export PATH=/h/venv/bin:$PATH CMAKE_PREFIX_PATH=/h/inst/basix
src=/h/src/dolfinx
if [ "$VARIANT" != plain ]; then
  src=/h/build/dolfinx-src-$VARIANT; rm -rf "$src"; cp -r /h/src/dolfinx "$src"; rm -rf "$src/.git"
  patch -s -d "$src" -p1 < "${PATCH:?PATCH names the patch of the variant}"
fi
B=/h/build/dolfinx-$VARIANT P=/h/inst/dolfinx-$VARIANT
rm -rf "$B" "$P"
cmake -S "$src/cpp" -B "$B/lib" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_INSTALL_PREFIX="$P" \
  -DMPI_C_COMPILER=/usr/bin/mpicc.openmpi -DMPI_CXX_COMPILER=/usr/bin/mpicxx.openmpi \
  -DDOLFINX_ENABLE_PETSC=OFF -DDOLFINX_ENABLE_SLEPC=OFF -DDOLFINX_ENABLE_PARMETIS=ON \
  -DDOLFINX_ENABLE_KAHIP=OFF -DDOLFINX_ENABLE_ADIOS2=OFF -DDOLFINX_ENABLE_SUPERLU_DIST=OFF \
  -DDOLFINX_ENABLE_SCOTCH=OFF > "$B.lib.cmake.log"
ninja -C "$B/lib" -j "$JOBS" install > "$B.lib.build.log"
export CMAKE_PREFIX_PATH=$P:/h/inst/basix
cmake -S "$src/cpp/test" -B "$B/test" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DMPI_C_COMPILER=/usr/bin/mpicc.openmpi -DMPI_CXX_COMPILER=/usr/bin/mpicxx.openmpi > "$B.test.cmake.log"
ninja -C "$B/test" -j "$JOBS" > "$B.test.build.log"
cmake -S "$src/cpp/demo" -B "$B/demo" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DMPI_C_COMPILER=/usr/bin/mpicc.openmpi -DMPI_CXX_COMPILER=/usr/bin/mpicxx.openmpi > "$B.demo.cmake.log"
ninja -C "$B/demo" -j "$JOBS" demos > "$B.demo.build.log"
ls -la "$B/test/unittests" "$B"/demo/*/demo_* 2>/dev/null
