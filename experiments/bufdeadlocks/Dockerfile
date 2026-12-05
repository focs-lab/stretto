# MUST 1.11.2 (experiments/protocol/must/Dockerfile: the experiment image with MUST built against
# its Open MPI 4.1.6 and MPICH 4.2.0) with what the blind scans' builds of 3-4 Dec need (the image
# of experiments/container/Dockerfile.scan: CMake, Ninja, pkg-config, BLAS and LAPACK, the
# autotools), ParMETIS for Zoltan's driver (as the DOLFINx image of experiments/zoltan) and hwloc
# for StarPU (as the image of experiments/starpu): one image in which the seven codes are built
# once and run untraced, at a forced eager limit, and under MUST, from the same build.
# Build: docker build -t bufdl-must:24.04 experiments/bufdeadlocks (needs stretto-must-u:24.04)
FROM stretto-must-u:24.04
ARG SNAPSHOT=20261007T095400Z
USER root
RUN apt-get update --snapshot "$SNAPSHOT" \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends --snapshot "$SNAPSHOT" \
      cmake ninja-build pkg-config libblas-dev liblapack-dev gdb file autoconf automake libtool libtool-bin m4 \
      libparmetis-dev libhwloc-dev bc \
 && rm -rf /var/lib/apt/lists/*
