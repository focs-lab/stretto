"""The tracer's writer (tracer/mpitrace.c, section "trace writer"): records are copied into a
shared mapping of the rank's file instead of written per record. The file must hold the same
bytes as the plain writer's (STRETTO_TRACE_MMAP=0), and a run that ends early must leave every
record written before its end: the harness reads an unpaired begin as a call the rank was
blocked in when its timeout killed the run (stretto.trace._fold_begins). Built tracer and
mpirun needed; they skip otherwise (fail under STRETTO_REQUIRE_TRACES=1).

   cd analysis && python3 -m unittest tests.test_tracer_writer"""
import glob
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "analysis"))
from stretto import trace as T  # noqa: E402

REQUIRE = os.environ.get("STRETTO_REQUIRE_TRACES") == "1"
MPIRUN = "/usr/bin/mpirun.openmpi"

# argv: mode (finish | hang | exit), a directory for the pid files, the number of exchanges.
# Every rank exchanges with its neighbours, then sends a message large enough that its record
# (with STRETTO_PAYLOAD) outgrows both the record's frame buffer and the stream's buffer; hang:
# every rank then waits for a message nobody sends; exit: every rank exits without MPI_Finalize.
PROGRAM = r"""
#include <mpi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static double big[20000], got[20000];
int main(int argc, char **argv) {
    MPI_Init(&argc, &argv);
    int r, np; MPI_Comm_rank(MPI_COMM_WORLD, &r); MPI_Comm_size(MPI_COMM_WORLD, &np);
    int n = atoi(argv[3]), to = (r + 1) % np, from = (r + np - 1) % np;
    for (int i = 0; i < n; i++) {
        double x = i, y;
        MPI_Sendrecv(&x, 1, MPI_DOUBLE, to, i % 7, &y, 1, MPI_DOUBLE, from, i % 7, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
    }
    for (int i = 0; i < 20000; i++) big[i] = i * 0.5;
    MPI_Sendrecv(big, 20000, MPI_DOUBLE, to, 100, got, 20000, MPI_DOUBLE, from, 100, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
    MPI_Barrier(MPI_COMM_WORLD);
    char path[4096];
    snprintf(path, sizeof path, "%s/pid-%d", argv[2], r);
    FILE *f = fopen(path, "w"); fprintf(f, "%d\n", (int)getpid()); fclose(f);
    if (strcmp(argv[1], "hang") == 0) {
        double z;
        MPI_Recv(&z, 1, MPI_DOUBLE, from, 999, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
    }
    if (strcmp(argv[1], "exit") == 0) exit(0);
    MPI_Finalize();
    return 0;
}
"""


def read(path):
    with open(path) as fh:
        return fh.read()


class TraceWriter(unittest.TestCase):
    NP = 3
    N = 20000           # about 3 MB a rank: the writer maps several windows

    @classmethod
    def setUpClass(cls):
        cls.tracer = os.path.join(ROOT, "tracer", "bin", "openmpi", "libstretto-trace.so")
        missing = [p for p in (cls.tracer, MPIRUN, "/usr/bin/mpicc.openmpi") if not os.path.exists(p)]
        if missing:
            if REQUIRE:
                raise AssertionError(f"not built: {missing}")
            raise unittest.SkipTest(f"not built: {missing}")
        cls.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(cls.tmp.name, "w.c")
        with open(src, "w") as fh:
            fh.write(PROGRAM)
        cls.exe = os.path.join(cls.tmp.name, "w")
        subprocess.run(["/usr/bin/mpicc.openmpi", "-O1", "-o", cls.exe, src], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def launch(self, d, mode, plain=False):
        tdir, pids = os.path.join(d, "trace"), os.path.join(d, "pids")
        os.makedirs(pids, exist_ok=True)
        env = ["-x", f"LD_PRELOAD={self.tracer}", "-x", f"STRETTO_TRACE_DIR={tdir}", "-x", "STRETTO_PAYLOAD=200000"]
        if plain:
            env += ["-x", "STRETTO_TRACE_MMAP=0"]
        cmd = [MPIRUN, "--oversubscribe", "-np", str(self.NP), *env, self.exe, mode, pids, str(self.N)]
        return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                text=True), tdir, pids

    def files(self, tdir):
        out = {}
        for p in sorted(glob.glob(os.path.join(tdir, "rank-*.jsonl"))):
            with open(p, "rb") as fh:
                out[os.path.basename(p)] = fh.read()
        return out

    def wait_blocked(self, p, tdir, pids):
        """The pids of the ranks once every rank's begin of its last receive is in its file."""
        deadline = time.time() + 60
        while time.time() < deadline:
            got = sorted(glob.glob(os.path.join(pids, "pid-*")))
            if len(got) == self.NP:
                fs = self.files(tdir)
                if len(fs) == self.NP and all(b'"call":"recv"' in v.rstrip(b"\0").rsplit(b"\n", 2)[-2] for v in fs.values()):
                    return [int(read(g)) for g in got]
            time.sleep(0.2)
        p.kill()
        self.fail("the ranks did not block in their last receive: " + p.communicate()[1][-2000:])

    def test_the_file_is_the_plain_writers(self):
        """A finished run's files hold exactly the bytes the plain writer writes: no zero tail,
        the large record whole."""
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            p, t1, _ = self.launch(d1, "finish")
            _, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, err[-2000:])
            p, t2, _ = self.launch(d2, "finish", plain=True)
            _, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, err[-2000:])
            # the site records' addresses differ by the run's address randomisation, their
            # offsets in their objects do not
            def same(v):
                return re.sub(rb'"addr":(\d+),"base":(\d+)', lambda m: b'"off":%d' % (int(m[1]) - int(m[2])), v)
            a, b = self.files(t1), self.files(t2)
            self.assertEqual(sorted(a), [f"rank-{r}.jsonl" for r in range(self.NP)])
            for f in a:
                self.assertGreater(len(a[f]), 3 << 20)
                self.assertTrue(a[f].endswith(b"\n") and b'"op":"finalize"' in a[f].rsplit(b"\n", 2)[-2], a[f][-200:])
                self.assertIn(b'"op":"site"', a[f])
                self.assertEqual(same(a[f]), same(b[f]), f)
            t = T.load(t1)
            self.assertEqual(t.truncated, [])
            self.assertEqual(len(t.sends), self.NP * (self.N + 1))

    def killed(self, sig):
        with tempfile.TemporaryDirectory() as d:
            p, tdir, pids = self.launch(d, "hang")
            for pid in self.wait_blocked(p, tdir, pids):
                os.kill(pid, sig)
            try:
                p.communicate(timeout=60)
            except subprocess.TimeoutExpired:
                p.kill()
                p.communicate()
            return self.files(tdir), T.load(tdir)

    def check_blocked(self, t):
        self.assertEqual(sorted(t.truncated), list(range(self.NP)))
        self.assertEqual(sorted(rec.rank for rec in t.blocked_calls()), list(range(self.NP)))
        self.assertEqual([rec.raw.get("call") for rec in t.blocked_calls()], ["recv"] * self.NP)
        self.assertEqual(len(t.sends), self.NP * (self.N + 1))
        self.assertFalse([w for w in t.warnings if "partial" in w], t.warnings)

    def test_sigkill_keeps_every_record(self):
        """Killed by SIGKILL inside a receive, which no handler sees: every record is in the
        file, followed by the zero bytes of the window, which the loader drops."""
        files, t = self.killed(signal.SIGKILL)
        for f, v in files.items():
            self.assertTrue(v.endswith(b"\0"), f)
            self.assertTrue(v.rstrip(b"\0").endswith(b"\n"), f)
        self.check_blocked(t)

    def test_sigterm_cuts_the_file(self):
        """The harness's timeout sends SIGTERM: the handler cuts the file after its last record
        and the rank ends by the signal as before."""
        files, t = self.killed(signal.SIGTERM)
        for f, v in files.items():
            self.assertNotIn(b"\0", v[-4096:], f)
            last = v.rsplit(b"\n", 2)[-2]
            self.assertTrue(v.endswith(b"\n") and b'"op":"begin","call":"recv"' in last, (f, v[-300:]))
        self.check_blocked(t)

    def test_exit_without_finalize_cuts_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            p, tdir, _ = self.launch(d, "exit")
            p.communicate(timeout=120)
            files = self.files(tdir)
            self.assertEqual(len(files), self.NP)
            for f, v in files.items():
                self.assertTrue(v.endswith(b"}\n"), (f, v[-300:]))
                self.assertNotIn(b"\0", v[-4096:], f)
            t = T.load(tdir)
            self.assertEqual(sorted(t.truncated), list(range(self.NP)))
            self.assertEqual(len(t.sends), self.NP * (self.N + 1))


if __name__ == "__main__":
    unittest.main()
