#!/usr/bin/env bash
# Build Realm (the runtime layer of Legion, its realm/ directory, as a project of its own) with
# its MPI network (REALM_ENABLE_MPI) and its tests (REALM_BUILD_TESTS: the integration tests
# ctest runs, on 2 ranks when MPI is on), compiled by clang 18 with ThreadSanitizer's
# instrumentation of atomics only and linked against Stretto's stub (docs/threads.md section 17:
# Realm's threads synchronise through atomics), Open MPI 4.1.6; and the tracer and replay
# library. Run inside a container of the atomics image (experiments/atomics/Dockerfile: clang 18,
# CMake), the work directory mounted at /h (source /h/src/legion, the repository at /h/repo,
# build trees /h/build/realm-<variant>):
#   docker run --rm --name lgn-build --cpuset-cpus 0-7,40-47 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/lgn-work:/h -w /h atm-clang:24.04 \
#     /h/repo/experiments/realm/build.sh
# JOBS (default 8) bounds the parallel jobs. VARIANT (default plain) names the tree; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to a copy of the source (paths
# relative to Legion's root). TSAN=0 builds with gcc instead.
set -euo pipefail
JOBS=${JOBS:-8} VARIANT=${VARIANT:-plain} TSAN=${TSAN:-1} m=openmpi
R=/h/repo
git -C /h/src/legion log -1 --format='Legion %H %cd'
src=/h/src/legion
if [ "$VARIANT" != plain ]; then
  src=/h/build/legion-src-$VARIANT; rm -rf "$src"; cp -r /h/src/legion "$src"; rm -rf "$src/.git"
  patch -s -d "$src" -p1 < "${PATCH:?PATCH names the patch of the variant}"
fi
make -s -C $R/tracer MPI=$m > /dev/null
make -s -C $R/replay MPI=$m > /dev/null
cc=/usr/bin/gcc cxx=/usr/bin/g++ flags="-O2 -g1" ldflags=
if [ "$TSAN" = 1 ]; then
  cc=/usr/bin/clang-18 cxx=/usr/bin/clang++-18
  flags="-O2 -g1 -fsanitize=thread -fno-sanitize-link-runtime -mllvm -tsan-instrument-memory-accesses=0
    -mllvm -tsan-instrument-func-entry-exit=0 -mllvm -tsan-instrument-memintrinsics=0
    -Wno-unused-command-line-argument"
  ldflags="-Wl,--no-as-needed -L$R/tracer/bin -lstretto-tsan -Wl,-rpath,$R/tracer/bin"
fi
flags=$(echo $flags)
B=/h/build/realm-$VARIANT
rm -rf "$B"
export OMPI_CC=$cc OMPI_CXX=$cxx
# a shared library and line tables only (-g1); the integration tests and examples, not the unit
# tests (googletest, fetched at configure time)
cmake -S "$src/realm" -B "$B" -DCMAKE_BUILD_TYPE=RelWithDebInfo -DBUILD_SHARED_LIBS=ON \
  -DCMAKE_C_COMPILER=$cc -DCMAKE_CXX_COMPILER=$cxx \
  -DCMAKE_C_FLAGS_RELWITHDEBINFO="$flags" -DCMAKE_CXX_FLAGS_RELWITHDEBINFO="$flags" \
  -DCMAKE_EXE_LINKER_FLAGS="$ldflags" -DCMAKE_SHARED_LINKER_FLAGS="$ldflags" \
  -DMPI_C_COMPILER=/usr/bin/mpicc.$m -DMPI_CXX_COMPILER=/usr/bin/mpicxx.$m \
  -DMPIEXEC_EXECUTABLE=/usr/bin/mpirun.openmpi -DREALM_ENABLE_MPI=ON -DREALM_BUILD_TESTS=ON \
  -DREALM_BUILD_EXAMPLES=ON -DREALM_BUILD_BENCHMARKS=OFF -DREALM_BUILD_TUTORIALS=OFF \
  -DREALM_ENABLE_CUDA=OFF -DREALM_ENABLE_HIP=OFF -DREALM_ENABLE_UCX=OFF -DREALM_ENABLE_GASNETEX=OFF \
  -DREALM_ENABLE_HDF5=OFF -DREALM_ENABLE_PAPI=OFF > "$B.cmake.log" 2>&1
(cd "$B" && ctest -N) > "$B.tests.txt"
# the integration tests' programs (each test is named after its program), not the unit tests'
targets=$(sed -n 's/^ *Test *#[0-9]*: //p' "$B.tests.txt" | grep -v -x -e realm_unit_tests -e realm_c_unit_tests -e BestAffinityTest)
make -C "$B" -j "$JOBS" -k realm $targets > "$B.build.log" 2>&1 || true
tail -n 1 "$B.tests.txt"; echo "$targets" | wc -w
