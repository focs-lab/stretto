"""SIMIAN for MBI.py, written after MBI's Hermes script (scripts/tools/hermes.py), whose tool SIMIAN
extends. Each program is instrumented as SIMIAN's benchmarks/instruments.sh does it (the clang
tool, or single.sh under the single-path assumption where the clang tool fails), compiled with
ispcxx against the clang tool's runtime and the profiler into i_<program> (SIMIAN takes the
program's name from after "./i_"), and run as `simian -n N`. run.sh
copies this file into MBI's scripts/tools/.

SIMIAN prints "DEADLOCK detected!" or "Verification successful: program is free of deadlocks."
at the end; every other outcome is read as ISP's script reads it (an MBI_MSG_RACE abort, an MPI
error). The column how of collect.py says whether the clang tool or single.sh instrumented."""
import os
import re
import subprocess
import tempfile
from MBIutils import *
from tools.isp import Tool as Isp

SRC = "/MBI-builds/simian-src"
PREFIX = "/MBI-builds/simian"


class Tool(Isp):
    def identify(self):
        return "SIMIAN wrapper"

    def ensure_image(self):
        AbstractTool.ensure_image(self, "-x simian")

    def build(self, rootdir, cached=True):
        if not os.path.exists(f"{PREFIX}/bin/simian"):
            raise RuntimeError(f"SIMIAN is not installed in {PREFIX} (experiments/mbi/verifiers/Dockerfile.simian)")

    def setup(self):
        os.environ['PATH'] = f"{PREFIX}/bin:{os.environ['PATH']}"

    def run(self, execcmd, filename, binary, id, timeout, batchinfo):
        os.environ['PATH'] = f"{PREFIX}/bin:{os.environ['PATH']}"
        cachefile = f'{binary}_{id}'
        execcmd = re.sub("mpirun", "simian", execcmd)
        execcmd = re.sub('-np', '-n', execcmd)
        # simian names its logs after the program, which it reads as ./i_<name> (substr(4))
        execcmd = re.sub(r'\${EXE}', f"./i_{binary}", execcmd)
        execcmd = re.sub(r'\$zero_buffer', "-b", execcmd)
        execcmd = re.sub(r'\$infty_buffer', "-g", execcmd)
        with tempfile.TemporaryDirectory() as tmp:
            self.run_cmd(
                buildcmd=f"cp {filename} {tmp}/source.c && cd {tmp} && "
                         + f"{{ {SRC}/clangTool/clangTool source.c -- -I/usr/include/x86_64-linux-gnu/mpich "
                         + f"-I/usr/lib/gcc/x86_64-linux-gnu/9/include/ && echo 'instrumented with clangTool'; }} || "
                         + f"{{ {SRC}/clangTool/single.sh source.c && echo 'instrumented with single.sh'; }} && "
                         + f"ispcxx -fpermissive -o {tmp}/i_{binary} i_source.c {SRC}/clangTool/GenerateAssumes.cpp "
                         + f"{SRC}/clangTool/IfInfo.cpp {SRC}/profiler/Client.c -I {SRC}/clangTool",
                execcmd=execcmd, cachefile=cachefile, filename=filename, binary=binary, timeout=timeout,
                cwd=tmp, batchinfo=batchinfo)
        subprocess.run("kill -9 $(lsof -t -i:9999) 2>/dev/null", shell=True)

    def parse(self, cachefile):
        output = ""
        for f in (f'{cachefile}.txt', f'logs/simian/{cachefile}.txt'):
            if os.path.exists(f):
                with open(f, 'r', errors='replace') as infile:
                    output = infile.read()
                break
        if os.path.exists(f'{cachefile}.timeout') or os.path.exists(f'logs/simian/{cachefile}.timeout'):
            return 'timeout'
        if not output:
            return 'failure'
        if re.search('Compilation of .*? raised an error \\(retcode: ', output):
            return 'UNIMPLEMENTED'
        if re.search(r'\w+: unknown call\.\s*Add to verifier\.h', output):
            return 'UNIMPLEMENTED'      # an MPI call SIMIAN's verifier does not model (MPI_Probe, ...)
        if re.search(r'DEADLOCK detected!', output):
            return 'deadlock'
        got = Isp.parse(self, cachefile)
        if got == 'other' and re.search(r'Verification successful: program is free of deadlocks', output):
            return 'OK'
        return got
