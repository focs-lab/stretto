"""MBI's script for Hermes (scripts/tools/hermes.py) in the Ubuntu 16.04 image (Dockerfile.hermes16).
Its run and parse are MBI's. Its setup differs in two points the older system needs: the clang
tool's compilation database leaves out MBI's -I/usr/include/linux/, whose time.h redefines
struct timeval against Ubuntu 16.04's glibc and stops the clang tool on every program, and the
MPI library is not selected with update-alternatives (Ubuntu 16.04 has MPICH only). run.sh copies
this file into MBI's scripts/tools/."""
import os
from MBIutils import *
from tools.hermes import Tool as Hermes


class Tool(Hermes):
    def identify(self):
        return "Hermes wrapper (Ubuntu 16.04)"

    def ensure_image(self):
        AbstractTool.ensure_image(self, "-x hermes16")

    def build(self, rootdir, cached=True):
        if not os.path.exists('/MBI-builds/hermes/bin/ispcc'):
            raise RuntimeError("Hermes is not installed in /MBI-builds/hermes (experiments/mbi/verifiers/Dockerfile.hermes16)")

    def setup(self):
        os.environ['PATH'] = f"{os.environ['PATH']}:/MBI-builds/hermes/bin/"
        if os.path.exists("compile_commands.json"):
            return
        with open('compile_commands.json', 'w') as outfile:
            outfile.write("[{")
            outfile.write('  "command": "/usr/bin/cxx -c -I/MBI-builds/hermes/clangTool/ -I/usr/include/mpich '
                          '-I/MBI-builds/hermes/clangTool/clang+llvm-3.8.0-x86_64-linux-gnu-debian8/lib/clang/3.8.0/include/ '
                          '-fpermissive -pthread source.c",\n')
            outfile.write(f'          "directory": "{self.rootdir}/logs/hermes16",\n')
            outfile.write(f'          "file": "{self.rootdir}/logs/hermes16/source.c"\n')
            outfile.write('}]')
