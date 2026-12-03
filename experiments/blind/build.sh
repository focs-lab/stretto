#!/usr/bin/env bash
# Build the drivers of the blind-user experiment (README.md beside this file) from the campaign's
# source archives and trees (third_party/apps, the subject builds of experiments/protocol), each
# into third_party/blind/<name>, a fresh copy: the campaign's own trees stay untouched. Run inside
# stretto-exp:24.04 from the repository root, e.g. on a-p13:
#   docker run --rm --log-driver none --hostname a-p13 --cpuset-cpus 0-7,40-47 --memory 24g \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -e MACHINE=a-p13 -v $PWD:/w -w /w stretto-exp:24.04 \
#     experiments/blind/build.sh [hypre3 hypre npbmg superlu tools]
# JOBS (16) bounds the parallel jobs of each build.
#   hypre3   HYPRE 3.2.0 (the campaign's tarball), Open MPI, -O2 -g, no Fortran: the library, the
#            regression drivers of src/test and the example ex5
#   hypre    HYPRE 2.10.1, MPICH, the campaign's flags (experiments/hypre/run.sh): the same
#   npbmg    NPB 2.4.1 MG, MPICH, the campaign's make.def (experiments/npbmg/run.sh), classes
#            S W A B C at 2, 4 and 8 processes
#   superlu  SuperLU_DIST 9f7c819, Open MPI, the campaign's CMake options (experiments/superlu3d)
#            but every precision and the tests: EXAMPLE and TEST drivers, CTest registrations
#   tools    the tracer and the replay library for both MPI libraries
#   qe       third_party/blind/qe-pseudo: links to QE's pseudo/ and the campaign's Ni file
#   cabana   Cabana fbbcc37f with all its MPI unit tests (the campaign's options)
set -euo pipefail
JOBS=${JOBS:-16}
R=$(pwd)
A=$R/third_party/apps
B=$R/third_party/blind
mkdir -p "$B"
steps=${*:-tools hypre3 hypre npbmg superlu qe}

tools() {
  make -s -C "$R/tracer" > /dev/null && MPI=mpich make -s -C "$R/tracer" > /dev/null
  make -s -C "$R/replay" MPI=openmpi > /dev/null && make -s -C "$R/replay" MPI=mpich > /dev/null
  ls "$R"/tracer/bin/*/libstretto-trace.so "$R"/replay/bin/*/libstretto-pin.so
}

hypre3() {
  local d=$B/hypre-3.2.0
  rm -rf "$d"; tar -C "$B" -xzf "$A/hypre3/hypre-3.2.0.tar.gz"
  cd "$d/src"
  ./configure CC=/usr/bin/mpicc.openmpi CXX=/usr/bin/mpicxx.openmpi --disable-fortran \
    CFLAGS="-O2 -g" CXXFLAGS="-O2 -g" > "$d.configure.log" 2>&1
  make -j "$JOBS" > "$d.build.log" 2>&1
  make -C test -j "$JOBS" ij ij_assembly struct struct_migrate structmat sstruct sstructmat ams_driver \
    >> "$d.build.log" 2>&1
  make -C examples ex5 >> "$d.build.log" 2>&1
  ls -l test/ij test/struct test/sstruct test/ams_driver examples/ex5 | awk '{print $5, $9}'
  cd "$R"
}

hypre() {
  local d=$B/hypre-2.10.1
  rm -rf "$d"; tar -C "$B" -xzf "$A/hypre/hypre-2.10.1.tar.gz"
  cd "$d"
  ./configure CC=mpicc.mpich CXX=mpicxx.mpich F77=mpif77.mpich CFLAGS="-O2 -fcommon -g" \
    CXXFLAGS="-O2 -g" --without-fei --with-MPI > "$d.configure.log" 2>&1
  make -j "$JOBS" > "$d.build.log" 2>&1
  make -C test ij struct sstruct ams_driver >> "$d.build.log" 2>&1 || true
  make -C examples ex5 CC=mpicc.mpich >> "$d.build.log" 2>&1 || true
  ls -l test/ij test/struct test/sstruct test/ams_driver examples/ex5 2>&1 | awk '{print $5, $9}'
  cd "$R"
}

npbmg() {
  local d=$B/NPB2.4.1
  rm -rf "$d"; mkdir -p "$d"; tar -C "$d" -xzf "$A/npb-mg/NPB2.4.1.tar.gz" --strip-components=1
  local src=$d/NPB2.4-MPI
  [ -d "$src" ] || src=$(dirname "$(find "$d" -name setparams.c | head -1)")/..
  cat > "$src/config/make.def" <<DEF
MPIF77 = /usr/bin/mpifort.mpich
FLINK = \$(MPIF77)
FMPI_LIB =
FMPI_INC =
FFLAGS = -O2 -fallow-argument-mismatch -std=legacy
FLINKFLAGS = -O2
MPICC = /usr/bin/mpicc.mpich
CLINK = \$(MPICC)
CMPI_LIB =
CMPI_INC =
CFLAGS = -O2
CLINKFLAGS = -O2
UCC = cc
BINDIR = ../bin
RAND = randi8
WTIME = wtime.c
DEF
  for c in S W A B C; do for np in 2 4 8; do
    (cd "$src" && make MG NPROCS=$np CLASS=$c > "$d.build-$c-$np.log" 2>&1) || echo "MG $c $np failed"
  done; done
  ls "$src/bin"
}

superlu() {
  local s=$B/superlu_dist-9f7c819 b=$B/superlu-build-openmpi
  rm -rf "$s" "$b"; cp -r "$A/superlu3d/superlu_dist-9f7c8196d8f692cbfc59d81b61a74ceb4b37789b" "$s"
  local cmake=$A/superlu3d/cmake-3.28.3-linux-x86_64/bin/cmake
  "$cmake" -S "$s" -B "$b" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER=/usr/bin/mpicc.openmpi -DCMAKE_CXX_COMPILER=/usr/bin/mpicxx.openmpi \
    -DMPI_C_COMPILER=/usr/bin/mpicc.openmpi -DMPI_CXX_COMPILER=/usr/bin/mpicxx.openmpi \
    -DMPIEXEC_EXECUTABLE=/usr/bin/mpirun.openmpi \
    -DCMAKE_C_FLAGS="-O2 -g" -DTPL_ENABLE_PARMETISLIB=OFF -DTPL_ENABLE_INTERNAL_BLASLIB=ON \
    -DTPL_ENABLE_LAPACKLIB=OFF -Denable_single=ON -Denable_complex16=ON -Denable_double=ON \
    -DXSDK_ENABLE_Fortran=OFF -Denable_python=OFF -Denable_tests=ON -Denable_examples=ON > "$b.cmake.log" 2>&1
  make -C "$b" -j "$JOBS" > "$b.build.log" 2>&1
  (cd "$b" && "$(dirname "$cmake")/ctest" -N) > "$b.tests.txt"
  tail -n 1 "$b.tests.txt"
}

qe() {   # the pseudopotentials the QE runs find: QE's own pseudo/ and the campaign's Ni file
  local d=$B/qe-pseudo q=$A/qeelph/q-e-615e40cfa30dc8ac1e95161b32d29f326c71ae65
  rm -rf "$d"; mkdir -p "$d"
  for f in "$q"/pseudo/*; do ln -s "$f" "$d/"; done
  ln -sf "$A/qeelph/Ni.pbe-nd-rrkjus.UPF" "$d/"
  ls "$d" | wc -l
}

cabana() {   # Cabana fbbcc37f (the campaign's version with the bug) with every MPI unit test: the
  # campaign's CMake options (experiments/cabana/run.sh), all test targets instead of one
  local s=$A/cabana/Cabana-fbbcc37f4f8d2326541eeb87f3c1879148552183 b=$B/cabana-build-fbbcc37f
  local cmake=$A/cabana/cmake-3.28.3-linux-x86_64/bin/cmake
  rm -rf "$b"
  CC=/usr/bin/gcc CXX=/usr/bin/g++ "$cmake" -S "$s" -B "$b" -DCMAKE_BUILD_TYPE=Release \
    -DCabana_ENABLE_TESTING=ON -DCabana_REQUIRE_MPI=ON -DCabana_ENABLE_EXAMPLES=OFF -DCabana_ENABLE_PERFORMANCE_TESTING=OFF \
    -DMPI_C_COMPILER=/usr/bin/mpicc.openmpi -DMPI_CXX_COMPILER=/usr/bin/mpicxx.openmpi \
    -DCMAKE_PREFIX_PATH="$A/cabana/kokkos;$A/cabana/gtest" > "$b.cmake.log" 2>&1
  "$cmake" --build "$b" -j "$JOBS" > "$b.build.log" 2>&1
  (cd "$b" && "$(dirname "$cmake")/ctest" --show-only=json-v1) > "$b.tests.json"
  grep -c '"name"' "$b.tests.json"
}

for s in $steps; do echo "== $s"; "$s"; done
