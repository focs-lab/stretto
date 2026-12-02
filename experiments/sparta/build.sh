#!/usr/bin/env bash
# Build the codes of the LAMMPS family scanned on 4 Dec 2026, each with its own build system, gcc 13
# and Open MPI 4.1.6, -O2 -g1, and the tracer and replay library: SPARTA (master, CMake, preset
# mpi, no packages; executable spa_mpi), SPPARKS (master, make mpi without JPEG and PNG; spk_mpi)
# and LIGGGHTS-PUBLIC (master, make mpi without VTK; lmp_mpi). Run inside a container of the image
# of experiments/container/Dockerfile.scan, the work directory mounted at /h (sources /h/src/sparta,
# /h/src/spparks, /h/src/LIGGGHTS-PUBLIC, the repository at /h/repo, build trees
# /h/build/<code>-<variant>):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/sparta/build.sh sparta spparks liggghts
# JOBS (default 16) bounds the parallel jobs. VARIANT (default plain) names the trees; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to a copy of the source.
set -euo pipefail
JOBS=${JOBS:-16} VARIANT=${VARIANT:-plain}
R=/h/repo
make -s -C $R/tracer MPI=openmpi > /dev/null
make -s -C $R/replay MPI=openmpi > /dev/null
codes=("$@"); [ ${#codes[@]} = 0 ] && codes=(sparta spparks liggghts)
for c in "${codes[@]}"; do
  case $c in sparta) s=sparta;; spparks) s=spparks;; liggghts) s=LIGGGHTS-PUBLIC;; *) echo "no $c"; exit 2;; esac
  git -C /h/src/$s log -1 --format="$c %H %cd"
  B=/h/build/$c-$VARIANT
  rm -rf "$B"; mkdir -p /h/build; cp -r /h/src/$s "$B"; rm -rf "$B/.git"
  [ "$VARIANT" != plain ] && patch -s -d "$B" -p1 < "${PATCH:?PATCH names the patch of the variant}"
  case $c in
    sparta)
      cmake -C "$B/cmake/presets/mpi.cmake" -S "$B/cmake" -B "$B/build" -DCMAKE_C_COMPILER=/usr/bin/mpicc.openmpi \
        -DCMAKE_CXX_COMPILER=/usr/bin/mpicxx.openmpi -DCMAKE_CXX_FLAGS="-O2 -g1" -DCMAKE_EXE_LINKER_FLAGS="-O2 -g1" \
        > "$B.cmake.log"
      make -C "$B/build" -j "$JOBS" > "$B.build.log" 2>&1
      ln -sf "$(find "$B/build" -name spa_mpi -type f | head -1)" "$B/exe";;
    spparks)
      sed -e 's|^CC =.*|CC = /usr/bin/mpicxx.openmpi|' -e 's|^LINK =.*|LINK = /usr/bin/mpicxx.openmpi|' \
          -e 's|^CCFLAGS =.*|CCFLAGS = -O2 -g1 -std=c++17|' -e 's|^LINKFLAGS =.*|LINKFLAGS = -O2 -g1|' \
          -e 's|^SPK_INC =.*|SPK_INC = -DSPPARKS_GZIP -DSPPARKS_UNORDERED_MAP|' -e 's|^JPG_LIB =.*|JPG_LIB =|' \
          "$B/src/MAKE/Makefile.mpi" > "$B/src/MAKE/Makefile.bscan"
      make -C "$B/src" -j "$JOBS" bscan > "$B.build.log" 2>&1
      ln -sf "$B/src/spk_bscan" "$B/exe";;
    liggghts)
      sed -e 's|^CC =.*|CC = /usr/bin/mpicxx.openmpi|' -e 's|^LINK =.*|LINK = /usr/bin/mpicxx.openmpi|' \
          -e 's|^CCFLAGS =.*|CCFLAGS = -O2 -g1 -fPIC -Wno-unused-result|' -e 's|^LINKFLAGS =.*|LINKFLAGS = -O2 -g1 -fPIC|' \
          -e 's|^LMP_INC =.*|LMP_INC = -DLAMMPS_GZIP|' -e 's|^VTK_INC =.*|VTK_INC =|' -e 's|^VTK_LIB =.*|VTK_LIB =|' \
          "$B/src/MAKE/Makefile.mpi" > "$B/src/MAKE/Makefile.bscan"
      make -C "$B/src" -j "$JOBS" bscan > "$B.build.log" 2>&1
      ln -sf "$B/src/lmp_bscan" "$B/exe";;
  esac
  ls -l "$B/exe"
done
