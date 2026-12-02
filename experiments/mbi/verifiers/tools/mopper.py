"""MOPPER for MBI.py, written after MBI's ISP script (scripts/tools/isp.py), whose tool MOPPER
extends: ISP's scheduler runs the program's first interleaving, and MOPPER encodes the
deadlocks of every matching consistent with that trace as a SAT formula (its SPO encoding,
-E 1, solved with MiniSat). run.sh copies this file into MBI's scripts/tools/.

The outcome says how MOPPER knew: 'deadlock (predicted)' when the formula is satisfiable,
'deadlock' when the traced interleaving itself deadlocked (ISP exits before the encoding), and
otherwise what ISP's script reads from the run's output (an MBI_MSG_RACE abort, an MPI error,
OK). Every outcome but OK, timeout, failure, UNIMPLEMENTED and other counts as a reported error,
as MBI counts it; collect.py's column how keeps predicted apart from observed."""
import os
import re
import subprocess
from MBIutils import *
from tools.isp import Tool as Isp

PREFIX = "/MBI-builds/MOPPER"


class Tool(Isp):
    def identify(self):
        return "MOPPER (ISP 0.2.0 with SAT encodings) wrapper"

    def ensure_image(self):
        AbstractTool.ensure_image(self, "-x mopper")

    def build(self, rootdir, cached=True):
        if not os.path.exists(f"{PREFIX}/bin/ispcc"):
            raise RuntimeError(f"MOPPER is not installed in {PREFIX} (experiments/mbi/verifiers/Dockerfile.mopper)")

    def setup(self):
        os.environ['PATH'] = f"{PREFIX}/bin:{os.environ['PATH']}"

    def run(self, execcmd, filename, binary, id, timeout, batchinfo):
        cachefile = f'{binary}_{id}'
        execcmd = re.sub("mpirun", "isp.exe -E 1 --minisat", execcmd)
        execcmd = re.sub('-np', '-n', execcmd)
        execcmd = re.sub(r'\${EXE}', f"./{binary}", execcmd)
        execcmd = re.sub(r'\$zero_buffer', "-b", execcmd)
        execcmd = re.sub(r'\$infty_buffer', "-g", execcmd)
        if self.run_cmd(buildcmd=f"ispcc -o {binary} {filename}", execcmd=execcmd, cachefile=cachefile,
                        filename=filename, binary=binary, timeout=timeout, batchinfo=batchinfo):
            subprocess.run("kill -9 $(lsof -t -i:9999) 2>/dev/null", shell=True)

    def parse(self, cachefile):
        output = ""
        for f in (f'{cachefile}.txt', f'logs/mopper/{cachefile}.txt'):
            if os.path.exists(f):
                with open(f, 'r', errors='replace') as infile:
                    output = infile.read()
                break
        if re.search(r'Formula is SAT -- DEADLOCK DETECTED', output):
            return 'deadlock (predicted)'
        got = Isp.parse(self, cachefile)
        # MOPPER stops after the encoding of the first interleaving, so ISP's closing line ("ISP
        # detected no deadlocks") never comes: an unsatisfiable formula of a run that ended is its OK
        if got == 'other' and re.search(r'Formula is UNSAT', output):
            return 'OK'
        return got
