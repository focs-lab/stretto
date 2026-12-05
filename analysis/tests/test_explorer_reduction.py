"""The persistent-set reduction of stretto.explore against the unreduced explorer, beyond T10.

docs/theory/explorer-reduction.tex proves that reduce=True reaches, up to an equivalence of
states, every terminal state that reduce=False reaches. Three gaps that the proof found were
fixed on 6 Dec 2026, and these tests, expected failures until then, now pass:

  * RawSigOrder: two forced probes, or two marked waits, on different ranks. Both are taken
    alone, rank by rank, so the reduced explorer records one order and the unreduced one both;
    Outcome.sig() now counts probe results as a set and marks as a multiset, as the theorem's
    equivalence does (normalised_sigs below, which NormalisedSig checks, is the same).
  * SigHidesSent: explore() keeps one outcome per sig(), which had neither the sends'
    destinations and tags (Outcome.sent) nor the collective counts (Outcome.ncoll), which
    report.skeleton_divergence reads for the L2 "every execution" and dismissal claims: two
    executions with the same matching that issue a send with different tags were one outcome,
    with either value of reduce. sig() now has them, and the final positions (Outcome.stops).
  * RootOutsideCommunicator: a group whose members have all issued but that never fires after
    the last issue had its collective-mismatch error recorded or not depending on the order of
    the issues; the terminal state now records it, so premise (P3) is no longer needed for it."""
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
    def test_marked_waits_on_two_ranks(self):
        red = explore(MARKS, None)
        naive = explore(MARKS, None, reduce=False)
        self.assertEqual(red.sigs(), naive.sigs())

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
    before 6 Dec 2026 the reduced explorer issued rank 0 first and always recorded it, the
    unreduced one also fired rank 1 before and did not (an erroneous MPI program: invalid root)."""
    prog = {0: [Coll("bcast", root=7)], 1: [Coll("reduce", root=0)]}

    def test_mismatch_error_does_not_depend_on_the_order(self):
        self.assertEqual(normalised_sigs(explore(self.prog, None)),
                         normalised_sigs(explore(self.prog, None, reduce=False)))


class SigHidesSent(unittest.TestCase):
    # rank 0 receives from 1 and from 2 and branches on which one Waitany returns: the tag of
    # its send to rank 3 differs, the matching does not
    prog = {0: [Irecv(1, 1, req="a"), Irecv(2, 1, req="b"), Waitany(("a", "b"), into="i"),
                If(lambda e: e["i"] == 0, (Send(3, 5),), (Send(3, 6),))],
            1: [Send(0, 1)], 2: [Send(0, 1)], 3: [Recv(0, ANY)]}

    def test_both_tags_reach_the_outcomes(self):
        for reduce in (True, False):
            res = explore(self.prog, None, reduce=reduce)
            tags = {tag for o in res.outcomes for key, dst, tag, comm in o.sent if key == (0, 0)}
            self.assertEqual(tags, {5, 6}, f"reduce={reduce}: {len(res.outcomes)} outcome(s)")


if __name__ == "__main__":
    unittest.main()
