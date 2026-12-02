#!/usr/bin/env bash
# Build KaHIP (master) with ParHIP and its MPI programs (parhip, dspac, toolbox, graph2binary,
# kaffpaE, distributed_edge_partitioning), without -march=native, gcc 13 and Open MPI 4.1.6, and
# the tracer and replay library. Run inside a container of the image built from
# experiments/container/Dockerfile.scan, the work directory mounted at /h (source /h/src/KaHIP, the
# repository at /h/repo, the build tree /h/build/kahip-<variant>):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/parhip/build.sh
# JOBS (default 16) bounds the parallel jobs. VARIANT (default plain) names the tree; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to a copy of the source.
set -euo pipefail
JOBS=${JOBS:-16} VARIANT=${VARIANT:-plain}
R=/h/repo
git -C /h/src/KaHIP log -1 --format='KaHIP %H %cd'
make -s -C $R/tracer MPI=openmpi > /dev/null
make -s -C $R/replay MPI=openmpi > /dev/null
src=/h/src/KaHIP
if [ "$VARIANT" != plain ]; then
  src=/h/build/kahip-src-$VARIANT; rm -rf "$src"; cp -r /h/src/KaHIP "$src"; rm -rf "$src/.git"
  patch -s -d "$src" -p1 < "${PATCH:?PATCH names the patch of the variant}"
fi
B=/h/build/kahip-$VARIANT
rm -rf "$B"
cmake -S "$src" -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DCMAKE_C_FLAGS_RELWITHDEBINFO="-O2 -g1" -DCMAKE_CXX_FLAGS_RELWITHDEBINFO="-O2 -g1" \
  -DCMAKE_C_COMPILER=/usr/bin/gcc -DCMAKE_CXX_COMPILER=/usr/bin/g++ \
  -DMPI_C_COMPILER=/usr/bin/mpicc.openmpi -DMPI_CXX_COMPILER=/usr/bin/mpicxx.openmpi \
  -DMPIEXEC_EXECUTABLE=/usr/bin/mpirun.openmpi -DNONATIVEOPTIMIZATIONS=ON > "$B.cmake.log"
ninja -C "$B" -j "$JOBS" > "$B.build.log"
ls "$B"/parallel/parallel_src/ "$B" | grep -E '^(parhip|dspac|toolbox|graph2binary|kaffpaE|distributed_edge_partitioning)$'
