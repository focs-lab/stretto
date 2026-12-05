"""The analysis with a pool of workers (report.analyze(workers=N), stretto analyze --workers N)
reports exactly what it reports alone: the same findings, notes, profiles and order, on the
golden traces (real tracer output, one and several threads), E6's random programs and random
runs with many probes per rank, by the indexed checker and by the generic one.

   cd analysis && python3 -m unittest tests.test_workers"""
import glob
import json
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from stretto import report as R, trace as T  # noqa: E402
import test_checker as tc  # noqa: E402


def text(t, workers, **kw):
    rep = R.analyze(t, with_sp=False, workers=workers, **kw)
    return json.dumps(R.to_json(t, rep), default=str, sort_keys=False) + R.format_report(t, rep, show_infeasible=True)


class SameReport(unittest.TestCase):
    def same(self, t, label, **kw):
        alone = text(t, 1, **kw)
        for n in (2, 3):
            self.assertEqual(text(t, n, **kw), alone, f"{label}, {n} workers, {kw}")

    def test_golden_traces(self):
        dirs = sorted(glob.glob(os.path.join(HERE, "golden", "*", "*")))
        self.assertGreater(len(dirs), 40)
        for d in dirs:
            with self.subTest(d):
                self.same(T.load(d), d)

    def test_random_programs(self):
        for i, t in enumerate(tc.e6_traces(12, 5000)):
            with self.subTest(i):
                self.same(t, f"e6 #{i}")
                self.same(t, f"e6 #{i}", generic=True)
                self.same(t, f"e6 #{i}", full_profile=True)

    def test_random_probe_runs(self):
        rng = random.Random(20261205)
        for i in range(8):
            t = tc.random_probe_trace(rng, rng.choice([3, 4]), polls=i % 2 == 0)
            with self.subTest(i):
                self.same(t, f"probes #{i}")
                self.same(t, f"probes #{i}", generic=True)

    def test_cross_check_records_the_same_checks(self):
        """CrossCheckStats takes every check, from whichever worker made it, in item order;
        only the generic check's seconds differ."""
        rng = random.Random(7)
        t = tc.random_probe_trace(rng, 4)
        got = []
        for n in (1, 3):
            stats = R.CrossCheckStats(rejections=True)
            R.analyze(t, with_sp=False, cross_stats=stats, workers=n)
            got.append([c[:-1] for c in stats.checks])
        self.assertTrue(got[0])
        self.assertEqual(got[1], got[0])

    def test_a_program_that_catches_sigterm(self):
        """The workers end, and the pool with them, in a process whose own SIGTERM handler
        does not exit (the protocol's scheduler's: a suite run once hung in a pool's terminate,
        its workers printing the scheduler's message instead of ending). Both the finished
        pool and one whose iteration is abandoned, in a process of its own under a timeout."""
        import subprocess
        code = (
            "import signal, sys; sys.path.insert(0, %r)\n"
            "signal.signal(signal.SIGTERM, lambda *a: print('handler', file=sys.stderr))\n"
            "from stretto import report as R\n"
            "assert list(R._pool_map(lambda x: x * x, list(range(40)), 3)) == [x * x for x in range(40)]\n"
            "g = R._pool_map(lambda x: x, list(range(40)), 3); next(g); g.close()\n"
            "print('done')\n") % os.path.dirname(HERE)
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, "done"), p.stderr[-2000:])
        self.assertNotIn("handler", p.stderr)

    def test_the_worker_count_is_explicit(self):
        import contextlib
        import io
        from stretto import cli
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            cli.main(["analyze", "--workers", "0", os.path.join(HERE, "golden", "openmpi", "01_master_worker_anysource")])


if __name__ == "__main__":
    unittest.main()
