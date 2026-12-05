"""DAMPI for MBI.py (Dockerfile.dampi). Each program is compiled with MPICH2's mpicc and linked with
P^nMPI before the MPI library, as DAMPI's own dmacc does, and run as `dampi-run -n N`: one run
that records the alternative matches of the wildcard receives, then DAMPI's scheduler, which
reruns the program once per alternative. MBI's $zero_buffer is dropped: DAMPI runs on the MPI
library's own buffering. run.sh copies this file into MBI's scripts/tools/.

Outcome: 'deadlock' when a run hung (DAMPI-RUN rc=124 or 137: dampi-run bounds every run), what
the program said when a run failed on its own check (MBI_MSG_RACE) or in the MPI library (an MPI
error, read as ISP's script reads it), 'abort' for any other run that failed, 'OK' when every run
ended well and the scheduler finished, 'other' otherwise."""
import os
import re
from MBIutils import *
from tools.isp import Tool as Isp

D = "/MBI-builds/dampi"


class Tool(Isp):
    def identify(self):
        return "DAMPI wrapper"

    def ensure_image(self):
        AbstractTool.ensure_image(self, "-x dampi")

    def build(self, rootdir, cached=True):
        if not os.path.exists(f"{D}/bin/dampi-run"):
            raise RuntimeError(f"DAMPI is not installed in {D} (experiments/mbi/verifiers/Dockerfile.dampi)")

    def setup(self):
        os.environ['PATH'] = f"{D}/bin:/opt/mpich2/bin:{os.environ['PATH']}"
        os.environ['LD_LIBRARY_PATH'] = f"/opt/mpich2/lib:{D}/pnmpi/lib/linux64_ubuntu"

    def run(self, execcmd, filename, binary, id, timeout, batchinfo):
        self.setup()
        cachefile = f'{binary}_{id}'
        execcmd = re.sub("mpirun", "dampi-run", execcmd)
        execcmd = re.sub('-np', '-n', execcmd)
        execcmd = re.sub(r'\${EXE}', f"./{binary}", execcmd)
        execcmd = re.sub(r'\$zero_buffer', "", execcmd)
        execcmd = re.sub(r'\$infty_buffer', "", execcmd)
        self.run_cmd(buildcmd=f"/opt/mpich2/bin/mpicc -g -o {binary} {filename} -L{D}/pnmpi/lib/linux64_ubuntu -lpnmpi",
                     execcmd=execcmd, cachefile=cachefile, filename=filename, binary=binary, timeout=timeout,
                     batchinfo=batchinfo)

    def parse(self, cachefile):
        output = ""
        for f in (f'{cachefile}.txt', f'logs/dampi/{cachefile}.txt'):
            if os.path.exists(f):
                with open(f, 'r', errors='replace') as infile:
                    output = infile.read()
                break
        if os.path.exists(f'{cachefile}.timeout') or os.path.exists(f'logs/dampi/{cachefile}.timeout'):
            return 'timeout'
        if not output:
            return 'failure'
        if re.search('Compilation of .*? raised an error \\(retcode: ', output):
            return 'UNIMPLEMENTED'
        rcs = [int(x) for x in re.findall(r'DAMPI-RUN rc=(\d+)', output)]
        if any(rc in (124, 137) for rc in rcs):
            return 'deadlock'
        if re.search('MBI_MSG_RACE', output):
            return 'MBI_MSG_RACE'
        if re.search('Fatal error in P?MPI', output):
            return 'mpierr'
        if any(rc != 0 for rc in rcs):
            return 'abort'
        if rcs and re.search(r'DAMPI-SCHEDULER rc=0', output):
            return 'OK'
        return 'other'
