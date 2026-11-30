#!/usr/bin/env bash
# Build and install MUST 1.11.2 against one MPI library of the image, inside the image build
# (experiments/protocol/must/Dockerfile), into /opt/must/<mpi>.
# Outside the image (experiments/cluster/must.sh, a cluster without containers) the same
# configuration runs with these from the environment; unset, they are the image's:
#   MUST_SRC     the unpacked release (default /tmp/build-must/MUST-v1.11.2)
#   MUST_BUILD   the build directory (default /tmp/build-must/build-<mpi>)
#   MUST_PREFIX  the install prefix (default /opt/must/<mpi>)
#   MPI_BIN      the directory of the MPI's wrappers and launcher, <wrapper>.<mpi> (default /usr/bin)
#   MPIEXEC      the MPI's launcher for MUST's own configure checks (default MPI_BIN/mpiexec.<mpi>)
#   CMAKE_EXTRA  more CMake arguments: the prefix of headers the system lacks (CMAKE_PREFIX_PATH)
# usage: configure-must.sh <mpich|openmpi> <make jobs>
set -euo pipefail
mpi=$1 jobs=$2
case "$mpi" in mpich|openmpi) ;; *) echo "MPI is mpich or openmpi" >&2; exit 2;; esac
export MPICH_CC=clang-18 MPICH_CXX=clang++-18 OMPI_CC=clang-18 OMPI_CXX=clang++-18
src="${MUST_SRC:-/tmp/build-must/MUST-v1.11.2}"
b="${MUST_BUILD:-/tmp/build-must/build-$mpi}"
prefix="${MUST_PREFIX:-/opt/must/$mpi}"
bin="${MPI_BIN:-/usr/bin}"
read -r -a extra <<< "${CMAKE_EXTRA:-}"
mkdir -p "$b" && cd "$b"
CC=clang-18 CXX=clang++-18 FC=gfortran cmake "$src" \
    -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_BUILD_TYPE=Release \
    -DENABLE_FORTRAN=ON -DENABLE_TYPEART=On \
    -DLLVM_DIR=/usr/lib/llvm-18/lib/cmake/llvm -DClang_DIR=/usr/lib/llvm-18/lib/cmake/clang \
    -DMPI_C_COMPILER="$bin/mpicc.$mpi" -DMPI_CXX_COMPILER="$bin/mpicxx.$mpi" \
    -DMPI_Fortran_COMPILER="$bin/mpif90.$mpi" -DMPIEXEC_EXECUTABLE="${MPIEXEC:-$bin/mpiexec.$mpi}" \
    ${extra[@]+"${extra[@]}"}
make -j"$jobs" install
make -j"$jobs" install-prebuilds
ls "$prefix/bin/mustrun"
