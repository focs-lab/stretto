#!/usr/bin/env bash
# MUST 1.11.2 without containers, for a cluster whose nodes run the image's Ubuntu 24.04 natively
# (docs/cluster.md): the image's own build (experiments/protocol/must/Dockerfile and
# configure-must.sh, unchanged: clang 18, Release, TypeART, ThreadSanitizer support, Fortran, the
# prebuilt layouts) against the system's Open MPI 4.1.6 and experiments/cluster/mpich.sh's MPICH
# 4.2.0, one install per library under PREFIX/<mpi>, where experiments/cluster/job.py points
# run.py (STRETTO_MUST_ROOT).
# The image installs MUST's build dependencies from its Ubuntu snapshot. Here the system's serve,
# at the same versions (clang 18.1.3, LLVM 18 with its CMake files, CMake 3.28, libxml2 2.9.14),
# and a check names any that is missing. Headers the system lacks are unpacked without root from
# the image's snapshot, at the image's versions and checked against their SHA256, into PREFIX/dev
# (as mpich.sh unpacks MPICH): elfutils' (libdw-dev, libelf-dev, with the runtime packages their
# development links point to). MUST's stack traces read the call sites' files and lines through
# libdw, and run.py judges a report by them (must_site), so a build without libdw would judge
# otherwise. ThreadSanitizer's runtime (libclang-rt-18-dev) is needed only to compile a program
# for MUST's ThreadSanitizer mode, which the applications' cells do not use; the check reports it.
#   PREFIX        where MUST goes (default $HOME/opt/must-1.11.2): PREFIX/openmpi, PREFIX/mpich
#   MPICH_PREFIX  mpich.sh's PREFIX (default $HOME/opt/mpich-4.2.0-ubuntu)
#   MPIS          the libraries (default "openmpi mpich")
#   MUST_TARBALL  the release (default third_party/must/MUST-v1.11.2.tar.gz; downloaded when
#                 missing, its sha256 checked either way)
#   JOBS          make jobs (default 8)
#   WORK          the build directory (default PREFIX/build; removed after a build that installed)
# usage: experiments/cluster/must.sh        (inside a job: job.sh's buildtools step; not on a login node)
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"
PREFIX="${PREFIX:-$HOME/opt/must-1.11.2}"
MPICH_PREFIX="${MPICH_PREFIX:-$HOME/opt/mpich-4.2.0-ubuntu}"
TARBALL="${MUST_TARBALL:-$R/third_party/must/MUST-v1.11.2.tar.gz}"
SHA=934d41dcf379df65c68853646344736a85d58ecc93e8fc4fe9c4077b2eca9ccb    # as experiments/protocol/must/build.sh
JOBS="${JOBS:-8}"
WORK="${WORK:-$PREFIX/build}"
SNAPSHOT="$(sed -n 's/^ARG SNAPSHOT=//p' "$R/experiments/container/Dockerfile")"
BASE="https://snapshot.ubuntu.com/ubuntu/$SNAPSHOT/pool"
# the image's elfutils (dpkg -l in stretto-must-u:24.04), path under BASE and SHA256 from the
# snapshot's index; the runtime packages hold the libraries libdw.so and libelf.so link to
ELFUTILS="main/e/elfutils/libdw-dev_0.190-1.1ubuntu0.1_amd64.deb 048a3e8444958a013545b7364c5bb339e665fccfd2f504bf5ea62bcaabf575d8
main/e/elfutils/libelf-dev_0.190-1.1ubuntu0.1_amd64.deb 81affb95c29f7323f2ae24386aaa1f61d311578e3e27c5f78ef7b7d55cd3cf49
main/e/elfutils/libdw1t64_0.190-1.1ubuntu0.1_amd64.deb edaa9ce4221d95f4bd72a9805100902e313092a2f31a7a51e7186be97734714d
main/e/elfutils/libelf1t64_0.190-1.1ubuntu0.1_amd64.deb b4aee123a37472d213647594b4f7d4a0d13615b0ca2a6fd33926b768d6b232c2"

bin_of() { if [ "$1" = mpich ]; then echo "$MPICH_PREFIX/bin"; else echo /usr/bin; fi; }
mpiexec_of() { if [ "$1" = mpich ]; then echo "$MPICH_PREFIX/bin/mpiexec.hydra"; else echo /usr/bin/mpiexec.openmpi; fi; }

# 1. what the build needs from the system: refuse with the list of what is missing
missing=()
for x in clang-18 clang++-18 gfortran cmake make curl dpkg-deb sha256sum tar; do
    command -v "$x" > /dev/null || missing+=("the command $x")
done
for f in /usr/lib/llvm-18/lib/cmake/llvm/LLVMConfig.cmake /usr/lib/llvm-18/lib/cmake/clang/ClangConfig.cmake \
         /usr/include/libxml2/libxml/parser.h; do
    [ -f "$f" ] || missing+=("$f")
done
for m in ${MPIS:-openmpi mpich}; do
    for w in "mpicc.$m" "mpicxx.$m" "mpif90.$m"; do [ -x "$(bin_of "$m")/$w" ] || missing+=("$(bin_of "$m")/$w"); done
    [ -x "$(mpiexec_of "$m")" ] || missing+=("$(mpiexec_of "$m")")
done
if [ ${#missing[@]} -gt 0 ]; then
    printf 'must.sh: missing on %s: %s\n' "$(hostname -s)" "${missing[*]}" >&2
    echo "must.sh: (MPICH: experiments/cluster/mpich.sh first; the rest are the image's packages, docs/cluster.md)" >&2
    exit 1
fi
echo "must.sh: $(clang-18 --version | head -1), $(cmake --version | head -1), on $(hostname -s)"
rt="$(clang-18 -print-resource-dir)/lib/linux/libclang_rt.tsan-x86_64.a"
[ -f "$rt" ] || echo "must.sh: no $rt: MUST's ThreadSanitizer mode cannot compile programs (the applications' cells do not use it)"

# 2. elfutils' headers, from the image's snapshot where the system has none
extra=()
if [ ! -f /usr/include/elfutils/libdw.h ] || [ ! -e /usr/lib/x86_64-linux-gnu/libdw.so ]; then
    dev="$PREFIX/dev"
    rm -rf "$dev"; mkdir -p "$dev/debs"
    while read -r path sum; do
        f="$dev/debs/$(basename "$path")"
        curl -sfSL --max-time 300 -o "$f" "$BASE/$path"
        echo "$sum  $f" | sha256sum -c --quiet
        dpkg-deb -x "$f" "$dev"
    done <<< "$ELFUTILS"
    [ -f "$dev/usr/include/elfutils/libdw.h" ] && [ -e "$dev/usr/lib/x86_64-linux-gnu/libdw.so" ]
    # CMake's find_path and find_library look under the prefix first; the built libraries need
    # libdw.so.1 and libelf.so.1, which the system has at runtime
    extra+=("-DCMAKE_PREFIX_PATH=$dev/usr" "-DCMAKE_LIBRARY_ARCHITECTURE=x86_64-linux-gnu")
    echo "must.sh: elfutils 0.190 headers from the image's snapshot in $dev"
fi

# 3. the release, then one build and install per library
if [ ! -f "$TARBALL" ]; then
    mkdir -p "$(dirname "$TARBALL")"
    curl -fsSL -o "$TARBALL" https://hpc.rwth-aachen.de/must/files/MUST-v1.11.2.tar.gz
fi
echo "$SHA  $TARBALL" | sha256sum -c -
rm -rf "$WORK"; mkdir -p "$WORK"
tar xfz "$TARBALL" -C "$WORK"
for m in ${MPIS:-openmpi mpich}; do
    rm -rf "${PREFIX:?}/$m"
    MUST_SRC="$WORK/MUST-v1.11.2" MUST_BUILD="$WORK/build-$m" MUST_PREFIX="$PREFIX/$m" MPI_BIN="$(bin_of "$m")" \
        MPIEXEC="$(mpiexec_of "$m")" CMAKE_EXTRA="${extra[*]:-}" \
        bash "$R/experiments/protocol/must/configure-must.sh" "$m" "$JOBS"
    # the build's libdw, as the image's: a stack-trace backend without it would judge sites otherwise
    grep -q '^LIBDW_LIBRARY:FILEPATH=.*libdw' "$WORK/build-$m/CMakeCache.txt" \
        || { echo "must.sh: the $m build found no libdw" >&2; exit 1; }
done
rm -rf "$WORK"
for m in ${MPIS:-openmpi mpich}; do ls -l "$PREFIX/$m/bin/mustrun"; done
