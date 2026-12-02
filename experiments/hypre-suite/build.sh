#!/usr/bin/env bash
# Build hypre (master) with its autotools build, gcc 13 and Open MPI 4.1.6, and the drivers of
# its regression suite (src/test: ij, ij_assembly, struct, struct_migrate, structmat, sstruct,
# sstructmat, ams_driver), and the tracer and replay library. Run inside a container of the
# image built from experiments/container/Dockerfile.scan, the work directory mounted at /h (source /h/src/hypre, the
# repository at /h/repo, the build tree /h/build/hypre-<variant>, a copy of the source):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/hypre-suite/build.sh
# JOBS (default 16) bounds the parallel jobs. VARIANT (default plain) names the tree; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to the copy.
set -euo pipefail
JOBS=${JOBS:-16} VARIANT=${VARIANT:-plain}
R=/h/repo
git -C /h/src/hypre log -1 --format='hypre %H %cd'
make -s -C $R/tracer MPI=openmpi > /dev/null
make -s -C $R/replay MPI=openmpi > /dev/null
B=/h/build/hypre-$VARIANT
rm -rf "$B"; mkdir -p /h/build; cp -r /h/src/hypre "$B"; rm -rf "$B/.git"
[ "$VARIANT" != plain ] && patch -s -d "$B" -p1 < "${PATCH:?PATCH names the patch of the variant}"
cd "$B/src"
# line tables only (-g1); no Fortran interface (the suite's drivers are C). Link-time
# optimisation inlines hypre's thin MPI wrappers (utilities/mpistubs.c) into their callers, so
# that a traced call's return address lies in the caller (addr2line -i names it)
./configure CC=/usr/bin/mpicc.openmpi CXX=/usr/bin/mpicxx.openmpi --disable-fortran \
  AR="/usr/bin/gcc-ar -rcu" RANLIB=/usr/bin/gcc-ranlib \
  CFLAGS="-O2 -g1 -flto=8" CXXFLAGS="-O2 -g1 -flto=8" LDFLAGS="-O2 -g1 -flto=8" > "$B.configure.log"
make -j "$JOBS" > "$B.build.log" 2>&1
make -C test -j "$JOBS" ij ij_assembly struct struct_migrate structmat sstruct sstructmat ams_driver \
  >> "$B.build.log" 2>&1
ls -l test/ij test/struct test/sstruct test/ams_driver | awk '{print $5, $9}'
