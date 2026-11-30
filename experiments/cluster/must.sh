#!/usr/bin/env bash
# MUST 1.11.2 without containers, for a cluster whose nodes run the image's Ubuntu 24.04 natively
# (docs/cluster.md): the image's own build (experiments/protocol/must/Dockerfile and
# configure-must.sh, unchanged: clang 18, Release, TypeART, ThreadSanitizer support, Fortran, the
# prebuilt layouts) against the system's Open MPI 4.1.6 and experiments/cluster/mpich.sh's MPICH
# 4.2.0, one install per library under PREFIX/<mpi>, where experiments/cluster/job.py points
# run.py (STRETTO_MUST_ROOT).
# The image installs MUST's build dependencies from its Ubuntu snapshot. Here the system's serve,
# at the same versions (clang 18.1.3, LLVM 18 with its CMake files, CMake 3.28, libxml2 2.9.14),
# and a check names any that is missing. Development files the system lacks are unpacked without
# root from the image's snapshot, at the image's versions and checked against their SHA256, into
# PREFIX/dev (as mpich.sh unpacks MPICH), with the runtime packages their links point to:
# elfutils' (libdw-dev, libelf-dev), which MUST's stack traces read the call sites' files and
# lines through (run.py judges a report by them, must_site, so a build without libdw would judge
# otherwise), and those LLVM's CMake files ask for (zstd, libffi, ncurses, zlib), which a node
# with llvm-18-dev may lack. ThreadSanitizer's runtime (libclang-rt-18-dev) is needed only to
# compile a program for MUST's ThreadSanitizer mode, which the applications' cells do not use; the
# check reports it.
#   PREFIX        where MUST goes (default $HOME/opt/must-1.11.2): PREFIX/openmpi, PREFIX/mpich
#   MPICH_PREFIX  mpich.sh's PREFIX (default $HOME/opt/mpich-4.2.0-ubuntu)
#   MPIS          the libraries (default "openmpi mpich")
#   MUST_TARBALL  the release (default $HOME/opt/src/MUST-v1.11.2.tar.gz, outside the pinned
#                 worktrees so that every commit's job finds it; downloaded when missing, its
#                 sha256 checked either way). Since 1 Dec 2026 the release's URL answers with the
#                 RWTH site's landing page, so the download fails its check: copy a verified
#                 archive there from a login node (scp; the sha256 below is the image's)
#   JOBS          make jobs (default 8, as the image's build: its prebuilt layouts compile large
#                 generated sources, and 16 at once outgrew 40 GB)
#   WORK          the build directory (default PREFIX/build; removed after a build that installed)
# usage: experiments/cluster/must.sh        (inside a job: job.sh's buildtools step; not on a login node)
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"
PREFIX="${PREFIX:-$HOME/opt/must-1.11.2}"
MPICH_PREFIX="${MPICH_PREFIX:-$HOME/opt/mpich-4.2.0-ubuntu}"
TARBALL="${MUST_TARBALL:-$HOME/opt/src/MUST-v1.11.2.tar.gz}"
SHA=934d41dcf379df65c68853646344736a85d58ecc93e8fc4fe9c4077b2eca9ccb    # as experiments/protocol/must/build.sh
JOBS="${JOBS:-8}"
WORK="${WORK:-$PREFIX/build}"
SNAPSHOT="$(sed -n 's/^ARG SNAPSHOT=//p' "$R/experiments/container/Dockerfile")"
BASE="https://snapshot.ubuntu.com/ubuntu/$SNAPSHOT/pool"
# the image's development packages (dpkg -l in stretto-must-u:24.04) by the files that show them:
# "probe files; path under BASE and SHA256 (the snapshot's index), ..." per line; the runtime
# packages hold the libraries the development links point to
L=/usr/lib/x86_64-linux-gnu
DEVS="/usr/include/elfutils/libdw.h $L/libdw.so; main/e/elfutils/libdw-dev_0.190-1.1ubuntu0.1_amd64.deb 048a3e8444958a013545b7364c5bb339e665fccfd2f504bf5ea62bcaabf575d8 main/e/elfutils/libelf-dev_0.190-1.1ubuntu0.1_amd64.deb 81affb95c29f7323f2ae24386aaa1f61d311578e3e27c5f78ef7b7d55cd3cf49 main/e/elfutils/libdw1t64_0.190-1.1ubuntu0.1_amd64.deb edaa9ce4221d95f4bd72a9805100902e313092a2f31a7a51e7186be97734714d main/e/elfutils/libelf1t64_0.190-1.1ubuntu0.1_amd64.deb b4aee123a37472d213647594b4f7d4a0d13615b0ca2a6fd33926b768d6b232c2
/usr/include/zstd.h $L/libzstd.so; main/libz/libzstd/libzstd-dev_1.5.5+dfsg2-2build1.1_amd64.deb 6c9d2b5677a4677e9ead62f74723bb919113621a8028ed543a4d78952d54d165 main/libz/libzstd/libzstd1_1.5.5+dfsg2-2build1.1_amd64.deb dfcf25061e07aad7efd3f4f880ba5ad4d4d09ebe7fc8cc77ab6b8a161d6d4727
/usr/include/x86_64-linux-gnu/ffi.h $L/libffi.so; main/libf/libffi/libffi-dev_3.4.6-1build1_amd64.deb 7009959b8a3b77206325026917fb45150ac81bf6139468abc0841d5a29c8619d main/libf/libffi/libffi8_3.4.6-1build1_amd64.deb 637e6a7744de08cd331a41f4efd0d24e6ea9064843dea9d1c6ca87bdb5f038a2
/usr/include/ncurses.h $L/libtinfo.so; main/n/ncurses/libncurses-dev_6.4+20240113-1ubuntu2.2_amd64.deb 2c32ce182e90e6636ddb037ba2810cace9e1f076b13fac89034277d8ba943c38 main/n/ncurses/libncurses6_6.4+20240113-1ubuntu2.2_amd64.deb 59e8527dfd14473393960bfb7c69566f1ad9d576423421dcb8b8dcdbb3e7fca1 main/n/ncurses/libncursesw6_6.4+20240113-1ubuntu2.2_amd64.deb 579c9488755d1ddd70f66480cafd2f68776f68314d15d9cf4b5449d0de0fc968 main/n/ncurses/libtinfo6_6.4+20240113-1ubuntu2.2_amd64.deb b67a6df2bdab61d273eabebd208bb6a3fb12618a390a067e1ee305a409ff03d9
/usr/include/zlib.h $L/libz.so; main/z/zlib/zlib1g-dev_1.3.dfsg-3.1ubuntu2.2_amd64.deb e9152a08af21ab22bc99e8bfa98f1eb83955b2cc3653bcefecab394ecf9d1b63 main/z/zlib/zlib1g_1.3.dfsg-3.1ubuntu2.2_amd64.deb 84b9cf5752b29c9f92c27cd4c4ba9bbcc70b5ccf9b1b515421a28ae23212e273"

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

# 2. the development files the system lacks, from the image's snapshot
extra=() dev="$PREFIX/dev"
rm -rf "$dev"
while IFS=';' read -r probes debs; do
    have=1
    for f in $probes; do [ -e "$f" ] || have=0; done
    [ "$have" = 1 ] && continue
    mkdir -p "$dev/debs"
    set -- $debs
    while [ $# -gt 1 ]; do
        f="$dev/debs/$(basename "$1")"
        curl -sfSL --retry 3 --max-time 300 -o "$f" "$BASE/$1"
        echo "$2  $f" | sha256sum -c --quiet
        dpkg-deb -x "$f" "$dev"
        shift 2
    done
    for f in $probes; do
        [ -e "$dev$f" ] || { echo "must.sh: the unpacked packages lack $f" >&2; exit 1; }
    done
    debs="${debs# }"; echo "must.sh: $probes from the image's snapshot (${debs%% *} ...)"
done <<< "$DEVS"
if [ -d "$dev/usr" ]; then
    # CMake's find_path and find_library look under the prefix first; the built libraries need the
    # runtime libraries by their sonames, which the system has
    extra+=("-DCMAKE_PREFIX_PATH=$dev/usr" "-DCMAKE_LIBRARY_ARCHITECTURE=x86_64-linux-gnu")
fi

# 3. the release, then one build and install per library (MUST's prebuilt layouts, built in
# parallel, failed while HOME did not exist yet)
mkdir -p "$HOME"
if [ ! -f "$TARBALL" ]; then
    mkdir -p "$(dirname "$TARBALL")"
    curl -fsSL -o "$TARBALL" https://hpc.rwth-aachen.de/must/files/MUST-v1.11.2.tar.gz
fi
if ! echo "$SHA  $TARBALL" | sha256sum -c -; then
    # not the release (the URL's landing page, 1 Dec 2026): removed, so that a retry downloads again
    rm -f "$TARBALL"
    echo "must.sh: $TARBALL is not MUST 1.11.2's release; copy a verified archive there (sha256 $SHA)" >&2
    exit 1
fi
rm -rf "$WORK"; mkdir -p "$WORK"
tar xfz "$TARBALL" -C "$WORK"
for m in ${MPIS:-openmpi mpich}; do
    rm -rf "${PREFIX:?}/$m"
    if ! MUST_SRC="$WORK/MUST-v1.11.2" MUST_BUILD="$WORK/build-$m" MUST_PREFIX="$PREFIX/$m" MPI_BIN="$(bin_of "$m")" \
            MPIEXEC="$(mpiexec_of "$m")" CMAKE_EXTRA="${extra[*]:-}" \
            bash "$R/experiments/protocol/must/configure-must.sh" "$m" "$JOBS"; then
        # MUST installed but its prebuilt layouts failed: in a fresh build tree the parallel
        # install-prebuilds failed for every layout in tests, twice, and passed when run again from
        # a clean prebuild directory. Once more, one at a time, from a clean one; then every layout
        # must be installed
        [ -x "$PREFIX/$m/bin/mustrun" ] || exit 1
        echo "must.sh: the $m layouts failed; building them again one at a time"
        (cd "$WORK/build-$m" && rm -rf prebuild/prebuilds prebuild/temp_* \
            && MPICH_CC=clang-18 MPICH_CXX=clang++-18 OMPI_CC=clang-18 OMPI_CXX=clang++-18 make -j1 install-prebuilds)
    fi
    want=$(ls -d "$WORK/build-$m"/prebuild/CMakeFiles/mode*.dir | wc -l)
    got=$(ls -d "$PREFIX/$m"/modules/prebuilds/*/modules 2> /dev/null | wc -l)
    [ "$got" = "$want" ] || { echo "must.sh: $got of the $want prebuilt layouts installed for $m" >&2; exit 1; }
    # the build's libdw, as the image's: a stack-trace backend without it would judge sites otherwise
    grep -q '^LIBDW_LIBRARY:FILEPATH=.*libdw' "$WORK/build-$m/CMakeCache.txt" \
        || { echo "must.sh: the $m build found no libdw" >&2; exit 1; }
done
rm -rf "$WORK"
for m in ${MPIS:-openmpi mpich}; do ls -go "$PREFIX/$m/bin/mustrun"; done
