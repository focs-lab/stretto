# The image of experiments/container/Dockerfile.scan with what MUMPS's parallel build needs:
# ScaLAPACK and BLACS for MPICH (MUMPS is Fortran; Open MPI's Fortran bindings bypass C
# interposition, so the traced build uses MPICH) and for Open MPI (the untraced runs at a forced
# eager limit, eager.sh), and METIS.
FROM bscan-exp:24.04
USER root
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      libscalapack-mpich-dev libscalapack-openmpi-dev libmetis-dev \
    && rm -rf /var/lib/apt/lists/*
