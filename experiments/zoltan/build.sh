#!/usr/bin/env bash
# Build Zoltan (Trilinos's packages/zoltan, with its own autotools build) and its test driver
# zdrive, with ParMETIS (Ubuntu's, built for Open MPI), gcc 13 and Open MPI 4.1.6; and the tracer
# and replay library. Run inside a container of the DOLFINx image (experiments/dolfinx/Dockerfile:
# it has ParMETIS), the work directory mounted at /h (source /h/src/zoltan, the repository at
# /h/repo, build trees /h/build/zoltan-<variant>):
#   docker run --rm --name zol-build --cpuset-cpus 0-7,40-47 --memory 16g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/zol-work:/h -w /h dfx-exp:24.04 \
#     /h/repo/experiments/zoltan/build.sh
# JOBS (default 8) bounds the parallel jobs. VARIANT (default plain) names the tree; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to a copy of the source (paths
# relative to packages/zoltan).
set -euo pipefail
JOBS=${JOBS:-8} VARIANT=${VARIANT:-plain}
R=/h/repo
cat /h/src/COMMIT
make -s -C $R/tracer MPI=openmpi > /dev/null
make -s -C $R/replay MPI=openmpi > /dev/null
src=/h/build/zoltan-src-$VARIANT B=/h/build/zoltan-$VARIANT
rm -rf "$src" "$B"; cp -r /h/src/zoltan "$src"
if [ "$VARIANT" != plain ]; then patch -s -d "$src" -p1 < "${PATCH:?PATCH names the patch of the variant}"; fi
mkdir -p "$B"
(cd "$B" && CC=/usr/bin/mpicc.openmpi CXX=/usr/bin/mpicxx.openmpi CFLAGS="-O2 -g1" CXXFLAGS="-O2 -g1" \
   "$src/configure" --enable-mpi --with-mpi-compilers=no --with-parmetis \
   --with-parmetis-incdir=/usr/include --with-parmetis-libdir=/usr/lib/x86_64-linux-gnu \
   --with-libs="-lparmetis -lmetis" > "$B.configure.log" 2>&1)
make -C "$B" -j "$JOBS" everything > "$B.build.log" 2>&1 || true
# the autotools build leaves out Utilities/Communication/comm_default.c (zoltan_get_global_comm,
# which the driver calls; Trilinos's CMake build has it): compiled into the library here
/usr/bin/mpicc.openmpi -O2 -g1 -I"$B/src/include" -I"$src/src/include" -I"$src/src/Utilities/shared" \
  -I"$src/src/Utilities/Communication" -I"$src/src/Utilities/Memory" -c "$src/src/Utilities/Communication/comm_default.c" \
  -o "$B/src/comm_default.o"
ar rs "$B/src/libzoltan.a" "$B/src/comm_default.o"
make -C "$B" -j "$JOBS" everything >> "$B.build.log" 2>&1
ls -la "$B/src/driver/zdrive.exe" 2>/dev/null || find "$B" -name 'zdrive*' -type f
