# The experiment image with what AMReX's library and its CTest suite need beyond it: CMake and
# Ninja, FFTW (the FFT tests), and gdb for hangs.
FROM stretto-exp:24.04
USER root
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      cmake ninja-build pkg-config libfftw3-dev gdb file \
    && rm -rf /var/lib/apt/lists/*
