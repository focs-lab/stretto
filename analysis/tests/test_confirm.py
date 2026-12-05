"""The replay classifier and the pin-applied check, without running MPI."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from stretto.confirm import (PIN_INLINE_MAX, all_matched, changed_pin, classify_rc, control_pin, expected_outcomes,  # noqa: E402
                             horizon_pins, judge_replay, parse_pins, pin_assignment, pins_applied, pins_matched,
                             required_matches, strict_verdict, strip_identity, trace_matches, unpinned_violation)
from stretto import confirm as C  # noqa: E402
from stretto import trace as T  # noqa: E402
from stretto.matching import candidates_full  # noqa: E402
from stretto.report import Finding, analyze  # noqa: E402
from test_checker import failed_iprobe, mk, recv, send, wait  # noqa: E402
import test_checker as TC  # noqa: E402
from test_hb import irecv, reply_to_pending_receive, stolen_after_later_receive  # noqa: E402

APPLIED = ("[stretto-pin] rank 0: 2 pin(s) active\n[stretto-pin] rank 0: applied widx=0 src=2 (world 2) tag=5\n"
           "[stretto-pin] rank 0: applied widx=1 src=1 (world 1) tag=5\n[stretto-pin] rank 1: applied probe pidx=0\n")


def bare(pins):
    """The pins without the identities their tokens carry."""
    return [strip_identity(p) for p in pins]


class Classify(unittest.TestCase):
    def test_exit_statuses(self):
        self.assertEqual(classify_rc(0, ""), "FINISHED")
        self.assertEqual(classify_rc(124, ""), "TIMEOUT")
        self.assertEqual(classify_rc(137, ""), "KILLED")           # SIGKILL: a memory cap or a kill, not a hang
        self.assertEqual(classify_rc(137, "", 12.0, 60), "KILLED")  # killed before the timeout: not a hang
        self.assertEqual(classify_rc(137, "", 65.2, 60), "TIMEOUT")  # timeout's own -k kill of a job that ignored SIGTERM
        self.assertEqual(classify_rc(1, "*** MPI_ERR_TRUNCATE: message truncated"), "MPI-ERROR:MPI_ERR_TRUNCATE")
        self.assertEqual(classify_rc(1, "the application printed 'truncated' itself"), "APP-ERROR:1")
        self.assertEqual(classify_rc(139, ""), "SIGNAL:11")

    def test_only_a_hang_with_applied_pins_confirms_a_deadlock(self):
        self.assertEqual(expected_outcomes(Finding("1", "1d", "L1+SP", "")), {"TIMEOUT"})
        self.assertEqual(expected_outcomes(Finding("1", "1f", "L1", "")), set())

    def test_of_class_1a_only_a_truncation_is_confirmable(self):
        """MPI reports a message longer than its receive; neither library reports a type
        signature mismatch or a ready send with no receive posted."""
        trunc = Finding("1", "1a", "L1", "recv(0, 0) <- send(2, 0)", error="truncate")
        self.assertEqual(expected_outcomes(trunc), {"MPI-ERROR:MPI_ERR_TRUNCATE"})
        self.assertEqual(expected_outcomes(Finding("1", "1a", "L1", "", error="type")), set())
        self.assertEqual(expected_outcomes(Finding("1", "1a", "L1+SP", "", error="rsend-no-receive")), set())
        # findings made before the field: by their title
        self.assertEqual(C.error_of(Finding("1", "1a", "L1+SP", "truncation error in some executions after ...")), "truncate")
        self.assertEqual(C.error_of(Finding("1", "1a", "L1+SP", "ready-mode send with no posted receive in ...")), "rsend-no-receive")
        self.assertEqual(C.error_of(Finding("1", "1a", "L1", "r <- s", ["type signature mismatch: ..."])), "type")

    def test_a_truncation_ends_the_run_inside_the_receive(self):
        """The receive that takes the longer message fails inside the call: it prints no
        'matched', and the run's trace leaves it pending where its rank stopped."""
        pins = ["STRETTO_PIN=0:0:1@0:5,0:1:2@0:5"]
        ch, other = ("recv", 0, 1), ("recv", 0, 0)
        applied = "[stretto-pin] rank 0: applied widx=1 src=2 (world 2) tag=5 id=0:5:x\n"
        # with the replay's trace: the changed receive pending at the end, the earlier one matched
        self.assertTrue(C.truncation_shown(ch, pins, "", {other, ch}, {other}, {ch}))
        self.assertFalse(C.truncation_shown(ch, pins, "", {other, ch}, set(), {ch}))          # the earlier one never matched
        self.assertFalse(C.truncation_shown(ch, pins, applied, {other, ch}, {other}, set()))   # the trace shows it did not stop there
        self.assertFalse(C.truncation_shown(ch, pins, "", {other, ch}, {other, ch}, {ch}))    # it matched: no truncation there
        # without a trace: the library's applied line, of the pin's identity
        self.assertTrue(C.truncation_shown(ch, pins, applied, {other, ch}, {other}, None))
        self.assertFalse(C.truncation_shown(ch, pins, applied.replace("id=0:5:x", "id=0:6:x"), {other, ch}, {other}, None))


class PinsApplied(unittest.TestCase):
    def test_every_pin_of_the_spec_must_be_reported(self):
        self.assertTrue(pins_applied("STRETTO_PIN=0:0:2", APPLIED))
        self.assertTrue(pins_applied("STRETTO_PIN=0:0:2,0:1:1:5", APPLIED))
        self.assertFalse(pins_applied("STRETTO_PIN=0:0:2,0:2:1", APPLIED))      # widx 2 never reached
        self.assertFalse(pins_applied("STRETTO_PIN=0:1:1", APPLIED.replace("widx=1", "widx=10")))
        self.assertFalse(pins_applied("STRETTO_PIN=0:0:2", ""))

    def test_probe_pins(self):
        self.assertTrue(pins_applied("STRETTO_PIN_PROBE=1:0:2", APPLIED))
        self.assertFalse(pins_applied("STRETTO_PIN_PROBE=1:1:2", APPLIED))


class Announcement(unittest.TestCase):
    """run_pinned without MPI: the launcher is stubbed, the run's status and output given."""

    def run_with(self, returncode, stderr, **kw):
        saved = C.need_preload, C.launcher, C.subprocess.run
        C.need_preload = lambda lib: None
        C.launcher = lambda mpi: ("mpirun", "openmpi")
        C.subprocess.run = lambda *a, **k: C.subprocess.CompletedProcess(a[0], returncode, "", stderr)
        try:
            return C.run_pinned(2, "prog", [], None, extra_env={"STRETTO_SEND_DELAY_MS": "0,1"}, **kw)
        finally:
            C.need_preload, C.launcher, C.subprocess.run = saved

    def test_a_run_without_the_announcement_is_a_harness_error(self):
        with self.assertRaises(C.HarnessError):
            self.run_with(0, "")
        with self.assertRaises(C.HarnessError):
            self.run_with(1, "")

    def test_a_failed_run_may_lack_it_when_the_caller_judges(self):
        # a program that fails before MPI_Init, where the library announces itself
        self.assertEqual(self.run_with(1, "", failed_unannounced=True).returncode, 1)
        self.assertEqual(self.run_with(124, "", failed_unannounced=True).returncode, 124)
        with self.assertRaises(C.HarnessError):      # a run that ends well must have loaded it
            self.run_with(0, "", failed_unannounced=True)
        self.assertEqual(self.run_with(0, "[stretto-pin] rank 0: loaded\n", failed_unannounced=True).returncode, 0)

    def test_output_that_is_not_utf8_is_read(self):
        # NPB MG's replays at 32 ranks wrote such bytes to stderr (RULE.md, amendment 41): the
        # run is judged on its output with them replaced, as run.py reads a plain run's
        with tempfile.TemporaryDirectory() as d:
            launcher = os.path.join(d, "mpirun")
            with open(launcher, "w") as fh:
                fh.write("#!/bin/sh\nprintf 'ok\\n'\nprintf '\\371\\377\\n[stretto-pin] rank 0: loaded\\n' >&2\n")
            os.chmod(launcher, 0o755)
            saved = C.need_preload, C.launcher
            C.need_preload = lambda lib: None
            C.launcher = lambda mpi: (launcher, "openmpi")
            try:
                r = C.run_pinned(2, "prog", [], None, extra_env={"STRETTO_SEND_DELAY_MS": "0,1"})
            finally:
                C.need_preload, C.launcher = saved
        self.assertEqual((r.returncode, r.stdout), (0, "ok\n"))
        self.assertEqual(r.stderr, "��\n[stretto-pin] rank 0: loaded\n")


class PinsMatched(unittest.TestCase):
    """'applied' is printed when the source argument is rewritten; only 'matched', printed when
    the pinned receive completes, shows that the forced match happened (an impossible forced
    match also hangs, with every pin applied)."""

    def test_applied_is_not_matched(self):
        self.assertFalse(pins_matched("STRETTO_PIN=0:0:2", APPLIED))
        matched = APPLIED + "[stretto-pin] rank 0: matched widx=0 src=2\n"
        self.assertTrue(pins_matched("STRETTO_PIN=0:0:2", matched))
        self.assertFalse(pins_matched("STRETTO_PIN=0:0:2,0:1:1", matched))      # widx 1 applied, never matched
        self.assertTrue(pins_matched("STRETTO_PIN_PROBE=1:0:2", APPLIED))        # a probe pin reports when it found its message

    def test_control_pins_the_observed_senders(self):
        t = T.Trace()
        T._build(t, {0: [{"op": "init", "np": 3},
                         {"op": "recv", "src": 0, "anysrc": 1, "tag": 1, "comm": 0, "count": 1, "tsize": 4, "msrc": 1, "mtag": 1, "mcount": 1, "widx": 0},
                         {"op": "recv", "src": 0, "anysrc": 1, "tag": 1, "comm": 0, "count": 1, "tsize": 4, "msrc": 2, "mtag": 1, "mcount": 1, "widx": 1},
                         {"op": "finalize"}],
                     1: [{"op": "init", "np": 3}, {"op": "send", "mode": "std", "dst": 0, "tag": 1, "comm": 0, "count": 1, "tsize": 4}, {"op": "finalize"}],
                     2: [{"op": "init", "np": 3}, {"op": "send", "mode": "std", "dst": 0, "tag": 1, "comm": 0, "count": 1, "tsize": 4}, {"op": "finalize"}]})
        self.assertEqual(control_pin(t, "STRETTO_PIN=0:0:2,0:1:1"), "STRETTO_PIN=0:0:1@0:1,0:1:2@0:1")   # with their identity
        self.assertIsNone(control_pin(t, "STRETTO_PIN=0:7:2"))                  # no such receive: nothing to pin


class HorizonPins(unittest.TestCase):
    """A replay forces the alternative's whole horizon: every wildcard receive and probe posted
    in it is pinned to the sender it took in the run, the changed one to the alternative's."""

    def trace(self):
        rec = lambda **kw: {"op": "recv", "src": 0, "anysrc": 1, "tag": 1, "comm": 0, "count": 1, "tsize": 4, "mtag": 1, "mcount": 1, **kw}
        send = {"op": "send", "mode": "std", "dst": 0, "tag": 1, "comm": 0, "count": 1, "tsize": 4}
        t = T.Trace()
        T._build(t, {0: [{"op": "init", "np": 4}, rec(msrc=1, widx=0), rec(msrc=2, widx=1), rec(msrc=3, widx=2), {"op": "finalize"}],
                     1: [{"op": "init", "np": 4}, send, {"op": "finalize"}],
                     2: [{"op": "init", "np": 4}, send, {"op": "finalize"}],
                     3: [{"op": "init", "np": 4}, send, {"op": "finalize"}]})
        return t

    def test_earlier_wildcards_pinned_to_their_observed_senders(self):
        t = self.trace()
        # the second wildcard receive takes rank 3's message instead of rank 2's
        f = Finding("1", "1f", "L1", "", recv=(0, 1), send=(3, 0))
        alt, ctl = horizon_pins(t, f)
        self.assertEqual(alt, ["STRETTO_PIN=0:0:1@0:1,0:1:3@0:1"])        # rank 0 is cut right after the changed receive
        self.assertEqual(bare(ctl), ["STRETTO_PIN=0:0:1,0:1:2"])
        self.assertTrue(pins_matched(alt[0], "[stretto-pin] rank 0: matched widx=0 src=1 id=0:1:x\n"
                                             "[stretto-pin] rank 0: matched widx=1 src=3 id=0:1:x\n"))
        self.assertFalse(pins_matched(alt[0], "[stretto-pin] rank 0: matched widx=1 src=3 id=0:1:x\n"))
        # a report from an operation of another identity is not the pin's, nor one without an identity
        self.assertFalse(pins_matched(alt[0], "[stretto-pin] rank 0: matched widx=0 src=1 id=0:7:x\n"
                                              "[stretto-pin] rank 0: matched widx=1 src=3 id=0:1:x\n"))
        self.assertFalse(pins_matched(alt[0], "[stretto-pin] rank 0: matched widx=0 src=1\n[stretto-pin] rank 0: matched widx=1 src=3\n"))
        self.assertTrue(pins_matched(bare(alt)[0], "[stretto-pin] rank 0: matched widx=0 src=1\n[stretto-pin] rank 0: matched widx=1 src=3\n"))

    def test_receive_left_without_a_message_is_not_pinned(self):
        """MBI's MessageRace_Gather_Send_Irecv_nok: rank 1 posts Irecv r(ANY, any tag), joins a
        gather, posts Irecv r'(from 0, any tag), then waits for r and r'. In the run r took rank
        2's message and r' rank 0's. The steal r <- rank 0 leaves r' without a message, so the
        alternative pins r only (pinning r' to rank 0 asks for a match the alternative
        excludes, and the replay could never show it), and only r, which completes inside the
        horizon, must show its match. The control pins both to what they took."""
        coll = {"op": "coll", "name": "gather", "comm": 0, "root": 0, "count": 1, "tsize": 4}
        send = {"op": "send", "mode": "std", "dst": 1, "tag": 0, "comm": 0, "count": 1, "tsize": 4}
        irecv = lambda **kw: {"op": "irecv", "src": 0, "tag": 0, "anytag": 1, "comm": 0, "count": 1, "tsize": 4, **kw}
        wait = lambda q, src: {"op": "wait", "kind": "wait", "reqs": [q], "done": [{"req": q, "msrc": src, "mtag": 0, "mcount": 1}]}
        init, fin = {"op": "init", "np": 4}, {"op": "finalize"}
        t = T.Trace()
        T._build(t, {0: [init, coll, send, fin], 2: [init, coll, send, fin], 3: [init, coll, fin],
                     1: [init, irecv(anysrc=1, req=3, widx=0), coll, irecv(req=4, widx=1), wait(3, 2), wait(4, 0), fin]})
        f = Finding("1", "1d", "L1+SP", "", recv=(1, 0), send=(0, 0))
        alt, ctl = horizon_pins(t, f)
        self.assertEqual(alt, ["STRETTO_PIN=1:0:0:0@0:-1"])                 # an ANY_TAG receive: tag -1
        self.assertEqual(bare(ctl), ["STRETTO_PIN=1:0:2:0,1:1:0:0"])
        req = required_matches(t, f)
        self.assertEqual(req, {("recv", 1, 0)})
        self.assertTrue(all_matched(alt, "[stretto-pin] rank 1: matched widx=0 src=0 id=0:-1:x\n", req))
        self.assertFalse(all_matched(alt, "[stretto-pin] rank 1: applied widx=0 id=0:-1:x\n", req))

    def test_flag_flip_is_pinned_in_its_horizon(self):
        """A probe-flip changes a failed Iprobe, which no probe pin names: the alternative takes
        the finding's flip pin, the control the recorded false, and the alternative must show
        the forced call returning true ("matched flip"), not only the pin applied."""
        from stretto.report import analyze
        t = mk({0: [failed_iprobe(1), recv(T.ANY, 1, 1, 1)], 1: [send(0, 1)]})
        (fl,) = analyze(t, with_sp=False).by_class("probe-flip")
        self.assertEqual(fl.pin, "STRETTO_PIN_FLIP=0:1:1@0:1:x:0")     # key 1: the poll follows init
        alt, ctl = horizon_pins(t, fl)
        self.assertEqual(alt, ["STRETTO_PIN_FLIP=0:1:1@0:1:x:0"])     # rank 0 is cut after the probe: its receive is outside
        self.assertEqual(ctl, ["STRETTO_PIN_FLIP=0:1:-1@0:1:x:0"])
        req = required_matches(t, fl)
        self.assertEqual(req, {("flip", 0, 1)})
        self.assertTrue(all_matched(alt, "[stretto-pin] rank 0: applied flip key=1 src=1 (world 1) tag=1 id=0:1:x\n"
                                         "[stretto-pin] rank 0: matched flip key=1 src=1 tag=1 id=0:1:x\n", req))
        # applied but never returned true: the flip did not happen
        self.assertFalse(all_matched(alt, "[stretto-pin] rank 0: applied flip key=1 src=1 (world 1) tag=1 id=0:1:x\n", req))
        self.assertFalse(all_matched(alt, "", req))
        self.assertFalse(all_matched(alt, "[stretto-pin] rank 0: matched flip key=1 src=1 tag=1 id=0:7:x\n", req))
        # a flip forced at another key is another poll's
        self.assertFalse(all_matched(alt, "[stretto-pin] rank 0: matched flip key=2 src=1 tag=1 id=0:1:x\n", req))
        # the control's flip is the recorded false
        self.assertTrue(all_matched(ctl, "[stretto-pin] rank 0: applied flip key=1 flag=0 id=0:1:x\n"))
        self.assertFalse(all_matched(ctl, ""))

    def test_receive_alternative_has_no_flip_pin(self):
        t = self.trace()
        f = Finding("1", "1f", "L1", "", recv=(0, 1), send=(3, 0))
        alt, ctl = horizon_pins(t, f)
        self.assertEqual(alt, ["STRETTO_PIN=0:0:1@0:1,0:1:3@0:1"])
        self.assertEqual(bare(ctl), ["STRETTO_PIN=0:0:1,0:1:2"])
        self.assertEqual(required_matches(t, f), {("recv", 0, 0), ("recv", 0, 1)})



class RejectedAlternatives(unittest.TestCase):
    """experiments/e8_hb.py replays alternatives the check rejects, to test the rejection, and
    must not count a pinned run that is no run of the program. The paper's counterexample
    (test_hb.stolen_after_later_receive): rank 0 posts Irecv r(ANY), Recv r3(ANY) takes rank
    3's message, rank 0 sends x to rank 2, waits for r (rank 1's message); rank 2 then sends sC.
    The steal r <- sC is rejected: r is matched before r3 completes, sC follows r3."""

    def test_pins_over_the_closure(self):
        t = stolen_after_later_receive()
        f = Finding("1", "1f", "L1", "", recv=(0, 0), send=(2, 0))
        self.assertIsNone(horizon_pins(t, f))
        alt, ctl = horizon_pins(t, f, infeasible_ok=True)
        self.assertEqual(bare(alt), ["STRETTO_PIN=0:0:2,0:1:3"])
        self.assertEqual(bare(ctl), ["STRETTO_PIN=0:0:1,0:1:3"])
        self.assertEqual(changed_pin(t, f), ("recv", 0, 0))
        self.assertIn(("recv", 0, 0), required_matches(t, f, infeasible_ok=True))

    def test_a_swap_pins_both_receives(self):
        """Two pending Irecv(ANY) completed by one Waitall: r2 <- s1 is a swap (r1 takes s2)."""
        t = mk({0: [irecv(T.ANY, 0, 10, widx=0), irecv(T.ANY, 0, 11, widx=1), wait((10, 1, 0), (11, 2, 0), kind="waitall")],
                1: [send(0, 0)], 2: [send(0, 0)]})
        a = next(a for a in candidates_full(t)[0] if a.recv == (0, 1) and a.send == (1, 0) and a.kind == "swap")
        f = Finding("1", "1f", "L1", "", recv=a.recv, send=a.send)
        alt, ctl = horizon_pins(t, f, M=a.M, changed=a.changed)
        self.assertEqual(bare(alt), ["STRETTO_PIN=0:0:2,0:1:1"])
        self.assertEqual(bare(ctl), ["STRETTO_PIN=0:0:1,0:1:2"])

    def test_a_pinned_run_that_no_run_of_the_program_is(self):
        """With r pinned to rank 2, r3 can take rank 3's message while r is pending, and the
        replay matches every pin. Its own trace keeps r's original envelope and has a cycle;
        the recorded run has none."""
        replay = mk({
            0: [irecv(T.ANY, 0, 10, widx=0), recv(T.ANY, 0, 3, 0, widx=1), send(2, 5), wait((10, 2, 0))],
            1: [send(0, 0)],
            2: [recv(0, 5, 0, 5), send(0, 0)],
            3: [send(0, 0)],
        })
        self.assertEqual(replay.observed[(0, 0)], (2, 0))
        self.assertIsNotNone(unpinned_violation(replay))
        self.assertIsNotNone(unpinned_violation(replay, finished=False))
        self.assertIsNone(unpinned_violation(stolen_after_later_receive()))

    def test_a_pinned_run_of_the_program(self):
        """test_hb.reply_to_pending_receive with r <- s1 forced: a run of the program."""
        replay = mk({
            0: [irecv(T.ANY, 0, 10, widx=0), send(1, 5), wait((10, 1, 0)), recv(T.ANY, 0, 2, 0, widx=1)],
            1: [recv(0, 5, 0, 5), send(0, 0)],
            2: [send(0, 0)],
        })
        self.assertIsNone(unpinned_violation(replay))
        self.assertIsNone(unpinned_violation(reply_to_pending_receive()))

    def test_a_pending_receive_may_have_matched_unseen(self):
        """An Irecv(ANY) that never completed while a later Recv(ANY) took rank 2's message: the
        Irecv may have taken rank 1's message without its wait returning, whether the run
        finished or not. Pinned to rank 1 it may have; pinned to rank 2 it had nothing left to
        take, and the Recv overtook it."""
        cut = mk({0: [irecv(T.ANY, 0, 10, widx=0), recv(T.ANY, 0, 2, 0, widx=1)], 1: [send(0, 0)], 2: [send(0, 0)]})
        self.assertIsNone(unpinned_violation(cut))
        self.assertIsNone(unpinned_violation(cut, finished=False))
        self.assertIsNone(unpinned_violation(cut, pins="STRETTO_PIN=0:0:1"))
        self.assertIn("receiver order", unpinned_violation(cut, pins="STRETTO_PIN=0:0:2"))
        self.assertIn("receiver order", unpinned_violation(cut, finished=False, pins=["STRETTO_PIN=0:0:2"]))


def unfinished(raw, done=()):
    """A trace whose ranks not in done end without MPI_Finalize (a hung or killed run)."""
    t = T.Trace()
    T._build(t, {r: [{"op": "init", "np": len(raw)}] + recs + ([{"op": "finalize"}] if r in done else [])
                 for r, recs in raw.items()})
    return t


def begin(call, src=None, tag=None, widx=None, **kw):
    """The record of a call a rank was still in when the run ended (the tracer's begin record)."""
    d = {"op": "begin", "call": call, "comm": 0, **kw}
    if src is not None:
        d.update(src=0 if src == T.ANY else src, tag=0 if tag == T.ANY else tag, count=1, tsize=4)
        if src == T.ANY:
            d["anysrc"] = 1
        if tag == T.ANY:
            d["anytag"] = 1
    if widx is not None:
        d["widx"] = widx
    return d


def wild_irecv(src, tag, req, widx):
    d = {"op": "irecv", "src": 0 if src == T.ANY else src, "tag": 0 if tag == T.ANY else tag, "comm": 0, "count": 1, "tsize": 4,
         "req": req, "widx": widx}
    if src == T.ANY:
        d["anysrc"] = 1
    if tag == T.ANY:
        d["anytag"] = 1
    return d


class HungReplays(unittest.TestCase):
    """A replay of a predicted hang ends in a timeout. Its trace is judged up to where it
    stopped, and its end too: a receive or probe still waiting there that, without its pin,
    takes a message nobody took would have taken it in the program, and the hang is the pin's."""

    def test_a_pinned_receive_waits_beside_a_message_it_takes_unpinned(self):
        t = unfinished({0: [begin("recv", T.ANY, 0, widx=0)], 1: [send(0, 0)], 2: []}, done=(1, 2))
        why = unpinned_violation(t, finished=False, hung=True, pins="STRETTO_PIN=0:0:2")
        self.assertIn("end of the run", why)
        self.assertIn("pinned to rank 2", why)
        # unpinned, the replay itself should have matched them: no reading explains its end
        self.assertTrue(unpinned_violation(t, finished=False, hung=True).startswith("undetermined"))
        # a run that failed is judged up to where it stopped, not at its end
        self.assertIsNone(unpinned_violation(t, finished=False, pins="STRETTO_PIN=0:0:2"))

    def test_a_hang_of_the_program(self):
        """MBI's MessageRace_Gather_Send_Irecv_nok, its steal replayed: Irecv r(ANY, any tag)
        pinned to rank 0 takes rank 0's message, and the Irecv from rank 0 that follows waits
        forever; rank 2's message is left, which only r would take, and r has completed."""
        t = unfinished({1: [wild_irecv(T.ANY, T.ANY, 3, 0), wild_irecv(0, T.ANY, 4, 1), wait((3, 0, 0)),
                            begin("wait", kind="wait", reqs=[4])],
                        0: [send(1, 0)], 2: [send(1, 0)]}, done=(0, 2))
        self.assertIsNone(unpinned_violation(t, finished=False, hung=True, pins="STRETTO_PIN=1:0:0:0"))

    def test_a_pending_receive_read_both_ways(self):
        """Rank 0 posts Irecv r(ANY, tag 0), receives from rank 1, then waits for rank 2, which
        never sends. Pinned to rank 1, r took rank 1's first message unseen and the Recv its
        second (the reading that leaves r unmatched contradicts the replay: r would have taken
        the second); pinned to rank 2, r took nothing and the Recv overtook it."""
        t = unfinished({0: [wild_irecv(T.ANY, 0, 10, 0), recv(1, 0, 1, 0), begin("recv", 2, 0)],
                        1: [send(0, 0), send(0, 0)], 2: []}, done=(1, 2))
        self.assertIsNone(unpinned_violation(t, finished=False, hung=True, pins="STRETTO_PIN=0:0:1"))
        self.assertIn("receiver order", unpinned_violation(t, finished=False, hung=True, pins="STRETTO_PIN=0:0:2"))

    def test_a_pinned_probe_waits_beside_a_message(self):
        t = unfinished({0: [begin("probe", T.ANY, 0, kind="probe")], 1: [send(0, 0)], 2: []}, done=(1, 2))
        why = unpinned_violation(t, finished=False, hung=True, pins="STRETTO_PIN_PROBE=0:0:2")
        self.assertIn("end of the run", why)
        self.assertIn("probe(0, 0)", why)
        self.assertTrue(unpinned_violation(t, finished=False, hung=True).startswith("undetermined"))

    def test_too_many_readings(self):
        t = unfinished({0: [wild_irecv(T.ANY, 0, 10 + i, i) for i in range(4)], 1: [send(0, 0) for _ in range(4)],
                        2: [send(0, 0) for _ in range(4)]}, done=(1, 2))
        self.assertTrue(unpinned_violation(t, finished=False, hung=True, limit=8).startswith("undetermined"))
        self.assertIsNone(unpinned_violation(t, finished=False, hung=True))

    def test_judged_from_the_replay_directory(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(judge_replay(d, "TIMEOUT")[0], "unknown")
            for rank, recs in {0: [{"op": "init", "np": 3}, begin("recv", T.ANY, 0, widx=0)],
                               1: [{"op": "init", "np": 3}, send(0, 0), {"op": "finalize"}],
                               2: [{"op": "init", "np": 3}, {"op": "finalize"}]}.items():
                with open(os.path.join(d, f"rank-{rank}.jsonl"), "w") as fh:
                    fh.write("".join(json.dumps(r) + "\n" for r in recs))
            valid, why = judge_replay(d, "TIMEOUT", ["STRETTO_PIN=0:0:2"])
            self.assertEqual(valid, "False")
            self.assertIn("end of the run", why)
            self.assertEqual(judge_replay(d, "APP-ERROR:1", ["STRETTO_PIN=0:0:2"]), ("True", ""))


class TraceMatches(unittest.TestCase):
    """A replay's own trace says which pins it took; mpirun can cut the report lines apart."""

    def test_pins_taken_in_the_replays_trace(self):
        probe = {"op": "probe", "kind": "probe", "src": 0, "anysrc": 1, "tag": 3, "comm": 0, "flag": 1, "msrc": 1, "mtag": 3, "pidx": 0}
        t = mk({0: [recv(T.ANY, 0, 2, 0, widx=0), recv(T.ANY, T.ANY, 1, 5, widx=1), probe, recv(1, 3, 1, 3)],
                1: [send(0, 5), send(0, 3)], 2: [send(0, 0)]})
        pins = ["STRETTO_PIN=0:0:2,0:1:1:5", "STRETTO_PIN_PROBE=0:0:1"]
        self.assertEqual(trace_matches(t, pins), {("recv", 0, 0), ("recv", 0, 1), ("probe", 0, 0)})
        self.assertEqual(trace_matches(t, ["STRETTO_PIN=0:0:1,0:1:1:7", "STRETTO_PIN_PROBE=0:0:2"]), set())
        self.assertFalse(all_matched(pins, ""))
        self.assertTrue(all_matched(pins, "", None, trace_matches(t, pins)))
        self.assertTrue(all_matched(pins, "", {("recv", 0, 1)}, {("recv", 0, 1)}))

    def test_judge_replay_hands_the_taken_pins_back(self):
        with tempfile.TemporaryDirectory() as d:
            for rank, recs in {0: [recv(T.ANY, 0, 1, 0, widx=0)], 1: [send(0, 0)]}.items():
                with open(os.path.join(d, f"rank-{rank}.jsonl"), "w") as fh:
                    fh.write("".join(json.dumps(r) + "\n" for r in [{"op": "init", "np": 2}] + recs + [{"op": "finalize"}]))
            seen = set()
            self.assertEqual(judge_replay(d, "FINISHED", "STRETTO_PIN=0:0:1", seen), ("True", ""))
            self.assertEqual(seen, {("recv", 0, 0)})

    def test_a_trace_over_the_limit_is_not_read(self):
        """A replay that hung in a polling loop can write gigabytes: over the limit its trace is
        not loaded, the verdict is unknown, no pin counts as taken from it, and the pins are
        judged from the pin log alone."""
        with tempfile.TemporaryDirectory() as d:
            for rank, recs in {0: [recv(T.ANY, 0, 1, 0, widx=0)], 1: [send(0, 0)]}.items():
                with open(os.path.join(d, f"rank-{rank}.jsonl"), "w") as fh:
                    fh.write("".join(json.dumps(r) + "\n" for r in [{"op": "init", "np": 2}] + recs + [{"op": "finalize"}]))
            size = sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d))
            old = C.MAX_JUDGED_TRACE_BYTES
            try:
                C.MAX_JUDGED_TRACE_BYTES = size - 1
                seen, ended = set(), set()
                valid, why = judge_replay(d, "TIMEOUT", "STRETTO_PIN=0:0:1", seen, [], ended)
                self.assertEqual(valid, "unknown")
                self.assertTrue(why.startswith("trace not judged"), why)
                self.assertEqual((seen, ended), (set(), set()))
                self.assertFalse(all_matched(["STRETTO_PIN=0:0:1"], "", None, seen))
                self.assertTrue(all_matched(["STRETTO_PIN=0:0:1"], "[stretto-pin] rank 0: matched widx=0 src=1\n", None, seen))
                C.MAX_JUDGED_TRACE_BYTES = size
                self.assertEqual(judge_replay(d, "FINISHED", "STRETTO_PIN=0:0:1", seen), ("True", ""))
            finally:
                C.MAX_JUDGED_TRACE_BYTES = old

    def test_the_per_rank_report_files_count_over_the_limit(self):
        """The replay library writes its report lines to pin-<rank>.log in the trace directory
        as well (replay/pin.c, pin_say): a pin they show taken counts when the trace is too large
        to read, as on 28 of 30 Nekbone replays of the rerun of 5 Dec 2026, whose merged stderr
        had lines cut apart. A line of the file that names another identity counts for nothing."""
        with tempfile.TemporaryDirectory() as d:
            for rank, recs in {0: [recv(T.ANY, 0, 1, 0, widx=0)], 1: [send(0, 0)]}.items():
                with open(os.path.join(d, f"rank-{rank}.jsonl"), "w") as fh:
                    fh.write("".join(json.dumps(r) + "\n" for r in [{"op": "init", "np": 2}] + recs + [{"op": "finalize"}]))
            with open(os.path.join(d, "pin-0.log"), "w") as fh:
                fh.write("[stretto-pin] rank 0: applied widx=0 src=1 (world 1) tag=0 id=0:0:10\n"
                         "[stretto-pin] rank 0: matched widx=0 src=1 id=0:0:10\n")
            old = C.MAX_JUDGED_TRACE_BYTES
            try:
                C.MAX_JUDGED_TRACE_BYTES = 1
                for pin, taken in (("STRETTO_PIN=0:0:1", True), ("STRETTO_PIN=0:0:1@0:0:10", True), ("STRETTO_PIN=0:0:1@0:0:20", False)):
                    seen = set()
                    valid, why = judge_replay(d, "FINISHED", pin, seen)
                    self.assertEqual(valid, "unknown")
                    self.assertTrue(why.startswith("trace not judged"), why)
                    self.assertEqual(all_matched([pin], "", None, seen), taken, pin)
            finally:
                C.MAX_JUDGED_TRACE_BYTES = old

    def test_a_report_line_cut_apart(self):
        """The launcher merged two ranks' report lines into one, the first cut short: the cut one
        has no identity and counts for nothing; the second is read whole (it was lost before
        5 Dec 2026, when a line's tail ran on to the end of the merged line)."""
        err = ("[stretto-pin] rank 4: matched widx=111 src=6 id=2:479[stretto-pin] rank 7: matched widx=27 src=6 id=2:0:638ce\n"
               "8:638ce\n")
        pins = ["STRETTO_PIN=4:111:6@2:4798:638ce,7:27:6@2:0:638ce"]
        self.assertEqual(C._reported(err, pins), {("recv", 7, 27)})


def on_a_dup(tag=7, site_offset=0x1234):
    """Rank 0 receives with ANY_SOURCE and tag on a duplicate of MPI_COMM_WORLD (its local id 2),
    from a call site at site_offset in /x/main; rank 1 sends it."""
    world = lambda r: {"op": "comm", "name": "world", "parent": 0, "id": 0, "ranks": [0, 1], "gord": 0}
    self_ = lambda r: {"op": "comm", "name": "self", "parent": 0, "id": 1, "ranks": [r], "gord": 0}
    dup = {"op": "comm", "name": "dup", "parent": 0, "id": 2, "ranks": [0, 1], "gord": 1}
    t = T.Trace()
    T._build(t, {0: [{"op": "init", "np": 2}, world(0), self_(0), dup,
                     {"op": "site", "id": 0, "obj": "/x/main", "addr": 4096 + site_offset, "base": 4096},
                     {"op": "recv", "src": 0, "anysrc": 1, "tag": tag, "comm": 2, "count": 1, "tsize": 4, "msrc": 1, "mtag": tag,
                      "mcount": 1, "widx": 0, "site": 0},
                     {"op": "finalize"}],
                 1: [{"op": "init", "np": 2}, world(1), self_(1), dup,
                     {"op": "send", "mode": "std", "dst": 0, "tag": tag, "comm": 2, "count": 1, "tsize": 4}, {"op": "finalize"}]})
    return t


def found_iprobe(tag, msrc, pidx):
    """An Iprobe(ANY_SOURCE, tag) record that found msrc's message, the pidx-th wildcard probe
    of its rank to find one."""
    return {"op": "probe", "kind": "iprobe", "src": 0, "anysrc": 1, "tag": tag, "comm": 0, "flag": 1,
            "msrc": msrc, "mtag": tag, "mbytes": 4, "pidx": pidx}


def two_tag_drains(order=(21, 21, 22)):
    """Rank 0 drains tags 21 (rank 1's) and 22 (rank 2's) through Iprobe(ANY_SOURCE), finding
    them in the given order, then fails a tag-22 poll and receives rank 2's last message."""
    src = {21: 1, 22: 2}
    r0 = []
    for k, tag in enumerate(order):
        r0 += [found_iprobe(tag, src[tag], k), recv(src[tag], tag, src[tag], tag)]
    r0 += [failed_iprobe(22), recv(2, 22, 2, 22)]
    n21, n22 = order.count(21), order.count(22)
    return mk({0: r0, 1: [send(0, 21)] * n21, 2: [send(0, 22)] * (n22 + 1)})


class EnvelopePins(unittest.TestCase):
    """A probe pin names its probe by the ordinal of its envelope (communicator and tag
    argument) among the wildcard probes that found a message, the fourth field of its
    identity; the rank's ordinal (pidx) only labels it. Two drain loops of other tags at one
    call site find their messages in another order in a replay (VTK's particle tracker, tags
    622 and 624), which moves pidx and not the envelope's ordinal (replay/pin.h)."""

    def test_the_token_carries_the_envelope_ordinal(self):
        t = two_tag_drains()
        q = {p.pidx: p for p in t.probes.values() if p.pidx is not None}
        self.assertEqual([C.envelope_ordinal(t, q[i]) for i in range(3)], [0, 1, 0])
        self.assertEqual(C.pin_token(t, q[1], 1), "0:1:1@0:21:x:1")
        self.assertEqual(C.pin_token(t, q[2], 2), "0:2:2@0:22:x:0")
        self.assertEqual(C.with_identity(t, ["STRETTO_PIN_PROBE=0:2:2"]), ["STRETTO_PIN_PROBE=0:2:2@0:22:x:0"])
        (k,) = C.pin_tokens("STRETTO_PIN_PROBE=0:2:2@0:22:x:0")
        self.assertEqual((k.ident, k.n), ((0, 22, None), 0))
        self.assertEqual(C.control_pin(t, "STRETTO_PIN_PROBE=0:1:-1@0:21:x:1"), "STRETTO_PIN_PROBE=0:1:1@0:21:x:1")

    def test_the_unflip_and_the_flip_name_their_envelope(self):
        t = two_tag_drains()
        rep = analyze(t, with_sp=False)
        unflips = {t.probes[f.probe].pidx: f.pin for f in rep.by_class("probe-unflip")}
        self.assertEqual(unflips[2], "STRETTO_PIN_PROBE=0:2:-1@0:22:x:0")
        (fl,) = rep.by_class("probe-flip")
        # one tag-22 probe found a message before the failed poll, three wildcard probes in all
        self.assertTrue(fl.pin.endswith("@0:22:x:1"), fl.pin)

    def test_a_replay_that_finds_the_other_tag_first(self):
        """In the replay's own trace the tag-22 message comes first: the pin of the trace's
        tag-22 probe (pidx 2) falls on the replay's pidx 0, the probe of its envelope; without
        the envelope's ordinal it falls on a tag-21 probe and is misapplied."""
        replay = two_tag_drains((22, 21, 21))
        pin = "STRETTO_PIN_PROBE=0:2:2@0:22:x:0"
        self.assertEqual(trace_matches(replay, pin), {("probe", 0, 2)})
        self.assertEqual(C.trace_misapplied(replay, pin), [])
        old = "STRETTO_PIN_PROBE=0:2:2@0:22"
        self.assertEqual(trace_matches(replay, old), set())
        self.assertTrue(C.trace_misapplied(replay, old))
        # the library's lines name the pin by its pidx, wherever the probe was in the run
        self.assertTrue(all_matched([pin], "[stretto-pin] rank 0: applied probe pidx=2 src=2 tag=22 id=0:22:x\n"))


class FlipHorizons(unittest.TestCase):
    """horizon_pins replays the flips without a message like any alternative (since 29 Oct
    2026): an unflip forces its probe false and pins the horizon's other probes, a test flip
    forces its test true; each control pins the recorded result."""

    def test_an_unflip_is_pinned_in_its_horizon(self):
        t = two_tag_drains()
        rep = analyze(t, with_sp=False)
        (u,) = [f for f in rep.by_class("probe-unflip") if t.probes[f.probe].pidx == 1]
        alt, ctl = horizon_pins(t, u)
        self.assertEqual(alt, ["STRETTO_PIN_PROBE=0:0:1@0:21:x:0,0:1:-1@0:21:x:1"])
        self.assertEqual(ctl, ["STRETTO_PIN_PROBE=0:0:1@0:21:x:0,0:1:1@0:21:x:1"])
        req = required_matches(t, u)
        self.assertEqual(req, {("probe", 0, 0), ("probe", 0, 1)})
        self.assertTrue(all_matched(alt, "[stretto-pin] rank 0: applied probe pidx=0 src=1 tag=21 id=0:21:x\n"
                                         "[stretto-pin] rank 0: applied unflip pidx=1 id=0:21:x\n", req))
        self.assertFalse(all_matched(alt, "[stretto-pin] rank 0: applied probe pidx=0 src=1 tag=21 id=0:21:x\n", req))
        self.assertTrue(all_matched(ctl, "[stretto-pin] rank 0: applied probe pidx=0 src=1 tag=21 id=0:21:x\n"
                                         "[stretto-pin] rank 0: applied probe pidx=1 src=1 tag=21 id=0:21:x\n"))

    def test_a_test_flip_is_pinned_in_its_horizon(self):
        t = mk({0: [TC.irecv(T.ANY, 5, 0), {"op": "wait", "kind": "test", "flag": 0, "reqs": [0], "done": []},
                    wait((0, 1, 5))], 1: [send(0, 5)]})
        (f,) = analyze(t, with_sp=False).by_class("test-flip")
        key = t.poll_key[(0, 2)]
        self.assertEqual(f.pin, f"STRETTO_PIN_FLIP=0:{key}:-2@x:x:x:0")
        alt, ctl = horizon_pins(t, f)
        self.assertEqual(alt, [f.pin])
        self.assertEqual(ctl, [f"STRETTO_PIN_FLIP=0:{key}:-1@x:x:x:0"])
        self.assertEqual(required_matches(t, f), {("flip", 0, key)})


class PinIdentity(unittest.TestCase):
    """A pin names an operation by its ordinal over every communicator, tag and call site; it
    carries the traced operation's identity, and a report or a trace record of another
    operation at that ordinal does not count as the pin taken (replay/pin.h)."""

    def test_the_token_carries_communicator_tag_and_site(self):
        t = on_a_dup()
        r = t.recvs[(0, 0)]
        self.assertEqual(C.identity(t, r), (2, 7, 0x1234))
        self.assertEqual(C.pin_token(t, r, 1), "0:0:1@2:7:1234")
        self.assertEqual(C.with_identity(t, ["STRETTO_PIN=0:0:1"]), ["STRETTO_PIN=0:0:1@2:7:1234"])
        self.assertEqual(C.with_identity(t, ["STRETTO_PIN=0:0:1@x:7"]), ["STRETTO_PIN=0:0:1@x:7"])

    def test_both_formats_parse(self):
        toks = C.pin_tokens(["STRETTO_PIN=0:0:1,1:3:2:5@2:-1:ff", "STRETTO_PIN_PROBE=2:4:0@x:9"])
        self.assertEqual([(k.kind, k.rank, k.idx, k.src, k.tag, k.ident) for k in toks],
                         [("recv", 0, 0, 1, None, None), ("recv", 1, 3, 2, 5, (2, -1, 255)), ("probe", 2, 4, 0, None, (None, 9, None))])
        self.assertEqual(parse_pins("STRETTO_PIN=1:3:2:5@2:-1:ff"), ({(1, 3): (2, 5)}, {}))
        self.assertEqual(strip_identity("STRETTO_PIN=0:0:1@2:7:1234,0:1:1@2:7"), "STRETTO_PIN=0:0:1,0:1:1")

    def test_a_report_counts_only_from_the_pinned_operation(self):
        pin = "STRETTO_PIN=0:0:1@2:7:1234"
        self.assertTrue(pins_matched(pin, "[stretto-pin] rank 0: matched widx=0 src=1 id=2:7:1234\n"))
        self.assertFalse(pins_matched(pin, "[stretto-pin] rank 0: matched widx=0 src=1 id=0:7:1234\n"))   # another communicator
        self.assertFalse(pins_matched(pin, "[stretto-pin] rank 0: matched widx=0 src=1 id=2:8:1234\n"))   # another tag
        self.assertFalse(pins_matched(pin, "[stretto-pin] rank 0: matched widx=0 src=1 id=2:7:99\n"))     # another call site
        self.assertFalse(pins_matched(pin, "[stretto-pin] rank 0: matched widx=0 src=1\n"))               # an old library's line
        self.assertTrue(pins_matched("STRETTO_PIN=0:0:1@x:7", "[stretto-pin] rank 0: matched widx=0 src=1 id=5:7:99\n"))
        self.assertTrue(pins_matched("STRETTO_PIN=0:0:1", "[stretto-pin] rank 0: matched widx=0 src=1 id=5:3:99\n"))
        self.assertTrue(pins_applied(pin, "[stretto-pin] rank 0: applied widx=0 src=1 (world 1) tag=7 id=2:7:1234\n"))
        self.assertFalse(pins_applied(pin, "[stretto-pin] rank 0: applied widx=0 src=1 (world 1) tag=7 id=2:7:1235\n"))
        probe = "STRETTO_PIN_PROBE=1:0:2@0:-1:40"
        self.assertTrue(pins_matched(probe, "[stretto-pin] rank 1: applied probe pidx=0 src=2 tag=3 id=0:-1:40\n"))
        self.assertFalse(pins_matched(probe, "[stretto-pin] rank 1: applied probe pidx=0 src=2 tag=3 id=0:3:40\n"))

    def test_the_replays_trace_must_show_the_pinned_operation(self):
        replay = on_a_dup()
        self.assertEqual(trace_matches(replay, ["STRETTO_PIN=0:0:1@2:7:1234"]), {("recv", 0, 0)})
        self.assertEqual(C.trace_misapplied(replay, ["STRETTO_PIN=0:0:1@2:7:1234"]), [])
        # the trace recorded a receive with tag 8 there: the replay diverged before the pin
        self.assertEqual(trace_matches(replay, ["STRETTO_PIN=0:0:1@2:8:1234"]), set())
        why = C.trace_misapplied(replay, ["STRETTO_PIN=0:0:1@2:8:1234"])
        self.assertEqual(len(why), 1)
        self.assertIn("id=2:7:1234", why[0])
        moved = on_a_dup(site_offset=0x2000)
        self.assertEqual(trace_matches(moved, ["STRETTO_PIN=0:0:1@2:7:1234"]), set())
        self.assertEqual(trace_matches(moved, ["STRETTO_PIN=0:0:1"]), {("recv", 0, 0)})     # an old pin is not checked

    def test_a_misapplied_pin_is_reported(self):
        line = ("[stretto-pin] rank 0: pin widx=3 misapplied: the run's operation has id=0:5:1a0, the trace's id=2:7:1234\n"
                "[stretto-pin] rank 1: probe pin pidx=0 misapplied: the run's operation has id=0:5:1a0, the trace's id=0:-1:x\n")
        self.assertEqual(len(C.pins_misapplied(line)), 2)

        class Run:
            stderr = ""
        self.assertEqual(C.misapplied_pins(Run(), "TIMEOUT"), [])
        self.assertEqual(len(C.misapplied_pins(Run(), f"APP-ERROR:{C.PIN_MISAPPLIED}")), 1)   # the line lost, the exit code kept


class Launcher(unittest.TestCase):
    """confirm launches a program with the launcher of the MPI it was built with."""

    def fake(self, d, name, version):
        path = os.path.join(d, name)
        with open(path, "w") as fh:
            fh.write(f"#!/bin/sh\necho '{version}'\n")
        os.chmod(path, 0o755)
        return path

    def test_the_launcher_follows_the_mpi(self):
        saved = {k: os.environ.pop(k, None) for k in ("STRETTO_MPIRUN", "STRETTO_MPIRUN_MPICH", "STRETTO_MPIRUN_OPENMPI")}
        try:
            with tempfile.TemporaryDirectory() as d:
                hydra = self.fake(d, "mpiexec.hydra", "HYDRA build details:\n    Version: 4.2.0")
                orte = self.fake(d, "mpirun", "mpirun (Open MPI) 4.1.6")
                os.environ["STRETTO_MPIRUN_MPICH"] = hydra
                os.environ["STRETTO_MPIRUN_OPENMPI"] = orte
                self.assertEqual(C.launcher("mpich"), (hydra, "hydra"))
                self.assertEqual(C.launcher("openmpi"), (orte, "openmpi"))
                self.assertEqual(C.launcher_env("hydra", "STRETTO_PIN", "0:0:1@0:5"), ["-genv", "STRETTO_PIN", "0:0:1@0:5"])
                self.assertEqual(C.launcher_env("openmpi", "STRETTO_PIN", "0:0:1@0:5"), ["-x", "STRETTO_PIN=0:0:1@0:5"])
                os.environ["STRETTO_MPIRUN_MPICH"] = os.path.join(d, "missing")
                with self.assertRaises(C.HarnessError):
                    C.launcher("mpich")
            del os.environ["STRETTO_MPIRUN_MPICH"], os.environ["STRETTO_MPIRUN_OPENMPI"]
            self.assertEqual(C.DEFAULT_LAUNCHERS["mpich"], "/usr/bin/mpirun.openmpi")   # Ubuntu's MPICH speaks PMIx
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v


class Verdicts(unittest.TestCase):
    def test_strict_verdict(self):
        self.assertEqual(strict_verdict("confirmed", "True"), "confirmed")
        self.assertEqual(strict_verdict("confirmed", "False"), "pins only")
        self.assertEqual(strict_verdict("confirmed", "unknown"), "undetermined")
        self.assertEqual(strict_verdict("confirmed", ""), "undetermined")
        self.assertEqual(strict_verdict("inconclusive", "False"), "inconclusive")
        self.assertEqual(strict_verdict("n/a", ""), "n/a")

    def test_parse_pins(self):
        self.assertEqual(parse_pins(["STRETTO_PIN=0:1:2,1:0:3:7", "STRETTO_PIN_PROBE=2:4:0"]),
                         ({(0, 1): (2, None), (1, 0): (3, 7)}, {(2, 4): (0, None)}))
        self.assertEqual(parse_pins("STRETTO_PIN=0:0:1"), ({(0, 0): (1, None)}, {}))
        self.assertEqual(parse_pins(None), ({}, {}))


class SampleRows(unittest.TestCase):
    """experiments/replay_sample.py --from-csv replays the alternatives an earlier sample names."""

    def test_findings_of_sample_rows(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "experiments"))
        from replay_sample import finding_of
        f = finding_of("iprobe(5, 501) src=ANY tag=2000 could observe send(6, 580)->5 tag=2000 40B instead of send(1, 573)->5 tag=2000 144B",
                       "probe-alt", "STRETTO_PIN_PROBE=5:62:6")
        self.assertEqual((f.probe, f.send, f.recv, f.level, f.pin), ((5, 501), (6, 580), None, "L1", "STRETTO_PIN_PROBE=5:62:6"))
        f = finding_of("recv(4, 4344) src=ANY tag=9172 cap=28576B <- send(6, 2896)->4 tag=9172 28576B (observed send(5, 1448)->4 "
                       "tag=9172 28576B); recv(4, 4345) src=ANY tag=9172 cap=28", "1f")
        self.assertEqual((f.recv, f.send, f.probe, f.cls), ((4, 4344), (6, 2896), None, "1f"))
        self.assertIsNone(finding_of("deadlock in some executions after recv(0, 0)"))


class PinFile(unittest.TestCase):
    """A spec longer than one environment string may be (128 KiB on Linux) reaches the ranks
    as NAME=@file; the replay library reads the file."""

    def test_short_specs_stay_inline(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(pin_assignment("STRETTO_PIN=0:0:2", d), "STRETTO_PIN=0:0:2")
            self.assertEqual(os.listdir(d), [])

    def test_long_specs_go_through_a_file(self):
        spec = ",".join(f"{i % 8}:{i // 8}:{(i + 1) % 8}" for i in range(40000))
        self.assertGreater(len(spec), PIN_INLINE_MAX)
        with tempfile.TemporaryDirectory() as d:
            a = pin_assignment("STRETTO_PIN_PROBE=" + spec, d)
            name, _, value = a.partition("=")
            self.assertEqual(name, "STRETTO_PIN_PROBE")
            self.assertTrue(value.startswith("@" + d))
            with open(value[1:]) as fh:
                self.assertEqual(fh.read(), spec)

    def test_many_reported_pins(self):
        n = 20000
        pin = "STRETTO_PIN=" + ",".join(f"0:{i}:1" for i in range(n))
        out = "".join(f"[stretto-pin] rank 0: matched widx={i} src=1\n" for i in range(n))
        self.assertTrue(pins_matched(pin, out))
        self.assertFalse(pins_matched(pin + ",0:20000:1", out))
        self.assertTrue(all_matched([pin], out, {("recv", 0, i) for i in range(0, n, 7)}))



GOLDEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden")


class ChainPins(unittest.TestCase):
    """Several threads (docs/threads.md, section 11): a receive is pinned by its chain and its
    ordinal there, carries the message it must take and its happens-before, and the alternative's
    physical order is forced by order gates; the control gates the same pairs in the run's
    order. The goldens of the thread idioms, as the tracer wrote them."""

    def load(self, name):
        d = os.path.join(GOLDEN, "openmpi", name)
        if not os.path.isdir(d):
            self.skipTest(f"no golden {d}")
        t = T.load(d)
        return t, analyze(t, with_sp=False)

    def test_a_concurrent_swap_is_gated_against_the_runs_order(self):
        t, rep = self.load("15_threads_two_receivers")
        f = next(f for f in rep.findings if f.level == "L1" and any(d.startswith("concurrent swap") for d in f.detail))
        alt, ctl = horizon_pins(t, f)
        a = dict(x.split("=", 1) for x in alt)
        c = dict(x.split("=", 1) for x in ctl)
        self.assertEqual(sorted(a), ["STRETTO_PIN_CHAIN", "STRETTO_PIN_ORDER"])
        self.assertNotIn("STRETTO_PIN", a)          # the process ordinals depend on the threads' interleaving
        # the two receives' order is the other one in the alternative than in the control
        ga, gc = a["STRETTO_PIN_ORDER"].split(","), c["STRETTO_PIN_ORDER"].split(",")
        self.assertEqual(len(ga), 1)
        x, y = ga[0].split(":", 1)[1].split("<")
        self.assertEqual(gc, [f"0:{y}<{x}"])
        toks = C.pin_tokens(alt)
        self.assertEqual({k.kind for k in toks}, {"crecv"})
        self.assertEqual({(k.rank, k.chain, k.idx) for k in toks}, {(0, "0.0", 0), (0, "0.1", 0)})
        # each takes the other's message in the alternative, its own in the control
        want = {k.chain: k.want.split("|")[0] for k in toks}
        have = {k.chain: k.want.split("|")[0] for k in C.pin_tokens(ctl)}
        self.assertEqual(want, {"0.0": have["0.1"], "0.1": have["0.0"]})
        self.assertEqual(required_matches(t, f), {k.key for k in toks})
        # the control is the run itself: its trace shows every pin taken, and no other order
        self.assertEqual(trace_matches(t, ctl), {k.key for k in C.pin_tokens(ctl)})
        self.assertEqual(trace_matches(t, alt), set())
        self.assertEqual(C.sync_divergence(t, ctl), [])
        self.assertEqual(changed_pin(t, f)[0], "crecv")

    def test_the_sender_side_gates_two_sending_threads(self):
        t, rep = self.load("20_threads_two_senders")
        f = next(f for f in rep.findings if f.level == "L1" and f.recv is not None)
        alt, ctl = horizon_pins(t, f)
        a = dict(x.split("=", 1) for x in alt)
        self.assertRegex(a["STRETTO_PIN_ORDER"], r"^0:0\.\d#s#0<0\.\d#s#0$")
        k, = C.pin_tokens([x for x in alt if x.startswith("STRETTO_PIN_CHAIN=")])
        self.assertEqual((k.rank, k.chain, k.idx), (1, "0", 0))      # rank 1 has one chain
        self.assertEqual(k.src, 0)                                    # a receive from rank 0: nothing substituted

    def test_a_probe_split_waits_for_the_probe(self):
        t, rep = self.load("16_threads_probe_steal_truncate")
        f = next(f for f in rep.findings if f.cls == "1a" and f.level == "L1")
        alt, _ = horizon_pins(t, f)
        gates = dict(x.split("=", 1) for x in alt)["STRETTO_PIN_ORDER"].split(",")
        # the stealing thread's receive after the probe, the probing thread's receive after it
        self.assertEqual(len(gates), 2)
        self.assertTrue(any("#p#0<" in g and g.endswith("#r#0") for g in gates))

    def test_report_lines_of_chain_pins(self):
        pin = "STRETTO_PIN_CHAIN=0:0.1:0:1@0:0:1431=1:0:0|0.0:0;0:0"
        applied = "[stretto-pin] rank 0 chain 0.1: applied ridx=0 src=1 (world 1) tag=0 id=0:0:1431\n"
        self.assertTrue(pins_applied(pin, applied))
        self.assertFalse(pins_applied(pin, applied.replace("1431", "1432")))
        self.assertTrue(pins_applied("STRETTO_PIN_ORDER=0:0.0#r#0<0.1#r#0", ""))
        # a matched line names the source, which two messages of one channel share: only the
        # replay's trace says which one the receive took
        matched = applied + "[stretto-pin] rank 0 chain 0.1: matched ridx=0 src=1 id=0:0:1431\n"
        self.assertFalse(all_matched([pin], matched))
        self.assertTrue(all_matched([pin], matched, None, {("crecv", 0, "0.1", 0)}))
        self.assertEqual(C.pins_misapplied("[stretto-pin] rank 0 chain 0.1: gate timed out: r#0 waits for r#0 of chain 0.0, "
                                           "which has posted 0\n"),
                         ["[stretto-pin] rank 0 chain 0.1: gate timed out: r#0 waits for r#0 of chain 0.0, which has posted 0"])
        self.assertEqual(parse_pins([pin]), ({}, {}))


class Handoffs(unittest.TestCase):
    """A receive posted by one thread and completed by another (a hand-off, docs/threads.md
    section 15): its completion, and the cut rule 1 makes after it, lie on the completing chain."""

    def test_the_completion_is_judged_on_the_completing_chain(self):
        from test_threads import chain_of, mkt, th
        # chain 1 posts an Irecv that chain 2 completes after three sends of its own; chain 3
        # receives on the same envelope; chain 2 takes a lock right after its wait
        t = mkt({0: [th(1, irecv(1, 5, 10)), th(3, recv(1, 5, 1, 5))] + [th(2, send(2, 9)) for _ in range(3)]
                 + [th(2, wait((10, 1, 5)))],
                 1: [send(0, 5), send(0, 5)], 2: [recv(0, 9, 0, 9) for _ in range(3)]})
        c1, c2 = chain_of(t, 0, 1), chain_of(t, 0, 2)
        r = t.recvs[(c1, 0)]
        self.assertEqual(r.complete_at(), (c2, 3))
        t.__dict__["_stretto_seq"] = {(ch, i): (rec.raw or {}).get("seq", -1) for ch, recs in t.ranks.items()
                                    for i, rec in enumerate(recs)}
        t.__dict__["_stretto_sync"] = {0: [(0, C.chain_label(t, c2), 0, t.ranks[c2][3].raw["seq"], "")]}
        f = next(f for f in analyze(t, with_sp=False).findings
                 if f.level == "L1" and any(d.startswith("concurrent swap") for d in f.detail))
        alt, ctl = horizon_pins(t, f)
        # the receive completes inside the horizon (on chain 2, cut after the wait), so the
        # replay must show its message, and its pin is no posting-only pin
        self.assertIn(("crecv", 0, C.chain_label(t, c1), 0), required_matches(t, f))
        tok = next(k for k in C.pin_tokens(alt) if k.kind == "crecv" and k.chain == C.chain_label(t, c1))
        self.assertNotEqual(tok.want.split("|")[0], "-")
        # rule 1 cuts chain 2 right after the changed receive's completion: its lock attempt
        # there lies beyond the horizon, in the replay and in the control, where it is part of
        # the soft tail that follows the run (section 19)
        self.assertFalse(any(x.startswith("STRETTO_PIN_LOCK=") for x in alt), alt)
        locks = [x.split("=", 1)[1] for x in ctl if x.startswith("STRETTO_PIN_LOCK=")]
        self.assertTrue(all(tok.split(":", 1)[1].startswith("~") for x in locks for tok in x.split(",")), ctl)


class LockGates(unittest.TestCase):
    """The trace's lock order (docs/threads.md, section 14): a trace recorded with
    STRETTO_SYNC_ORDER=1 is replayed with lock gates (STRETTO_PIN_LOCK) over the horizon, the
    same in the replay and its control, and with every concurrent pair of the horizon gated. The
    goldens of idioms 44 (a pool of workers under a mutex and a condition variable) and 45
    (OpenMP tasks taking roles under a nest lock)."""

    def load(self, name, mpi="openmpi"):
        d = os.path.join(GOLDEN, mpi, name)
        if not os.path.isdir(d):
            self.skipTest(f"no golden {d}")
        t = C.with_sync(T.load(d), d)
        rep = analyze(t, with_sp=False)
        return t, next(f for f in rep.findings if f.cls == "1a" and f.level == "L1")

    def test_the_pool_is_gated_up_to_the_changed_workers(self):
        for mpi in ("openmpi", "mpich"):
            t, f = self.load("44_threads_pool_wrong_worker", mpi)
            alt, ctl = horizon_pins(t, f)
            a, c = dict(x.split("=", 1) for x in alt), dict(x.split("=", 1) for x in ctl)
            self.assertEqual(sorted(a), ["STRETTO_PIN_CHAIN", "STRETTO_PIN_LOCK", "STRETTO_PIN_ORDER"])
            # the control follows the run beyond the horizon too (section 19): its token is the
            # replay's, then the rest of the run's acquisitions as a soft tail
            self.assertTrue(any(x.startswith(a["STRETTO_PIN_LOCK"] + ">~") for x in c["STRETTO_PIN_LOCK"].split(",")),
                            (mpi, c["STRETTO_PIN_LOCK"]))
            lock, = a["STRETTO_PIN_LOCK"].split(",")
            got = lock.split(":", 1)[1].split(">")
            rows = [(name, n) for _, name, n, _, _ in t._stretto_sync[0]]
            # the queue's acquisitions in the log's order, up to the workers' returns to the queue
            # after their changed receives (rule 1 cuts what follows a changed receive)
            self.assertEqual(got, [f"{name}#{n}" for name, n in rows[:len(got)]], mpi)
            seqof = {(name, n): seq for _, name, n, seq, _ in t._stretto_sync[0]}
            served = [r for r in t.recvs.values() if r.tag == 3 and t.proc.get(r.rank, r.rank) == 0]
            self.assertEqual(len(served), 2)
            for r in served:
                name = C.chain_label(t, r.rank)
                listed = [g.split("#") for g in got if g.startswith(name + "#")]
                self.assertTrue(listed, (mpi, got))
                self.assertTrue(all(seqof[(x, int(n))] < t._stretto_seq[(r.rank, r.idx)] for x, n in listed), (mpi, got))
            # every pair of concurrent operations is gated: the two data receives in the run's order
            # in the control and the other way in the replay, where the alternative forces it
            ga, gc = a["STRETTO_PIN_ORDER"].split(","), c["STRETTO_PIN_ORDER"].split(",")
            n1, n2 = (C.chain_label(t, r.rank) for r in served)
            data = [g for g in gc if g.count("#r#") == 2 and not g.endswith("~")
                    and {g.split(":")[1].split("#")[0], g.split("<")[1].split("#")[0]} == {n1, n2}]
            self.assertTrue(data, (mpi, gc))
            for g in data:
                first, second = g.split(":", 1)[1].split("<")
                self.assertIn(f"0:{second}<{first}", ga, mpi)
                self.assertNotIn(g, ga, mpi)

    def test_tasks_keep_the_order_of_their_lock(self):
        t, f = self.load("45_omp_tasks_lock_roles")
        alt, _ = horizon_pins(t, f)
        a = dict(x.split("=", 1) for x in alt)
        first, second = (name for _, name, _, _, _ in t._stretto_sync[0])
        self.assertEqual(a["STRETTO_PIN_LOCK"], f"0:{first}#0>{second}#0")

    def test_without_a_sync_log_only_the_reordered_pairs_are_gated(self):
        d = os.path.join(GOLDEN, "openmpi", "44_threads_pool_wrong_worker")
        if not os.path.isdir(d):
            self.skipTest(f"no golden {d}")
        t = T.load(d)
        f = next(f for f in analyze(t, with_sp=False).findings if f.cls == "1a" and f.level == "L1")
        alt, ctl = horizon_pins(t, f)
        a, c = dict(x.split("=", 1) for x in alt), dict(x.split("=", 1) for x in ctl)
        self.assertNotIn("STRETTO_PIN_LOCK", a)
        self.assertFalse(set(a["STRETTO_PIN_ORDER"].split(",")) & set(c.get("STRETTO_PIN_ORDER", "").split(",")))

    def test_flags_and_the_horizon(self):
        t, f = self.load("44_threads_pool_wrong_worker")
        rows = t._stretto_sync[0]
        lid, name, n, seq, _ = rows[0]
        # a failed try in the horizon fails in the replay too; a timed-out wait is marked; a single
        # construct's winner goes first within its instance, whatever the log's order
        extra = [(9, name, 90, seq, "f"), (8, name, 91, seq, "t"), (7, "0.1", 92, -1, "l"), (7, name, 93, seq, "")]
        t.__dict__["_stretto_sync"] = {0: rows + extra}
        cut = {ch: len(recs) for ch, recs in t.ranks.items()}
        toks = C.lock_gates(t, cut)
        self.assertIn(f"0:{name}#90!", toks)
        self.assertIn(f"0:{name}#91t", toks)
        self.assertIn(f"0:{name}#93>0.1#92", toks)
        # an acquisition after the record at which its chain is cut by a changed receive is not listed
        main = next(ch for ch in t.chains[0] if C.chain_label(t, ch) == name)
        j = sum(1 for i in range(len(t.ranks[main])) if t._stretto_seq[(main, i)] <= seq)
        cut2 = dict(cut)
        cut2[main] = j
        self.assertIn(f"0:{name}#91t", C.lock_gates(t, cut2))
        self.assertNotIn(f"0:{name}#91t", C.lock_gates(t, cut2, {(main, j)}))

    def test_lock_pin_lines(self):
        line = "[stretto-pin] rank 0 chain 0.1: lock pin a#3 misapplied: it takes another lock than a#2 of chain 0.0\n"
        self.assertEqual(C.pins_misapplied(line), [line.strip()])
        timeout = ("[stretto-pin] rank 0 chain 0~1: gate timed out: lock attempt a#0 waits for a#0 of chain 0~0, which has "
                   "finished 0; 1 thread(s) wait at gates\n")
        self.assertEqual(C.pins_misapplied(timeout), [timeout.strip()])
        self.assertTrue(pins_applied("STRETTO_PIN_LOCK=0:0~0#0>0~1#0", ""))
        self.assertEqual(C.pin_tokens(["STRETTO_PIN_LOCK=0:0~0#0>0~1#0"]), [])


def synth_sync(t):
    """A sync log for a golden trace recorded without one (docs/threads.md, section 19): each
    critical section of the lock events as an acquisition of its lock, its chain's attempts
    numbered in order, after the record before its acquire; and the records' seq."""
    t.__dict__["_stretto_seq"] = {(ch, i): (rec.raw or {}).get("seq", -1) for ch, recs in t.ranks.items()
                                  for i, rec in enumerate(recs)}
    sync = {}
    for proc, by_lid in t.locks.items():
        css = sorted((cs for css in by_lid.values() for cs in css), key=lambda cs: (cs.lid, cs.n))
        k: dict = {}
        rows = []
        for cs in css:
            n = k.get(cs.chain, 0)
            k[cs.chain] = n + 1
            rows.append((cs.lid, C.chain_label(t, cs.chain), n, t._stretto_seq.get((cs.chain, cs.acq), -1) if cs.acq >= 0 else -1, ""))
        sync[proc] = rows
    t.__dict__["_stretto_sync"] = sync
    t.__dict__["_stretto_tasks"] = None
    return t


class LockTokens(unittest.TestCase):
    """lock_tokens, task tokens and the report lines (docs/threads.md, section 19): the soft tail
    beyond the horizon, failed tries beyond it, and an order that moves acquisitions (an L1+L
    schedule), marked '*'."""

    def trace(self):
        """Golden 44 with a sync log of two chains' acquisitions of one lock (a twice: before
        the first record and after the last) and a failed try of b's after its last record."""
        d = os.path.join(GOLDEN, "openmpi", "44_threads_pool_wrong_worker")
        if not os.path.isdir(d):
            self.skipTest(f"no golden {d}")
        t = C.with_sync(T.load(d), d)
        rows = [r for r in t._stretto_sync[0] if r[4] == ""]
        lid = rows[0][0]
        seqn = [r for r in rows if r[0] == lid]
        (a, na), (b, nb) = (seqn[0][1], seqn[0][2]), next((r[1], r[2]) for r in seqn if r[1] != seqn[0][1])
        t.__dict__["_stretto_sync"] = {0: [(lid, a, na, -1, ""), (lid, b, nb, -1, ""), (lid, a, na + 1, 10 ** 9, ""),
                                           (lid + 1, b, nb + 1, 10 ** 9, "f")]}
        full = {ch: len(recs) for ch, recs in t.ranks.items()}
        none = {ch: 0 for ch in t.ranks}
        return t, a, na, b, nb, full, none

    def test_tail(self):
        t, a, na, b, nb, full, none = self.trace()
        # the failed try after the last record lies in the horizon of the whole trace
        self.assertEqual(C.lock_tokens(t, full), [f"0:{b}#{nb + 1}!", f"0:{a}#{na}>{b}#{nb}>{a}#{na + 1}"])
        # nothing in the horizon: no token, but a tail with tail (and the failed try with tail_fails)
        self.assertEqual(C.lock_tokens(t, none), [])
        self.assertEqual(C.lock_tokens(t, none, tail=True), [f"0:~{a}#{na}>{b}#{nb}>{a}#{na + 1}"])
        self.assertEqual(C.lock_tokens(t, none, tail=True, tail_fails=True)[0], f"0:{b}#{nb + 1}!")

    def test_order_and_forced(self):
        t, a, na, b, nb, full, none = self.trace()
        # an order that puts b's acquisition first moves it before a's and marks it; what the
        # order does not name follows as the tail
        self.assertEqual(C.lock_tokens(t, full, order={(0, b, nb): 0, (0, a, na): 1})[1:],
                         [f"0:{b}#{nb}*>{a}#{na}>~{a}#{na + 1}"])
        self.assertEqual(C.lock_tokens(t, full, order={(0, b, nb): 0, (0, a, na): 1, (0, a, na + 1): 2})[1:],
                         [f"0:{b}#{nb}*>{a}#{na}>{a}#{na + 1}"])
        # an acquisition the order names lies in the horizon whatever the cut, and a lock it
        # reorders keeps its tail
        self.assertEqual(C.lock_tokens(t, none, order={(0, b, nb): 0}), [f"0:{b}#{nb}*>~{a}#{na}>{a}#{na + 1}"])
        self.assertEqual(C._forced_required(t, {(0, b, nb): 0}, none), {("lock", 0, b, nb)})
        forced = "[stretto-pin] rank 0 chain 0.1: lock a#0 taken in the forced order\n"
        self.assertIn(("lock", 0, "0.1", 0), C._reported(forced))

    def test_task_tokens(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "tasks-0.txt"), "w") as fh:
                fh.write("# stretto task starts 1: chain\n0~0\n0~1\n")
            with open(os.path.join(d, "tasks-1.txt"), "w") as fh:
                fh.write("# stretto task starts 1: chain\n")
            self.assertEqual(C.read_tasks(d), {0: ["0~0", "0~1"]})
            t = T.load(os.path.join(GOLDEN, "openmpi", "45_omp_tasks_lock_roles"))
            t.__dict__["_stretto_tasks"] = C.read_tasks(d)
            self.assertEqual(C.task_tokens(t), ["0:0~0#0", "0:0~1#1"])
        # task priorities pin nothing: a control that has them and nothing else took every pin
        self.assertTrue(C.all_matched(["STRETTO_PIN_LOCK=0:0~0#0", "STRETTO_PIN_TASKS=0:0~0#0,0:0~1#1"], ""))
        self.assertEqual(C.pin_tokens(["STRETTO_PIN_TASKS=0:0~0#0"]), [])

    def test_yield_lines(self):
        err = ("[stretto-pin] rank 0 chain 0.1: gate yielded after 1000 ms: r#0 waits for r#3 of chain 0.0, which has posted 1; "
               "1 thread(s) wait at gates\n[stretto-pin] rank 1 chain 1~3: soft gate yielded after 1000 ms: lock attempt a#2 waits "
               "for a#1 of chain 1~2, which has finished 1; 0 thread(s) wait at gates\n")
        self.assertEqual(C.gates_yielded(err), (1, 1))
        # a gate that gives way is no misapplied pin: the replay's own trace judges its pins
        self.assertEqual(C.pins_misapplied(err), [])


class LockOrderAlternatives(unittest.TestCase):
    """The replay of L1+L findings (docs/threads.md, sections 13 and 19): the alternative's lock
    order is gated, the critical sections it reorders marked, and the control is the run's. The
    goldens of idioms 22 (senders in a mutex), 27 (a mutex held across a receive) and 43 (the
    broadcasts of two threads in critical constructs), with a sync log made from their lock
    events (synth_sync)."""

    def load(self, name):
        d = os.path.join(GOLDEN, "openmpi", name)
        if not os.path.isdir(d):
            self.skipTest(f"no golden {d}")
        t = synth_sync(T.load(d))
        return t, [f for f in analyze(t, with_sp=False).findings if f.level == "L1+L"]

    def locks_of(self, pins):
        return next((x.split("=", 1)[1] for x in pins if x.startswith("STRETTO_PIN_LOCK=")), "")

    def test_a_receive_alternative_reorders_the_senders(self):
        t, fs = self.load("22_threads_senders_mutex")
        f = next(f for f in fs if f.recv is not None)
        alt, ctl, req = C._horizon(t, f)
        self.assertIn("*", self.locks_of(alt))
        self.assertNotIn("*", self.locks_of(ctl))
        self.assertTrue(any(k[0] == "lock" for k in req), req)
        self.assertTrue(any(k[0] == "crecv" for k in req), req)
        # the chain pins of an L1+L replay carry no happens-before: its synchronisation is not the run's
        self.assertTrue(all(k.want.endswith("|") for k in C.pin_tokens(alt) if k.kind == "crecv"))

    def test_a_lock_order_deadlock_is_replayed_to_its_hang(self):
        t, fs = self.load("27_threads_lock_held_deadlock")
        f = next(f for f in fs if f.cls == "2-lock-order")
        self.assertEqual(expected_outcomes(f), {"TIMEOUT"})
        # no gate gives way in the replay of a predicted hang
        self.assertEqual(C.replay_env(f), {"STRETTO_GATE_YIELD_MS": "0"})
        self.assertEqual(C.replay_env(Finding("1", "1f", "L1", "x")), {})
        alt, ctl, req = C._horizon(t, f)
        y = self.locks_of(alt).split(":", 1)[1].split(">")[0]
        self.assertTrue(y.endswith("*"), alt)
        name, n = y[:-1].rsplit("#", 1)
        self.assertIn(("lock", 0, name, int(n)), req)
        self.assertNotIn("*", self.locks_of(ctl))

    def test_collectives_ordered_by_a_lock(self):
        t, fs = self.load("43_omp_critical_collectives")
        fs = [f for f in fs if f.cls == "2-thread-collective"]
        self.assertTrue(fs)
        for f in fs:
            alt, ctl, req = C._horizon(t, f)
            proc = int(f.title.split(":")[0].split()[1])
            forced = [tok for tok in self.locks_of(alt).split(",") if "*" in tok]
            self.assertEqual([int(tok.split(":")[0]) for tok in forced], [proc], f.title)
            self.assertEqual({k[1] for k in req if k[0] == "lock"}, {proc})


if __name__ == "__main__":
    unittest.main()
