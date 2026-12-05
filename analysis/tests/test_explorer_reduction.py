"""The persistent-set reduction of stretto.explore against the unreduced explorer, beyond T10.

docs/theory/explorer-reduction.tex proves that reduce=True reaches, up to an equivalence of
states, every terminal state that reduce=False reaches. The equivalence forgets the order in
which transitions of different ranks appended to the ordered history fields Outcome.probes and
Outcome.marks, so Outcome.sig(), which keeps those tuples in order, may differ:

  * RawSigOrder: two forced probes, or two marked waits, on different ranks. Both are taken
    alone, rank by rank, so the reduced explorer records one order and the unreduced one both.
    Expected to fail while sig() keeps the cross-rank order (the theorem's normalised
    signature, normalised_sigs below, agrees, which NormalisedSig checks).
  * SigHidesSent: explore() keeps one outcome per sig(), and sig() has neither the sends'
    destinations and tags (Outcome.sent) nor the collective counts (Outcome.ncoll), which
    report.skeleton_divergence reads for the L2 "every execution" and dismissal claims. Two
    executions with the same matching that issue a send with different tags are one outcome.
    Expected to fail while explore() deduplicates by sig(); with either value of reduce.
  * RootOutsideCommunicator: the theorem's premise (P3) is needed; see the class."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest

from stretto import dsl
from stretto.dsl import ANY, Coll, If, Irecv, Recv, Send, Wait, Waitany
from stretto.explore import explore


def normalised_sigs(res):
    """Outcome.sig() with the probe results as a set and the marks as a multiset."""
    return {(o.kind, o.matching, o.orphans, o.leaked, o.errors, o.unknown, frozenset(o.probes),
             tuple(sorted(o.marks))) for o in res.outcomes}


MARKS = {0: [Send(1, 1, req="a"), Wait("a", "x")],
         1: [Send(0, 1, req="b"), Wait("b", "y")]}
PROBES = {0: [dsl.Iprobe(ANY, ANY)], 1: [dsl.Iprobe(ANY, ANY)]}
FORCED = {(0, 0): None, (1, 0): None}


class RawSigOrder(unittest.TestCase):
    @unittest.expectedFailure        # a gap documented in docs/theory/explorer-reduction.tex
    def test_marked_waits_on_two_ranks(self):
        red = explore(MARKS, None)
        naive = explore(MARKS, None, reduce=False)
        self.assertEqual(red.sigs(), naive.sigs())

    @unittest.expectedFailure        # a gap documented in docs/theory/explorer-reduction.tex
    def test_forced_probes_on_two_ranks(self):
        red = explore(PROBES, None, force_probes=FORCED)
        naive = explore(PROBES, None, force_probes=FORCED, reduce=False)
        self.assertEqual(red.sigs(), naive.sigs())


class NormalisedSig(unittest.TestCase):
    def test_marked_waits_on_two_ranks(self):
        self.assertEqual(normalised_sigs(explore(MARKS, None)),
                         normalised_sigs(explore(MARKS, None, reduce=False)))

    def test_forced_probes_on_two_ranks(self):
        self.assertEqual(normalised_sigs(explore(PROBES, None, force_probes=FORCED)),
                         normalised_sigs(explore(PROBES, None, force_probes=FORCED, reduce=False)))


class RootOutsideCommunicator(unittest.TestCase):
    """Premise (P3) of the theorem: every root and in-neighbour of a collective is a member of
    its communicator. Here rank 0's bcast names root 7, so its member is never ready, and the
    collective-mismatch error is recorded only if rank 1's member fires after rank 0 has issued:
    the reduced explorer issues rank 0 first and always records it, the unreduced one also
    fires rank 1 before and does not. Expected to fail (an erroneous MPI program: invalid root)."""
    prog = {0: [Coll("bcast", root=7)], 1: [Coll("reduce", root=0)]}

    @unittest.expectedFailure        # a gap documented in docs/theory/explorer-reduction.tex
    def test_mismatch_error_does_not_depend_on_the_order(self):
        self.assertEqual(normalised_sigs(explore(self.prog, None)),
                         normalised_sigs(explore(self.prog, None, reduce=False)))


class SigHidesSent(unittest.TestCase):
    # rank 0 receives from 1 and from 2 and branches on which one Waitany returns: the tag of
    # its send to rank 3 differs, the matching does not
    prog = {0: [Irecv(1, 1, req="a"), Irecv(2, 1, req="b"), Waitany(("a", "b"), into="i"),
                If(lambda e: e["i"] == 0, (Send(3, 5),), (Send(3, 6),))],
            1: [Send(0, 1)], 2: [Send(0, 1)], 3: [Recv(0, ANY)]}

    @unittest.expectedFailure        # a gap documented in docs/theory/explorer-reduction.tex
    def test_both_tags_reach_the_outcomes(self):
        for reduce in (True, False):
            res = explore(self.prog, None, reduce=reduce)
            tags = {tag for o in res.outcomes for key, dst, tag, comm in o.sent if key == (0, 0)}
            self.assertEqual(tags, {5, 6}, f"reduce={reduce}: {len(res.outcomes)} outcome(s)")


if __name__ == "__main__":
    unittest.main()
