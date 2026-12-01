"""Feasibility of an alternative matching: horizon closure + matching-order checks +
acyclicity of the constraint graph over the kept prefix."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .horizon import closure_index, compute_cut, compute_cuts, witness_kept
from bisect import bisect_right

from .matching import Overlay, affected_ranks, build_graph, match_node, matching_order_ok, observed_index, send_blocks
from .trace import Key, Trace


def without(M, keys):
    """M without the pairs of the receives keys (an Overlay over M), M itself if there are none."""
    if not keys:
        return M
    if isinstance(M, Overlay):
        return M.with_(removed=keys)
    return Overlay(M, {}, keys)


@dataclass
class Verdict:
    feasible: bool                 # the matching is realisable over the kept prefix
    reason: str
    cut: Optional[Dict[int, int]] = None
    cycle: Optional[list] = None
    hangs: Dict[int, str] = field(default_factory=dict)   # SP mode: ranks that never complete an operation
    issued: Dict[int, int] = field(default_factory=dict)  # rank -> a blocking send cut at its own record, issued
    # nonblocking receives that rule 6 deprived of their message: posted inside the horizon,
    # judged by nothing (the claim leaves them out of the matching)
    deprived: Set[Key] = field(default_factory=set)

    @property
    def ok(self) -> bool:
        """Realisable and, under the single-path assumption, every rank completes."""
        return self.feasible and not self.hangs


def check(t: Trace, M: Dict[Key, Key], changed, B: Optional[int], mode: str = "L1",
          extra_edges: Iterable = (), changed_probes: Set[Key] = frozenset(), strong_only: bool = False,
          probe_alt: Optional[Dict[Key, Key]] = None, changed_events: Set[Tuple[int, int]] = frozenset(),
          must_issue: Iterable[Key] = (), bounds=None, must_match: Iterable[Key] = (),
          caps: Optional[Dict[int, int]] = None) -> Verdict:
    """must_issue: sends the alternative needs issued inside the kept prefix besides those
    of M (the message a Waitany alternative completes with). bounds: read bounds
    (stretto.reads) for rule 1 of the horizon, H1 when None. must_match: receives that must
    keep their message of M inside the horizon (the receive a Waitany alternative or a test
    flip completes), which rule 6 may deprive of it. The matching judged is M without the
    receives rule 6 deprived (Verdict.deprived)."""
    h = _horizon(t, M, changed, B, mode, changed_probes, probe_alt, changed_events, must_issue, bounds, must_match,
                 caps=caps)
    return h if isinstance(h, Verdict) else h.judge(B, extra_edges, strong_only)


class _Horizon:
    """What check() has established before the constraint graph: the kept prefix of the
    alternative at a threshold, which passed every check on it but acyclicity."""
    __slots__ = ("t", "M", "cut", "hangs", "issued", "deprived", "hang_text", "probe_alt")

    def __init__(self, t, M, cut, hangs, issued, deprived, hang_text, probe_alt):
        self.t, self.M, self.cut, self.hangs, self.issued = t, M, cut, hangs, issued
        self.deprived, self.hang_text, self.probe_alt = deprived, hang_text, probe_alt

    def graph(self, B: Optional[int], extra_edges: Iterable = (), strong_only: bool = False):
        return build_graph(self.t, self.M, self.cut, B, extra_edges, strong_only, self.probe_alt, self.issued)

    def verdict(self, cyc, cyclic: bool = False) -> Verdict:
        """check()'s verdict on this horizon, given the cycle of its graph (None: acyclic, unless
        cyclic says that the graph has a cycle that was not searched for); each verdict has its
        own copies of the horizon's dictionaries."""
        cut, hangs, issued, deprived = dict(self.cut), dict(self.hangs), dict(self.issued), set(self.deprived)
        if cyc or cyclic:
            return Verdict(False, "constraint cycle", cut, cyc or None, hangs, issued, deprived)
        return Verdict(True, self.hang_text or "ok", cut, None, hangs, issued, deprived)

    def judge(self, B: Optional[int], extra_edges: Iterable = (), strong_only: bool = False) -> Verdict:
        cyc = self.graph(B, extra_edges, strong_only).find_cycle()
        if cyc:
            return Verdict(False, "constraint cycle", self.cut, cyc, self.hangs, self.issued, self.deprived)
        return Verdict(True, self.hang_text or "ok", self.cut, None, self.hangs, self.issued, self.deprived)


def _acyclic_by_clocks(h: "_Horizon", B: Optional[int], ob, gkw: dict) -> bool:
    """Is the constraint graph of horizon h at B (h.graph(B)) certainly acyclic, by the vector
    clocks of the observed run's graph at a threshold B' <= B (ob, a fast.Observed), without
    building it? False when that is not known; the caller then searches the graph.

    For an alternative that changes one pair of the observed matching (a receive r that takes
    send s), every edge of h's graph that is not an edge of the observed graph at B' is
    incident to r's match node m. The others are edges of pairs of the observed matching,
    which at B' has every rendezvous edge it has at B; dropped pairs (the one r had, the one
    s had, those of receives rule 6 deprived) only remove edges; and the matching-order edges
    of a pair depend on the pair alone, except that the match of the receive that takes a
    message precedes those of later messages of its channel, which for s is now m. Chained
    hubs of a scan renumber with its kept members but connect the same nodes. So a cycle of
    h's graph passes through m (the observed graph is acyclic), and leaves it by an edge
    m -> v and returns by an edge u -> m, v reaching u in h's graph without m, hence in the
    observed graph: if for no pair (u, v) of m's predecessors and successors in h's graph
    the clocks say that v reaches u, the graph is acyclic. The predecessors and successors
    listed here include those of the graph (build_graph's edges at m, enumerated from the
    same matching-order functions) and possibly more (nodes the horizon does not keep), which
    can only make the answer False. A successor that is a match node is replaced by its
    receive's issue, which precedes it and so reaches all it reaches. NPB MG's steals at
    nonblocking receives had about 1.3 to 1.9 graph searches each (all acyclic), each
    building the graph over the kept prefix."""
    t, M = h.t, h.M
    if gkw.get("extra_edges") or h.probe_alt or t.multi or t.withdrawn() or t.reserved_sends:
        return False
    if not isinstance(M, Overlay) or M.base is not t.observed or ob is None:
        return False
    if ob.B is not None and (B is None or ob.B > B):
        return False
    new = [(rk, sk) for rk, sk in M.changed.items() if t.observed.get(rk) != sk]
    if len(new) != 1 or not ob.acyclic():
        return False
    (rk, sk), = new
    r, s = t.recvs[rk], t.sends[sk]
    if s.ready_mode or r.mrecv or r.cancelled:
        return False
    cut, issued = h.cut, h.issued
    if r.idx >= cut[r.rank] or (s.idx >= cut[s.rank] and issued.get(s.rank) != s.idx):
        return True                    # no match node: a subgraph of the observed graph
    recv_of0 = t.fast_indexes().recv_of0
    ins = [s.issue_node(), r.issue_node()]
    ins += [match_node(x) for x in t.earlier_competitors(r, s)]
    for s2 in t.earlier_sends(r, s):
        x = recv_of0.get(s2.key)
        if x is not None and x != rk:
            ins.append(match_node(t.recvs[x]))
    outs = [(r.rank, r.idx + 1, "i")] if r.blocking else [r.complete_node()]
    if send_blocks(s, B):
        outs.append(s.complete_node())
    # matching order: m precedes the match of each later receive of r's rank of which r is an
    # earlier competitor (r is the latest receive of its class posted before it), and of each
    # receiver of a later message of s's channel of which s is the earlier send of its tag
    # (s is the latest send of its tag issued before it)
    cls = t._recv_class_idx.get((r.rank, r.comm, r.src, r.tag), [])
    j = bisect_right(cls, r.idx)
    last = cls[j] if j < len(cls) else None
    for x in t.recvs_of(r.rank):
        if x.idx <= r.idx or (last is not None and x.idx > last):
            continue
        xs = M.get(x.key)
        if xs is not None and r in t.earlier_competitors(x, t.sends[xs]):
            outs.append(match_node(x))
    tl = t._send_tag_idx.get((s.rank, s.dst, s.comm, s.tag), [])
    j = bisect_right(tl, s.idx)
    last = tl[j] if j < len(tl) else None
    for sx in t.sends_to(s.proc, s.dst, s.comm):
        if sx.idx <= s.idx or (last is not None and sx.idx > last):
            continue
        x = recv_of0.get(sx.key)
        if x is not None and x != rk and M.get(x) == sx.key and s in t.earlier_sends(t.recvs[x], sx):
            outs.append(match_node(t.recvs[x]))
    for p in t.probes.values():
        if p.seen is not None and p.completed and p.rank in (r.rank, s.dst):
            sp = t.sends[p.seen]
            if r in t.earlier_competitors(p, sp) or s in t.earlier_sends(p, sp):
                outs.append(p.complete_node())
    m = match_node(r)
    for v in outs:
        if v is None or v == m:
            continue
        if v[2] == "m":
            v = (v[0], v[1], "i")      # the receive's issue precedes its match node
        for u in ins:
            if u == v or ob.reaches(v, u):
                return False
    return True


def _invalid(t: Trace, M: Dict[Key, Key]) -> Optional[str]:
    """Why M is not a matching of the trace's operations, or None. An Overlay of a valid
    observed matching that takes no send twice (matching.observed_index) is valid if its
    changed pairs are; otherwise the walk over M says why not."""
    ix = observed_index(t, M)
    if ix is not None:
        if ix.valid is None:
            ix.valid = _invalid(t, t.observed) is None
        if ix.valid and all(rk in t.recvs and sk in t.sends and t.recvs[rk].accepts(t.sends[sk])
                            for rk, sk in M.changed.items()):
            return None
    seen = {}
    for rk, sk in M.items():
        if rk not in t.recvs or sk not in t.sends:
            return f"unknown receive or send in matching: {rk} <- {sk}"
        if not t.recvs[rk].accepts(t.sends[sk]):
            return f"{t.recvs[rk]} does not accept {t.sends[sk]}"
        if sk in seen:
            return f"send {t.sends[sk]} consumed twice"
        seen[sk] = rk
    return None


def _horizon(t: Trace, M: Dict[Key, Key], changed, B: Optional[int], mode: str = "L1",
             changed_probes: Set[Key] = frozenset(), probe_alt: Optional[Dict[Key, Key]] = None,
             changed_events: Set[Tuple[int, int]] = frozenset(), must_issue: Iterable[Key] = (), bounds=None,
             must_match: Iterable[Key] = (), sensitive: Optional[List] = None, caps: Optional[Dict[int, int]] = None,
             index: Optional[tuple] = None):
    """check() up to the constraint graph: the Verdict if the alternative fails before it,
    else its _Horizon. sensitive, if given, receives the sends whose blocking at B the
    horizon closure asked about (horizon.compute_cut). index: horizon.closure_index of M
    and the probes, from a caller that has checked M with _invalid (check_profile)."""
    if index is None:
        why = _invalid(t, M)
        if why:
            return Verdict(False, why)
    hangs: Dict[int, str] = {}
    issued: Dict[int, int] = {}
    deprived: Set[Key] = set()
    cut = compute_cut(t, M, set(changed), B, mode, changed_probes, hangs, changed_events, issued, probe_alt, bounds,
                      deprived, sensitive, caps, index)
    return _judge(t, M, changed, mode, cut, hangs, issued, deprived, changed_probes, probe_alt, changed_events,
                  must_issue, must_match)


def _judge(t: Trace, M: Dict[Key, Key], changed, mode: str, cut: Dict[int, int], hangs: Dict[int, str],
           issued: Dict[int, int], deprived: Set[Key], changed_probes: Set[Key] = frozenset(),
           probe_alt: Optional[Dict[Key, Key]] = None, changed_events: Set[Tuple[int, int]] = frozenset(),
           must_issue: Iterable[Key] = (), must_match: Iterable[Key] = ()):
    """_horizon after the closure: the checks on the kept prefix before the constraint graph,
    which do not depend on B."""
    M = without(M, deprived)
    # SP mode only: the continuation is fixed, so a cut operation is one its rank never completes.
    # The matching may still be realisable (the run then deadlocks): feasible says the former,
    # hangs the latter, ok both.
    hang_text = "hang under the single-path assumption: " + "; ".join(hangs[r] for r in sorted(hangs)) if hangs else ""
    for pk, sk in (probe_alt or {}).items():
        if sk is None:
            continue           # the probe now observes nothing (a flag flip to false): no message to issue
        s, p = t.sends[sk], t.probes[pk]
        if s.idx >= cut[s.rank] and issued.get(s.rank) != s.idx:
            return Verdict(False, "the message the probe would observe is never issued within the horizon", cut)
        earlier = (x for x in t.recvs_of(p.rank) if x.idx < p.idx) if not t.multi else \
            (x for c in t.chains_of(p.proc) for x in t.recvs_of(c) if t.hb.before(x.rank, x.idx, p.rank, p.idx))
        for x in earlier:
            # a receive withdrawn by a successful cancel is pending until its cancel: the graph
            # orders the probe after a kept cancel (build_graph), and one cut leaves it posted
            pending = not x.cancelled or (x.cancel_idx is not None and x.complete_idx is not None
                                          and x.cancel_idx >= cut[x.cancel_at()[0]])
            if x.key not in M and pending and not x.mrecv and x.accepts(s):
                return Verdict(False, f"receiver order: earlier {x} accepts {s} and has no message in this matching", cut)
    for sk in must_issue:
        s = t.sends[sk]
        if s.idx >= cut[s.rank] and issued.get(s.rank) != s.idx:
            return Verdict(False, "the message that would complete first is never issued within the horizon", cut)
    for rk in must_match:
        if rk in deprived:
            return Verdict(False, f"{t.recvs[rk]} is deprived of its message: a receive posted before it is pending", cut)
    if not witness_kept(t, cut, changed, changed_probes, changed_events, M, issued, deprived):
        # in L1 the horizon cut it; in SP a receive that can never complete precedes it
        return Verdict(False, "witness cut by the horizon closure" if mode == "L1" else
                       "witness unreachable: an earlier receive on its rank can never complete", cut)

    def kept_recv(rk: Key) -> bool:
        """Judged: posted in the horizon (matching order is decided at posting) with its
        message issued there. A posted receive whose message is not issued stays pending;
        rule 6 has removed the later receives it would deprive, and its own obligations
        concern a match outside the horizon."""
        r = t.recvs[rk]
        if r.idx >= cut[r.rank]:
            return False
        s = t.sends[M[rk]]
        return s.idx < cut[s.rank] or issued.get(s.rank) == s.idx

    def kept_probe(q) -> bool:
        return q.idx < cut[q.rank]

    ranks = affected_ranks(t, M, changed) if changed or M != t.observed else set()
    for pk in (probe_alt or {}):
        ranks.add(pk[0])
    for w in t.withdrawn():
        # a receive whose cancel the horizon cuts stays posted over the rank's kept records, where
        # even the run's own matches of the messages it accepts are not realisable (on a split
        # rank, those of every chain: a later receive of any of them may accept them)
        cc, ci = w.cancel_at()
        if w.idx < cut[w.rank] and ci >= cut[cc]:
            ranks.update(t.chains_of(w.proc) if t.multi else (w.rank,))
    why = matching_order_ok(t, M, kept_recv, ranks, kept_probe, probe_alt, cancel_kept=lambda rank, idx: idx < cut[rank])
    if why:
        return Verdict(False, why, cut)
    return _Horizon(t, M, cut, hangs, issued, deprived, hang_text, probe_alt)


def check_profile(t: Trace, M: Dict[Key, Key], changed, Bs: List[Optional[int]], mode: str = "L1",
                  clocks=None, **kw) -> Dict[Optional[int], Verdict]:
    """check(t, M, changed, B, mode, **kw) at every threshold of Bs (ascending, None, infinity,
    last), with the work shared between thresholds: for an alternative judged at every
    breakpoint (one that theorem T2 does not cover), one closure and one graph search per run
    of thresholds instead of one each. B enters check() in two places only: rule 3 of the
    horizon (a rendezvous send without a posted receive does not complete) and the
    rendezvous edges match -> complete(send) of the graph, both through
    matching.send_blocks; the rules and edges of several threads (docs/threads.md) and of
    receives withdrawn by a cancel do not mention it. compute_cut reports the sends whose blocking it asks about. At
    every threshold at which each of them blocks as it does at B, the closure takes the same
    steps and reaches the same horizon, and the checks on the horizon before the graph give
    the same answers. Over such a run of thresholds the graph keeps its nodes and loses
    rendezvous edges as B grows, so a cycle at one threshold is a cycle at every smaller one:
    the run is judged at its least threshold, and if that graph is cyclic, at its greatest,
    and bisected between. A run whose horizon is the one an earlier run reached and found
    acyclic is not searched either: its graph has the same nodes and, at a greater B, no edge
    that one lacks. The sends asked about bound a run of equal steps, not of equal horizons:
    a steal at a nonblocking receive of NPB MG 2.4.1 at 32 processes asks about sends of
    nearly every size, so each threshold was a run of its own, and the 1f alternatives had
    5.25 graph searches each, most of them of a horizon the previous threshold had (33 of 41
    in a sample of ten); the searches grew with the processes faster than the alternatives.
    Since 1 Dec 2026, in L1 mode on a trace of one chain per rank, the runs are the
    thresholds with one horizon, from one closure continued downwards from the greatest
    threshold (horizon.compute_cuts: its work is that of one closure at the least), and the
    checks before the graph run once per horizon (_judge); MG's alternatives had about five
    horizons over 14 to 17 thresholds, and a closure at each threshold was most of their cost.
    clocks, if given, maps a threshold B to the observed run's fast.Observed at B (the
    report's, built once per threshold for every alternative): a graph that its vector clocks
    show acyclic is not built (_acyclic_by_clocks). Each of MG's graph searches was acyclic,
    and each was certified so by the clocks.
    The verdicts are check()'s, except that one at a cyclic threshold whose graph was not
    searched has no cycle (Verdict.cycle None); the profiles read only Verdict.feasible and,
    at B = None, Verdict.reason, and None is searched whenever it is cyclic."""
    hkw = {k: kw[k] for k in ("changed_probes", "probe_alt", "changed_events", "must_issue", "bounds", "must_match")
           if k in kw}
    gkw = {k: kw[k] for k in ("extra_edges", "strong_only") if k in kw}
    if set(kw) - set(hkw) - set(gkw):
        raise TypeError(f"check_profile: unknown arguments {sorted(set(kw) - set(hkw) - set(gkw))}")
    order = list(dict.fromkeys(Bs))
    out: Dict[Optional[int], Verdict] = {}
    # M and the probes do not change with B: M is checked, and the closure's indexes are
    # built, once for every run (the indexes were half of each closure of NPB MG's alternatives)
    index = closure_index(t, M, hkw.get("changed_probes", frozenset()), hkw.get("probe_alt")) \
        if _invalid(t, M) is None else None
    acyclic = None              # the latest horizon whose graph is acyclic at a threshold of its run
    for run, h in _runs(t, M, changed, order, mode, index, hkw):
        if isinstance(h, Verdict):
            for x in run:
                out[x] = Verdict(h.feasible, h.reason, dict(h.cut) if h.cut is not None else None)
        else:
            cyc = {}

            def cyclic(k: int) -> bool:
                if k not in cyc:
                    if clocks is not None and _acyclic_by_clocks(h, run[k], clocks(run[k]), gkw):
                        cyc[k] = None
                    else:
                        cyc[k] = h.graph(run[k], **gkw).find_cycle()
                return bool(cyc[k])

            first = 0                                # the least acyclic threshold of the run
            same = (h.cut, h.issued, h.deprived, h.hangs)
            if same == acyclic:
                pass                                 # acyclic at a smaller B: so is every graph of the run
            elif cyclic(0):
                if cyclic(len(run) - 1):
                    first = len(run)
                else:
                    a, b = 1, len(run) - 1           # cyclic at a - 1, acyclic at b
                    while a < b:
                        m = (a + b) // 2
                        if cyclic(m):
                            a = m + 1
                        else:
                            b = m
                    first = b
            if first < len(run):
                acyclic = same
            for k, x in enumerate(run):
                out[x] = h.verdict(None) if k >= first else h.verdict(cyc.get(k) or [], cyclic=True)
    return out


def _runs(t: Trace, M: Dict[Key, Key], changed, order: List[Optional[int]], mode: str, index: Optional[tuple],
          hkw: dict):
    """check_profile's runs of thresholds, ascending: (thresholds, the horizon or Verdict of
    _horizon at each of them). In L1 mode on a trace of one chain per rank, from one closure
    continued downwards from the greatest threshold (horizon.compute_cuts), a run being the
    thresholds with one horizon; otherwise from a closure per run, a run being the thresholds
    at which the sends the closure asked about block as at its least."""
    finite = [B for B in order if B is not None]
    if index is not None and mode == "L1" and not t.multi and finite == sorted(finite) \
            and (None not in order or order[-1] is None):
        jkw = {k: v for k, v in hkw.items() if k != "bounds"}
        snaps = list(compute_cuts(t, M, set(changed), order[::-1], hkw.get("changed_probes", frozenset()),
                                  hkw.get("changed_events", frozenset()), hkw.get("probe_alt"), hkw.get("bounds"),
                                  index))[::-1]
        i = 0
        while i < len(order):
            j = i + 1
            while j < len(order) and snaps[j] == snaps[i]:
                j += 1
            cut, issued, deprived = snaps[i]
            yield order[i:j], _judge(t, M, changed, mode, cut, {}, issued, deprived, **jkw)
            i = j
        return
    i = 0
    while i < len(order):
        B = order[i]
        sensitive: List = []
        h = _horizon(t, M, changed, B, mode, sensitive=sensitive, index=index, **hkw)
        # the run of thresholds from B on at which every send asked about blocks as at B: below
        # the least size above B of those that can block at all (send_blocks: s.bytes > B)
        above = [s.bytes for s in sensitive if not s.rendezvous_always and not s.never_blocks
                 and B is not None and s.bytes > B]
        hi = min(above) if above else None
        j = i + 1
        while j < len(order) and order[j] is not None and (hi is None or order[j] < hi):
            j += 1
        if j < len(order) and order[j] is None and hi is None:
            j += 1                                   # nothing asked about blocks at B: inf too
        yield order[i:j], h
        i = j


def observed_feasible_at(t: Trace, B: Optional[int], strong_only: bool = True) -> Verdict:
    """Is the observed matching itself realisable under buffering threshold B? A cycle
    over guaranteed edges only (strong_only) means: with eager limit <= B the same run
    deadlocks. Over every edge, which adds the probes' reports and collectives of unknown
    shape, the least such B is B0 of theorem T2, where the profiles start."""
    return check(t, t.observed, set(), B, mode="SP", strong_only=strong_only)


def breakpoints(t: Trace) -> List[int]:
    return [0] + t.message_sizes()


def feasible_profile(t: Trace, M: Dict[Key, Key], changed, mode: str = "L1", full: bool = True,
                     floor: Optional[int] = 0, **kw) -> Dict[Optional[int], bool]:
    """Feasibility at the breakpoints {0} U message sizes U {inf}: Verdict.ok, so in SP mode
    a threshold at which a rank hangs counts as infeasible. The default judges every
    breakpoint: this is the generic checker's profile, which the E2 harness and the tests
    use as the evidence for theorem T2 (docs/model.md) and as the reference for the
    bisected profile of report._profiles_fast. full=False checks the two ends and bisects
    between them, exact when feasibility is monotone in B (T2). floor (B0 of T2, None for
    infinity) is the least threshold at which the observed run is realisable: the bisection
    starts there, and the breakpoints below it are set infeasible, since T2 says nothing
    about them and the report states intervals over the realisable thresholds only."""
    bps = breakpoints(t)
    prof: Dict[Optional[int], bool] = {}
    if full or len(bps) <= 3:
        for B in bps + [None]:
            prof[B] = check(t, M, changed, B, mode, **kw).ok
        return prof
    if floor is None or floor > 0:
        below = [B for B in bps if floor is None or B < floor]
        for B in below:
            prof[B] = False
        bps = [B for B in bps if B not in below]
        if not bps:
            prof[None] = check(t, M, changed, None, mode, **kw).ok
            return prof
    lo, hi = bps[0], None
    prof[lo] = check(t, M, changed, lo, mode, **kw).ok
    prof[hi] = check(t, M, changed, hi, mode, **kw).ok
    if prof[lo] == prof[hi]:
        for B in bps[1:]:
            prof[B] = prof[lo]
        return prof
    if prof[lo] and not prof[hi]:
        for B in bps[1:]:                       # contradicts T2: judge everything
            prof[B] = check(t, M, changed, B, mode, **kw).ok
        return prof
    # find the smallest breakpoint that is feasible
    sizes = bps[1:]
    a, b = 0, len(sizes) - 1
    first = len(sizes)
    while a <= b:
        m = (a + b) // 2
        ok = check(t, M, changed, sizes[m], mode, **kw).ok
        prof[sizes[m]] = ok
        if ok:
            first = m
            b = m - 1
        else:
            a = m + 1
    for i, B in enumerate(sizes):
        prof.setdefault(B, i >= first)
    return prof


def profile_summary(prof: Dict[Optional[int], bool]) -> Tuple[Optional[int], bool, str]:
    """(min feasible B or None, feasible at inf, human string)."""
    keys = [k for k in prof if k is not None]
    minB = next((B for B in sorted(keys) if prof[B]), None)
    at_inf = prof.get(None, False)
    if minB is None and not at_inf:
        return None, False, "never"
    if minB is None:
        return None, True, "only with infinite buffering"
    later = [B for B in sorted(keys) if B > minB and not prof[B]]
    if not later and at_inf and all(prof[k] for k in keys):
        return minB, True, "any B"
    if not later and at_inf:
        return minB, True, f"B >= {minB}"
    return minB, at_inf, "B in " + ",".join(("inf" if B is None else str(B)) for B, ok in prof.items() if ok)
