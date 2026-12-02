#!/usr/bin/env bash
# Build PETSc (main) for its test harness: C only, no Fortran, no downloads, Ubuntu's reference
# BLAS and LAPACK, gcc 13 and Open MPI 4.1.6, -O2 -g1, and the tracer and replay library. Run
# inside a container of the image of experiments/container/Dockerfile.scan, the work directory
# mounted at /h (source /h/src/petsc, copied to /h/build/petsc-<variant>, PETSC_ARCH bscan):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/petsc-suite/build.sh
# JOBS (default 16) bounds the parallel jobs. VARIANT (default plain) names the tree; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to the copy.
set -euo pipefail
JOBS=${JOBS:-16} VARIANT=${VARIANT:-plain}
R=/h/repo
git -C /h/src/petsc log -1 --format='PETSc %H %cd'
make -s -C $R/tracer MPI=openmpi > /dev/null
make -s -C $R/replay MPI=openmpi > /dev/null
B=/h/build/petsc-$VARIANT
rm -rf "$B"; mkdir -p /h/build; cp -r /h/src/petsc "$B"; rm -rf "$B/.git"
[ "$VARIANT" != plain ] && patch -s -d "$B" -p1 < "${PATCH:?PATCH names the patch of the variant}"
cd "$B"
python3 ./configure PETSC_ARCH=bscan --with-cc=/usr/bin/mpicc.openmpi --with-cxx=0 --with-fc=0 \
  --with-mpiexec=/usr/bin/mpirun.openmpi --with-debugging=0 COPTFLAGS="-O2 -g1" --with-shared-libraries=1 \
  --with-blaslapack-lib="-llapack -lblas" --with-x=0 --with-make-np="$JOBS" > "$B.configure.log" 2>&1
make PETSC_DIR="$B" PETSC_ARCH=bscan -j "$JOBS" all > "$B.build.log" 2>&1
tail -n 2 "$B.build.log"
