"""The least-closure check (stretto.least, docs/theory/single-change-class.tex) and the exactness
of the fast check's graph step (docs/theory/fast-check.tex, theorem F)."""
import os
import random
import sys
import unittest
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from stretto import dsl, explore, fast, trace as T
from stretto.feasible import breakpoints, check
from stretto.least import least_check
from stretto.matching import build_graph, candidates_full

from test_checker import e6_traces, irecv, mk, random_probe_trace, recv, send, wait


def nonblocking_witness():
    """The proof appendix's first witness of monotonicity: rank 0 posts Irecv r(ANY),
    Irecv r'(from 1), waits for both, then receives r3(ANY); rank 1 sends s_o then s_1, rank 2
    sends s, all with one tag. In the run r <- s_o, r' <- s_1, r3 <- s."""
    return mk({0: [irecv(T.ANY, 1, req=1), irecv(1, 1, req=2), wait((1, 1, 1)), wait((2, 1, 1)),
                   recv(T.ANY, 1, 2, 1)],
               1: [send(0, 1), send(0, 1)],
               2: [send(0, 1)]})


def steals(t):
    return [a for a in candidates_full(t, lambda x, y: False)[0] if a.kind == "steal"]


class LeastClosure(unittest.TestCase):
    def test_witness_accepted_where_the_horizon_check_rejects(self):
        """At B = inf the horizon judges r' (its message s_1 is issued) and (O1) fails for it,
        as r' accepts the released s_o; the steal r <- s itself needs neither r' nor s_1, and
        an execution in which rank 2's message reaches r first realises it."""
        t = nonblocking_witness()
        a = next(a for a in steals(t) if a.recv == (0, 0) and t.sends[a.send].rank == 2)
        self.assertFalse(check(t, a.M, a.changed, None, "L1").feasible)
        v = least_check(t, a.M, a.recv, None)
        self.assertTrue(v.feasible, v.reason)
        self.assertNotIn((0, 2, "i"), v.nodes)          # r' (record 2, after init) is not needed

    def _dominates(self, t, tally):
        for B in breakpoints(t) + [None]:
            for a in steals(t):
                g = check(t, a.M, a.changed, B, "L1")
                v = least_check(t, a.M, a.recv, B)
                if v is None:
                    continue
                tally[(g.feasible, v.feasible)] += 1
                if g.feasible:
                    self.assertTrue(v.feasible, f"{a.describe(t)} at B={B}: {v.reason}")

    def test_dominates_the_horizon_check_on_random_runs(self):
        """Every steal the horizon check accepts, the least-closure check accepts (a realisation
        over the horizon is a member of the class), on random runs with probes, Irecvs, ANY_TAG
        receives and nonblocking collectives, and on E6's random programs."""
        rng = random.Random(20261205)
        tally = Counter()
        for i in range(40):
            t = random_probe_trace(rng, rng.choice([3, 4, 5]), rounds=3, shapes=True)
            with self.subTest(trace=i):
                self._dominates(t, tally)
        for i, t in enumerate(e6_traces(20, 5000)):
            with self.subTest(program=i):
                self._dominates(t, tally)
        self.assertGreater(tally[(True, True)], 100, dict(tally))
        self.assertGreater(tally[(False, False)], 10, dict(tally))

    def test_sound_against_the_explorer(self):
        """Every steal the least-closure check accepts at B = inf on E6's random programs is
        realised by the explorer on the straight-line program: some execution has the new
        match and every match of the least set as the alternative has it."""
        checked = 0
        for i, t in enumerate(e6_traces(40, 5000)):
            if build_graph(t, t.observed, None, None).find_cycle() is not None:
                continue
            prog = None
            for a in steals(t):
                v = least_check(t, a.M, a.recv, None)
                if v is None or not v.feasible:
                    continue
                if any(t.sends[k].ready_mode for k in t.sends):
                    break                                 # ready sends: see realised_but_pruned
                pairs = {rk: sk for rk, sk in a.M.items()
                         if (t.recvs[rk].rank, t.recvs[rk].idx, "m" if not t.recvs[rk].blocking else "c") in v.nodes}
                prog = prog or dsl.program_from_trace(t)
                try:
                    res = explore.explore(prog, None, force={a.recv: a.send}, max_states=20000, comms=t.comm_members)
                except (explore.StateCapReached, explore.ExploreError):
                    continue
                ok = any(all(dict(o.matching).get(rk) == sk for rk, sk in pairs.items()) for o in res.outcomes)
                self.assertTrue(ok, f"program {i}: {a.describe(t)} accepted, not realised")
                checked += 1
        self.assertGreater(checked, 20)


class FastGraphStepExact(unittest.TestCase):
    """Theorem F (docs/theory/fast-check.tex): with the closure fixed, the fast check's two
    reachability queries in the observed graph decide the acyclicity of the alternative's graph
    over the horizon exactly. So the fast check never rejects by a cycle a steal that the
    generic check accepts (the "conservative step" of the proof appendix never fires)."""

    @staticmethod
    def cycle_through_a_competitor():
        """Rank 0 posts x = Irecv(ANY, tag 2) and q = Irecv(from 1, tag 2), then receives
        r = Recv(ANY, ANY) and r2 = Recv(ANY, tag 1) and waits for x and q. Rank 1 sends s''
        (tag 2), then s (tag 1, synchronous), then z to rank 3, which then sends m_x (tag 2) to
        rank 0; rank 2 sends tag 7. In the run x <- m_x, q <- s'', r <- rank 2, r2 <- s. The
        kernel steal r <- s needs s'' matched first (r accepts it; the sender-side order edge from
        q's match), q needs x matched first (x accepts s''), and x's message follows the
        completion of s: the fast check finds
        compl(s) ~> m(q, s'') in the observed graph, and the cycle lies in the horizon."""
        return mk({0: [irecv(T.ANY, 2, req=1), irecv(1, 2, req=2), recv(T.ANY, T.ANY, 2, 7),
                       recv(T.ANY, 1, 1, 1), wait((1, 3, 2), (2, 1, 2), kind="waitall")],
                   1: [send(0, 2), send(0, 1, mode="ssend"), send(3, 5)],
                   2: [send(0, 7)],
                   3: [recv(1, 5, 1, 5), send(0, 2)]})

    def test_cycle_through_a_competitor(self):
        t = self.cycle_through_a_competitor()
        a = next(a for a in steals(t) if a.recv == (0, 2) and t.sends[a.send].rank == 1)
        for B in (4, None):          # below 4 bytes s'' waits for q: the run is not realisable
            f = fast.Observed(t, B).check_alternative(a)
            g = check(t, a.M, a.changed, B, "L1")
            self.assertEqual((f.feasible, f.reason), (False, "constraint cycle"), f)
            self.assertEqual((g.feasible, g.reason), (False, "constraint cycle"), g)
            self.assertFalse(least_check(t, a.M, a.recv, B).feasible)

    def test_no_conservative_rejection_on_random_runs(self):
        rng = random.Random(20261023)
        n = cyc = 0
        traces = [random_probe_trace(rng, rng.choice([3, 4, 5]), rounds=3, shapes=True) for _ in range(60)]
        for i, t in enumerate([self.cycle_through_a_competitor()] + traces + list(e6_traces(60, 5000))):
            ix = t.fast_indexes()
            if ix.lamport() is None:
                continue
            for B in breakpoints(t) + [None]:
                ob = fast.Observed(t, B, ix)
                for a in steals(t):
                    f = ob.check_alternative(a)
                    if f is None or f.feasible or f.reason != "constraint cycle":
                        continue
                    n += 1
                    g = check(t, a.M, a.changed, B, "L1")
                    self.assertFalse(g.feasible, f"trace {i}: {a.describe(t)} at B={B}")
                    cyc += g.reason == "constraint cycle"
        print(f"fast cycle rejections: {n}, generic cycle rejections among them: {cyc}", file=sys.stderr)
        self.assertGreater(n, 0)


if __name__ == "__main__":
    unittest.main()
