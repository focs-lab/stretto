#!/usr/bin/env bash
# Build the codes of cases.tsv with their committed build scripts, untraced and without
# ThreadSanitizer, in the image of the Dockerfile here, the work directory mounted at /h (sources
# under /h/src, the repository at /h/repo, build trees under /h/build), as each script's header
# says: LAMMPS (experiments/lammps-suite/build.sh), SPARTA, SPPARKS and LIGGGHTS-PUBLIC
# (experiments/sparta/build.sh), Zoltan and its driver zdrive (experiments/zoltan/build.sh) and
# StarPU with its MPI tests (experiments/starpu/build.sh, TSAN=0: gcc, no ThreadSanitizer stub).
# Zoltan2 is the blind scan's own Trilinos build, mounted read-only at /h/build/trilinos-plain.
#   docker run --rm --name evalfix-bufdl-build --cpuset-cpus 12-15,44-47 --memory 24g --ulimit core=0 \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/evalfix/bd:/h -w /h bufdl-must:24.04 \
#     /h/repo/experiments/bufdeadlocks/build.sh
# JOBS (default 8) bounds the parallel jobs of each build.
set -euo pipefail
export JOBS=${JOBS:-8} VARIANT=plain
R=/h/repo
"$R/experiments/lammps-suite/build.sh"
"$R/experiments/sparta/build.sh" sparta spparks liggghts
"$R/experiments/zoltan/build.sh"
TSAN=0 "$R/experiments/starpu/build.sh" openmpi
ls -l /h/build/lammps-plain/lmp /h/build/sparta-plain/exe /h/build/spparks-plain/exe /h/build/liggghts-plain/exe \
  /h/build/zoltan-plain/src/driver/zdrive.exe /h/build/spu-openmpi-plain/mpi/tests/early_request
