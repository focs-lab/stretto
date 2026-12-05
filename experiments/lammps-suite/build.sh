#!/usr/bin/env bash
# Build LAMMPS (develop) with the packages that need no external library and that the shipped
# examples use (PACKAGES below), MPI only (no OpenMP), KISS FFT, gcc 13 and Open MPI 4.1.6, and
# the tracer and replay library. Run inside a container of the image built from
# experiments/container/Dockerfile.scan, the work directory mounted at /h (source /h/src/lammps, the
# repository at /h/repo, the build tree /h/build/lammps-<variant>):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/lammps-suite/build.sh
# JOBS (default 16) bounds the parallel jobs. VARIANT (default plain) names the tree; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to a copy of the source.
set -euo pipefail
JOBS=${JOBS:-16} VARIANT=${VARIANT:-plain}
PACKAGES="ASPHERE BODY BPM BROWNIAN CLASS2 COLLOID CORESHELL DIPOLE DPD-BASIC DRUDE EXTRA-COMPUTE
  EXTRA-FIX EXTRA-MOLECULE EXTRA-PAIR FEP GRANULAR KSPACE MANYBODY MC MEAM MISC MOLECULE OPT PERI
  QEQ REAXFF REPLICA RIGID SHOCK SPIN SRD TALLY ML-SNAP"
R=/h/repo
git -C /h/src/lammps log -1 --format='LAMMPS %H %cd'
make -s -C $R/tracer MPI=openmpi > /dev/null
make -s -C $R/replay MPI=openmpi > /dev/null
src=/h/src/lammps
if [ "$VARIANT" != plain ]; then
  src=/h/build/lammps-src-$VARIANT; rm -rf "$src"; mkdir -p "$src"
  cp -r /h/src/lammps/cmake /h/src/lammps/src /h/src/lammps/lib /h/src/lammps/potentials "$src"/
  patch -s -d "$src" -p1 < "${PATCH:?PATCH names the patch of the variant}"
fi
B=/h/build/lammps-$VARIANT
rm -rf "$B"
pk=(); for p in $PACKAGES; do pk+=(-DPKG_$p=ON); done
cmake -S "$src/cmake" -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DCMAKE_CXX_FLAGS_RELWITHDEBINFO="-O2 -g1" -DCMAKE_C_FLAGS_RELWITHDEBINFO="-O2 -g1" \
  -DCMAKE_C_COMPILER=/usr/bin/gcc -DCMAKE_CXX_COMPILER=/usr/bin/g++ \
  -DMPI_C_COMPILER=/usr/bin/mpicc.openmpi -DMPI_CXX_COMPILER=/usr/bin/mpicxx.openmpi \
  -DBUILD_MPI=ON -DBUILD_OMP=OFF -DFFT=KISS "${pk[@]}" > "$B.cmake.log"
ninja -C "$B" -j "$JOBS" > "$B.build.log"
"$B/lmp" -h | sed -n '/Installed packages/,/^$/p' | tail -n +2 | head -20
