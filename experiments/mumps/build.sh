#!/usr/bin/env bash
# Build MUMPS 5.9.2 (the release of Nov 2026, sha256 652d28a9...0ff19) in its parallel version
# with MPICH 4.2.0 (or Open MPI 4.1.6, MPI=openmpi, for untraced runs), gfortran and gcc 13,
# Ubuntu's ScaLAPACK and METIS, PORD, without OpenMP, all four arithmetics, and its example
# drivers; and the tracer and replay library for that MPI. Run inside a container of the image
# built from Dockerfile here, the work directory mounted at /h (source /h/src/mumps, the
# repository at /h/repo, the build tree /h/build/mumps-<variant>, with -openmpi for Open MPI):
#   docker run --rm --name bscan-build --cpuset-cpus 4-11,36-43 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-mumps:24.04 \
#     /h/repo/experiments/mumps/build.sh
# JOBS (default 16) bounds the parallel jobs. VARIANT (default plain) names the tree; for any
# other VARIANT, PATCH names a patch applied with patch -p1 to the copy.
set -euo pipefail
JOBS=${JOBS:-16} VARIANT=${VARIANT:-plain} MPI=${MPI:-mpich}
R=/h/repo
cat /h/src/mumps/VERSION
make -s -C $R/tracer MPI=$MPI > /dev/null
make -s -C $R/replay MPI=$MPI > /dev/null
B=/h/build/mumps-$VARIANT; [ "$MPI" = openmpi ] && B=$B-openmpi
rm -rf "$B"; mkdir -p /h/build; cp -r /h/src/mumps "$B"
[ "$VARIANT" != plain ] && patch -s -d "$B" -p1 < "${PATCH:?PATCH names the patch of the variant}"
# Ubuntu's template, with the MPI's wrappers and ScaLAPACK, METIS and PORD, no OpenMP, -O2 -g1
sed -e 's/^ORDERINGSF = .*/ORDERINGSF = -Dmetis -Dpord/' -e 's/^LORDERINGS = .*/LORDERINGS = $(LMETIS) $(LPORD)/' \
    -e 's/^IORDERINGSC = .*/IORDERINGSC = $(IMETIS) $(IPORD)/' -e 's/^IORDERINGSF = .*/IORDERINGSF =/' \
    -e "s|^CC = .*|CC = /usr/bin/mpicc.$MPI|" -e "s|^FC = .*|FC = /usr/bin/mpif90.$MPI|" \
    -e "s|^FL = .*|FL = /usr/bin/mpif90.$MPI|" -e "s|^SCALAP  = .*|SCALAP = -lscalapack-$MPI|" \
    -e 's|^OPTF    = .*|OPTF = -O2 -g1 -fallow-argument-mismatch|' -e 's|^OPTL    = .*|OPTL = -O2 -g1|' \
    -e 's|^OPTC    = .*|OPTC = -O2 -g1|' "$B/Make.inc/Makefile.debian.PAR" > "$B/Makefile.inc"
make -C "$B" -j "$JOBS" all > "$B.build.log" 2>&1
make -C "$B/examples" -j "$JOBS" all >> "$B.build.log" 2>&1
ls "$B/examples" | grep -vE '\.(c|F|o)$'
