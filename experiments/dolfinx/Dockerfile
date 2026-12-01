# The experiment image with what DOLFINx's C++ library, its unit tests and its demos need beyond
# it: CMake, Boost, pugixml, spdlog, parallel HDF5 and ParMETIS (Open MPI builds in Ubuntu; its
# PT-SCOTCH has no CMake configuration, which DOLFINx needs), Catch2, BLAS and LAPACK for Basix, a Python with venv for FFCx, and gdb for hangs. Basix, UFL
# and FFCx are built from source by build.sh into the mounted work directory.
FROM stretto-exp:24.04
USER root
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      cmake ninja-build pkg-config libboost-dev libpugixml-dev libspdlog-dev \
      libhdf5-openmpi-dev libparmetis-dev catch2 liblapack-dev libblas-dev \
      python3-dev python3-venv gdb file \
    && rm -rf /var/lib/apt/lists/*
