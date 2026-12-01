"""The predictive horizon as a causal closure.

Given an alternative matching M' and the set of receives (and probes) whose match
changed, compute per rank the cut index: events with idx < cut[rank] are still
determined by the trace. Rules, iterated to a fixpoint:
  1. a changed receive keeps its completion; everything after it in its rank is cut
     (its payload and metadata differ, so the continuation is unknown). A swap of two
     receives on one rank therefore cuts at the *earlier* one: the second re-match is
     beyond the L1 horizon by definition and is certified only at L1+SP or L2. With read
     bounds (stretto.reads, docs/firstread.md) the cut moves to the receive's bound, the
     first record the program may issue after reading its result (rule H1');
  2. a receive that completed in the trace but whose M' send is cut, or which has no M'
     send, never completes: cut at its completion (a receive that never completed in the
     trace imposes nothing);
  3. a send whose request completes only when matched (rendezvous, ssend) and whose M'
     receive is cut or absent never completes: cut at its completion. The receive counts
     as present when it is *posted* inside the kept prefix: MPI matches a rendezvous send
     against a posted receive whether or not its wait has happened;
  4. a collective completes for a member only if the members its shape requires have
     issued it inside the kept prefix (matching.coll_shape: everyone for barrier-like ones,
     the root for bcast-like ones, everyone for the root of a reduce-like one and nobody for
     its other members, the members before it for a scan); otherwise its completion is cut;
  5. a probe whose observed send is cut (never issued inside the kept prefix) observes
     something else: cut at the probe;
  6. a receive posted inside the prefix whose M' send is not issued there stays pending, so
     a later receive or probe of its rank cannot take or report a message it accepts (the
     standard's second non-overtaking clause): a blocking receive or a probe is cut there; a
     nonblocking receive is *deprived* instead (since 26 Oct 2026): it stays posted, and
     loses its M' message, so it is a receive without a message for the other rules (rule 2
     cuts at its completion, rules 3 and 7 treat its message as having no receive, and rule 6
     applies to it in turn), since nothing its rank does before the completion reads its
     result. Before then it was cut at its posting with everything after it, which removed
     sends that do not depend on it (Cabana's CommunicationPlan, docs/model.md §3);
  7. a ready-mode send whose M' receive is not posted inside the prefix is erroneous: cut at
     the send.
mode='L1' applies all rules; mode='SP' (single-path assumption, MOPPER's setting)
skips rule 1: the continuation is assumed identical to the trace. Under that assumption a
lowering by rules 2-7 is not an unknown continuation but a rank that never completes the
operation, i.e. a hang: with hangs={} given, compute_cut records one per rank.
"""
from __future__ import annotations
from typing import Dict, List, Optional, Set, Tuple

from .matching import Inverse, coll_shape, observed_index, send_blocks
from bisect import bisect_left, bisect_right

from .trace import ANY, Key, Recv, Trace


class Cut(dict):
    """A horizon of a trace with several chains: the cuts, and dead, per chain the index k at
    which it does not reach the synchronisation points between its records k-1 and k."""
    dead: Dict[int, int]


def coll_can_complete(c, issued: Set[int], need: Set[int], pos: Dict[int, int]) -> bool:
    """Can collective record c complete when `issued` are the members whose issue is kept?
    By the shape of the collective; a root-shaped collective without a known root, or an
    unknown collective, needs everyone; a neighbourhood one, its in-neighbours (everyone without
    its recorded sources)."""
    shape, _ = coll_shape(c.name)
    if c.root is None and shape in ("root-out", "root-in"):
        shape = "all"
    if shape == "in" and getattr(c, "srcs", None) is None:
        shape = "all"
    if shape == "all":
        return issued >= need
    if shape == "in":
        return all(r in issued for r in c.srcs)
    if shape == "root-out":
        return c.proc == c.root or c.root in issued
    if shape == "root-in":
        return c.proc != c.root or issued >= need
    return all(r in issued for r in need if pos.get(r, 0) < pos.get(c.proc, 0))   # prefix

def _cidx(x) -> int:
    return x.complete_idx if x.complete_idx is not None else x.idx


def _posted_only(t: Trace, cut: Dict[int, int], deprived: Set[Key]) -> None:
    """Keep in deprived the receives still posted inside the prefix. A receive deprived and
    then cut at or before its posting is one the prefix does not hold, and whether a closure
    deprived it before cutting it depends on the order of its steps, not on the fixpoint: its
    deprivation's effects (on its completion, its message, the later receives of its rank)
    are those of the cut too."""
    gone = [k for k in deprived if t.recvs[k].idx >= cut[k[0]]]
    deprived.difference_update(gone)


def closure_index(t: Trace, M: Dict[Key, Key], changed_probes: Set[Key] = frozenset(),
                  probe_alt: Optional[Dict[Key, Key]] = None) -> tuple:
    """The indexes compute_cut looks records up in, which depend on the trace, M and the
    probes only, not on B: building them was half of each closure of NPB MG's trace (6 704
    pairs), and check_profile closes the same matching at up to every breakpoint. Read only;
    compute_cut does not change them. For an Overlay of the observed matching without changed
    probes (an alternative), those of the observed matching, built once per trace, with the
    rule-6 lists of the changed receives corrected and M's inverse read through the observed
    one (matching.Inverse): building them for each alternative, a walk over the whole
    matching, was then the largest part of the check of NPB MG's alternatives."""
    ix = observed_index(t, M) if not changed_probes and not probe_alt else None
    if ix is None:
        return _closure_index(t, M, changed_probes, probe_alt)
    base = t.__dict__.get("_closure_index")
    if base is None or base[0] is not t.observed:
        base = t.__dict__["_closure_index"] = (t.observed, _closure_index(t, t.observed))
    _, comp, comp_idx, probes_seeing, send_at, recv_at, coll_at, sets = base[1]
    comp, comp_idx = dict(comp), dict(comp_idx)
    copied = set()

    def entries(rk: Key, sk: Key):
        x, m = t.recvs[rk], t.sends[sk]
        return x.idx, [(x.rank, x.comm, src, tag) for src in (ANY, m.proc) for tag in (ANY, m.tag)]

    def own(key) -> None:
        if key not in copied:
            copied.add(key)
            comp[key] = list(comp.get(key, ()))
            comp_idx[key] = list(comp_idx.get(key, ()))

    for rk in (*M.changed, *M.removed):
        old, new = t.observed.get(rk), M.get(rk)
        if old == new:
            continue
        if old is not None:
            i, keys = entries(rk, old)
            for key in keys:
                own(key)
                j = bisect_left(comp_idx[key], i)
                while comp[key][j][1] != rk:
                    j += 1
                del comp[key][j], comp_idx[key][j]
        if new is not None:
            i, keys = entries(rk, new)
            for key in keys:
                own(key)
                j = bisect_right(comp_idx[key], i)
                comp[key].insert(j, (i, rk))
                comp_idx[key].insert(j, i)
    return Inverse(ix, M), comp, comp_idx, probes_seeing, send_at, recv_at, coll_at, sets


def _closure_index(t: Trace, M: Dict[Key, Key], changed_probes: Set[Key] = frozenset(),
                   probe_alt: Optional[Dict[Key, Key]] = None) -> tuple:
    """closure_index by a walk over M and the probes."""
    recv_of = {sk: rk for rk, sk in M.items()}
    probe_alt = probe_alt or {}
    # rule 6 index: by (rank, comm, source or ANY, tag or ANY) of the message each receive
    # takes under M and each probe reports, the posting indexes with the receive (None for a
    # probe), so that a pending receive finds the first later receive or probe it deprives
    # with one bisection
    comp: Dict[Tuple[int, int, int, int], List[Tuple[int, Optional[Key]]]] = {}
    for rk, sk in M.items():
        x, m = t.recvs[rk], t.sends[sk]
        for src in (ANY, m.proc):
            for tag in (ANY, m.tag):
                comp.setdefault((x.rank, x.comm, src, tag), []).append((x.idx, rk))
    probes_seeing: Dict[Key, List] = {}
    for p in t.probes.values():
        sk = probe_alt.get(p.key, p.seen)
        if p.completed and (p.flag or p.key in probe_alt) and sk is not None:
            m = t.sends[sk]
            for src in (ANY, m.proc):
                for tag in (ANY, m.tag):
                    comp.setdefault((p.rank, p.comm, src, tag), []).append((p.idx, None))
        if p.key not in changed_probes and p.completed and p.flag and p.seen is not None:
            probes_seeing.setdefault(p.seen, []).append(p)
    for v in comp.values():
        v.sort(key=lambda e: e[0])
    comp_idx = {k: [i for i, _ in v] for k, v in comp.items()}
    send_at = {(s.rank, s.idx): s for s in t.sends.values()}
    recv_at = {(r.rank, r.idx): r for r in t.recvs.values()}
    coll_at = {(c.rank, c.idx): c for c in t.colls}
    sets = {(cs[0].comm, cs[0].ordinal): cs for cs in t.coll_sets()}
    return recv_of, comp, comp_idx, probes_seeing, send_at, recv_at, coll_at, sets


def compute_cut(t: Trace, M: Dict[Key, Key], changed: Set[Key], B: Optional[int], mode: str = "L1",
                changed_probes: Set[Key] = frozenset(), hangs: Optional[Dict[int, str]] = None,
                changed_events: Set[Tuple[int, int]] = frozenset(),
                issued: Optional[Dict[int, int]] = None, probe_alt: Optional[Dict[Key, Key]] = None,
                bounds=None, deprived: Optional[Set[Key]] = None, sensitive: Optional[List] = None,
                caps: Optional[Dict[int, int]] = None, index: Optional[tuple] = None) -> Dict[int, int]:
    """The horizon closure at threshold B (_closures, below)."""
    return next(_closures(t, M, changed, [B], mode, changed_probes, hangs, changed_events, issued, probe_alt, bounds,
                          deprived, sensitive, caps, index))


def compute_cuts(t: Trace, M: Dict[Key, Key], changed: Set[Key], Bs: List[Optional[int]],
                 changed_probes: Set[Key] = frozenset(), changed_events: Set[Tuple[int, int]] = frozenset(),
                 probe_alt: Optional[Dict[Key, Key]] = None, bounds=None, index: Optional[tuple] = None):
    """The L1 horizon closure at each threshold of Bs, which descend (None, infinity, first),
    on a trace of one chain per rank: for each, (cut, issued, deprived) as compute_cut gives
    them. One closure, continued from each threshold to the next: B enters the closure at
    rule 3 only (a send that blocks at B), a send that blocks at B blocks at every smaller
    threshold, and the cuts only decrease, so the fixpoint at a threshold lies below the one
    at a greater threshold, and the closure reaches it from there by firing rule 3 at the
    sends it asked about there and that block from here on, then running its worklist. Each
    rule is monotone (a smaller cut and more deprived receives make it lower at least as
    far), so from any state above the greatest fixpoint the worklist stays above it and stops
    at it: the cuts and the issued sends are compute_cut's at that threshold, and so are the
    deprived receives still posted, whatever order the steps took (_posted_only). The work is
    one closure at the greatest threshold and, below it, the records each threshold removes,
    instead of a closure per threshold: NPB MG's steals at nonblocking receives, judged at
    every breakpoint (feasible.check_profile), spent most of their time in these closures.
    Not for SP mode, whose hangs record the first reason that reached a rank, nor for traces
    of several chains, whose rule 8 records the synchronisation points a chain waits for in
    the order the closure met them: both depend on the order of the steps."""
    return _closures(t, M, changed, list(Bs), "L1", changed_probes, None, changed_events, None, probe_alt, bounds,
                     None, None, None, index)


def _closures(t: Trace, M: Dict[Key, Key], changed: Set[Key], Bs: List[Optional[int]], mode: str = "L1",
              changed_probes: Set[Key] = frozenset(), hangs: Optional[Dict[int, str]] = None,
              changed_events: Set[Tuple[int, int]] = frozenset(),
              issued: Optional[Dict[int, int]] = None, probe_alt: Optional[Dict[Key, Key]] = None,
              bounds=None, deprived: Optional[Set[Key]] = None, sensitive: Optional[List] = None,
              caps: Optional[Dict[int, int]] = None, index: Optional[tuple] = None):
    """The horizon closure as a worklist: every rule is evaluated once at the start and then
    only where an input of its condition changed, which happens when a record loses its
    issue (each record does so at most once, since cuts only decrease) or a receive is
    deprived (each at most once). The result is the greatest fixpoint of the rules, the one
    compute_cut_fixpoint reaches by rescanning. Cost O((n + |M|) log n) per call: the
    bisections of rule 6, whose walk past deprived receives visits each pair of M at most
    once per pending receive of its class (in practice, a few).

    deprived, if given, receives the nonblocking receives rule 6 deprived of their M' message
    (they stay posted and are not judged: feasible.check leaves them out of M').

    changed_events: (rank, idx) of records whose outcome changes without being a receive
    or a probe, such as a Waitany completing another index; the horizon cuts after them.
    issued, if given, receives rank -> idx of a blocking send that rule 3 cut at its own
    record: the rank never gets past it, but the send *is* issued (a probe can see it).
    probe_alt maps a changed probe to the send it reports instead of the observed one.
    bounds (stretto.reads): rule 1 cuts the rank of a changed receive at the receive's read
    bound instead of right after its completion (H1', docs/firstread.md); probes and events
    keep rule H1.

    sensitive, if given, receives every send whose blocking at B (matching.send_blocks) the
    closure asks about. B enters the closure there only (rule 3), so the closure takes the
    same steps at every threshold at which each of those sends blocks as it does at B
    (feasible.check_profile).

    caps: chain -> k, a chain that does not get past the gap before its record k (stretto.locks:
    it waits there for a lock that a chain of the horizon holds to its end).

    index: closure_index(t, M, changed_probes, probe_alt), passed by a caller that closes
    the same matching at several thresholds (feasible.check_profile).

    Bs: the thresholds, descending; with one, a generator of compute_cut's result, with
    several, of compute_cuts' (whose conditions it assumes: the caller's)."""
    B = Bs[0]
    # with several thresholds, the sends rule 3 asked about while they did not block, with
    # their receive, to be asked again at the thresholds at which they block
    deferred: Optional[List] = [] if len(Bs) > 1 else None
    cut: Dict[int, int] = {rank: len(recs) for rank, recs in t.ranks.items()}
    if issued is None:
        issued = {}
    if deprived is None:
        deprived = set()
    work: List[Tuple[int, int, int, bool]] = []     # (rank, lo, hi, issue kept at lo)
    # several chains (docs/threads.md, rule 8): dead[c] = k when chain c does not reach the
    # synchronisation points between its records k-1 and k (rule 1: its continuation is not
    # known; rule 8: it waits there for a predecessor that is not reached)
    dead: Dict[int, int] = {}
    # for a gap dead by rule 8: the synchronisation points the chain waits for there, as
    # (chain, record); None when nothing in the gap is known to be reached (rule 1)
    blockers: Dict[int, Optional[List[Tuple[int, int, Optional[int]]]]] = {}   # (chain, record, ordinal of the acquire)
    sync_out = t.hb.out if t.multi and t.hb is not None else {}
    sync_ptr = {a: len(v) for a, v in sync_out.items()}
    fired: Set[Tuple[int, int, int, int]] = set()

    def lower(rank: int, idx: int, why=None, issue_kept: bool = False, gap_dead: bool = False,
              blocker: Optional[Tuple[int, int, Optional[int]]] = None) -> None:
        """Cut rank at idx; issue_kept keeps the issue of the record at idx (a blocking send
        that never completes). States are ordered (idx, issue removed) < (idx, issue kept) <
        (idx + 1, ...), so a rule that removes the issue at the current cut still applies.
        gap_dead: the chain does not reach all the synchronisation points before record idx;
        blocker: the one it waits for there (rule 8), None: its continuation is unknown (rule 1)."""
        old = cut[rank]
        if gap_dead and sync_out and idx <= old:
            if dead.get(rank) != idx or idx < old:
                dead[rank] = idx
                blockers[rank] = None if blocker is None else [blocker]
                if idx == old:
                    work.append((rank, idx, idx, False))      # rule 8 looks at the gap again
            elif blockers.get(rank) is not None:
                if blocker is None:
                    blockers[rank] = None
                elif blocker not in blockers[rank]:
                    blockers[rank].append(blocker)
                else:
                    return
                work.append((rank, idx, idx, False))
        old_issued = issued.get(rank) == old
        if idx == old and old_issued and not issue_kept:
            issued.pop(rank, None)
            if hangs is not None and mode == "SP" and rank not in hangs:
                hangs[rank] = why() if callable(why) else (why or "")
            work.append((rank, idx, idx + 1, False))
            return
        if idx >= old:
            return
        cut[rank] = idx
        if issue_kept:
            issued[rank] = idx
        else:
            issued.pop(rank, None)
        if hangs is not None and mode == "SP" and rank not in hangs:
            hangs[rank] = why() if callable(why) else (why or "")
        work.append((rank, idx, old + 1 if old_issued else old, issue_kept))

    def kept(rank: int, idx: int) -> bool:
        return idx < cut[rank]

    if index is None:
        index = closure_index(t, M, changed_probes, probe_alt)
    recv_of, comp, comp_idx, probes_seeing, send_at, recv_at, coll_at, sets = index

    def rule2(r: Recv) -> None:          # a receive with no message does not complete
        if r.completed and kept(*r.complete_at()):
            lower(*r.complete_at(), lambda: f"{r} never completes: no send for it")

    def rule6(r: Recv) -> None:          # a pending receive deprives later receives and probes
        """Rule 6 for r and, depth first, for every nonblocking receive it deprives (deprive),
        by an explicit stack: a chain that posts thousands of receives of one envelope
        (MADNESS's communication thread) made the recursion 30 000 calls deep, and Python
        died of a stack overflow (SIGSEGV)."""
        stack = [_rule6(r)]
        while stack:
            x = next(stack[-1], None)
            if x is None:
                stack.pop()
            else:
                stack.append(_rule6(x))

    def _rule6(r: Recv):
        """rule6 for r alone: yields each receive it deprived, whose own rule 6 comes next."""
        if not (r.completed or r.key in deprived) or not kept(r.rank, r.idx):
            return
        # the later receives and probes of its rank: on its own chain, and on the other chains
        # of a split rank those it precedes (docs/threads.md, rule 6 over happens-before)
        for c in (t.chains_of(r.proc) if t.multi else (r.rank,)):
            key = (c, r.comm, r.src, r.tag)
            lst = comp.get(key)
            if not lst:
                continue
            if c == r.rank:
                j = bisect_right(comp_idx[key], r.idx)
            else:
                j = bisect_left(comp_idx[key], t.hb.first_after(r.rank, r.idx, c, len(t.ranks[c])))
            while j < len(lst) and lst[j][0] < cut[c]:
                idx, rk = lst[j]
                j += 1
                if rk is not None and rk in deprived:
                    continue                 # takes no message any more
                if rk is not None and not t.recvs[rk].blocking:
                    deprive(t.recvs[rk], r)  # stays posted without its message; the next one is looked at too
                    yield t.recvs[rk]        # its own rule 6 (rule6 runs it before going on here)
                    continue
                lower(c, idx, lambda idx=idx, c=c: f"the receive or probe at {c}#{idx} is deprived: {r}, posted before it and still pending, takes the message")
                break

    def rule8(a: int) -> None:           # a synchronisation point not reached releases nothing
        out = sync_out.get(a)
        if not out:
            return

        def fire(ia: int, b: int, ib: int) -> None:
            fired.add((a, ia, b, ib))
            if ib <= cut[b]:
                lower(b, ib, lambda a=a, ia=ia, b=b, ib=ib: f"chain {b} waits before its record #{ib} for chain {a}, "
                      f"which does not get past its record #{ia}", gap_dead=True, blocker=(a, ia, t.hb.kinfo.get((a, ia, b, ib), (None, None))[1]))

        k = sync_ptr[a]
        while k > 0 and out[k - 1][0] + 1 > cut[a]:
            k -= 1                           # after the cut: not reached
            fire(*out[k])
        sync_ptr[a] = k
        if dead.get(a) != cut[a]:
            return                           # the gap at the cut is reached: so are the earlier ones
        j = k
        while j > 0 and out[j - 1][0] + 1 == cut[a]:
            j -= 1
            ia, b, ib = out[j]
            if (a, ia, b, ib) in fired or reached_in_dead_gap(a, ia, b, ib):
                continue
            fire(ia, b, ib)

    def reached_in_dead_gap(a: int, ia: int, b: int, ib: int) -> bool:
        """Chain a waits in the gap at its cut; does it get to the synchronisation point there
        that precedes record ib of chain b? Yes if that record precedes every point a waits
        for: had a waited first, the run would have needed the point before itself."""
        bl = blockers.get(a)
        if not bl:
            return False
        k_rel = t.hb.kinfo.get((a, ia, b, ib), (None, None))[0]
        if k_rel is not None and all(k is not None for _, _, k in bl):
            return k_rel < min(k for _, _, k in bl)      # the tracer numbered the calls: released before
        return all((b == x and ib <= ix) or t.hb.last_before(x, ix, b) >= ib for x, ix, _ in bl)

    def deprive(x: Recv, by: Recv) -> None:
        """Rule 6 at a nonblocking receive x whose M' message the pending receive by accepts:
        x keeps its posting and loses its message. The rank does not read x's result before
        x's completion, so what it issues up to there stays; x is then a receive without a
        message (rule 2 at its completion, rules 3 and 7 for its message, and rule 6 for x,
        which rule6 runs next)."""
        deprived.add(x.key)
        if x.completed and kept(*x.complete_at()):
            lower(*x.complete_at(), lambda: f"{x} never gets {t.sends[M[x.key]]}: {by}, posted before it and still pending, takes the message")
        s = t.sends[M[x.key]]
        rule3(s, None)
        rule7(s, None)
        # then rule 6 for x: the caller's (rule6's stack)

    def rule3(s, rk) -> None:            # a rendezvous send with no posted receive does not complete
        if s.completed and kept(*s.complete_at()) and (rk is None or rk in deprived or not kept(rk[0], t.recvs[rk].idx)):
            if sensitive is not None:
                sensitive.append(s)
            if send_blocks(s, B):
                lower(*s.complete_at(), lambda: f"{s} never completes: rendezvous with no posted receive", s.complete_at() == (s.rank, s.idx))
            elif deferred is not None:
                deferred.append((s, rk))

    def rule7(s, rk) -> None:            # a ready send needs its receive posted
        issued_now = kept(s.rank, s.idx) or issued.get(s.rank) == s.idx
        if s.ready_mode and issued_now and (rk is None or rk in deprived or not kept(rk[0], t.recvs[rk].idx)):
            lower(s.rank, s.idx, lambda: f"{s} is a ready send whose receive is never posted")

    def rule4(cs) -> None:               # a collective completes when its shape's members issue it
        need = set(t.comm_members.get(cs[0].comm, [c.proc for c in cs]))
        have = {c.proc for c in cs if kept(c.rank, c.idx)}
        if have >= need:
            return
        pos = {r: i for i, r in enumerate(t.comm_ranks.get(cs[0].comm, []))}
        for c in cs:
            if c.completed and kept(*c.complete_at()) and not coll_can_complete(c, have, need, pos):
                lower(*c.complete_at(), lambda c=c: f"collective {c.name} #{c.ordinal} on comm {c.comm} never completes: a participant never reaches it")

    if mode == "L1":
        for rk in changed:
            r = t.recvs[rk]
            ch, ci = (r.rank, bounds.recv(t, r, M.get(rk)) - 1) if bounds is not None else r.complete_at()
            lower(ch, ci + 1, gap_dead=True)   # the chain that completes it (a hand-off: another than its own)
        for pk in changed_probes:
            p = t.probes[pk]
            lower(p.rank, p.idx + 1, gap_dead=True)
        for rank, idx in changed_events:
            lower(rank, idx + 1, gap_dead=True)
        for ch, k in (caps or {}).items():
            lower(ch, k, gap_dead=True)
    if isinstance(recv_of, Inverse):
        # an Overlay of the observed matching: the same receives and sends, in the same order,
        # from the observed matching's (closure_index)
        oix = observed_index(t, M)
        for rk in recv_of.unmatched(oix, t):
            rule2(t.recvs[rk])
            rule6(t.recvs[rk])
        for sk in recv_of.orphans(oix, t):
            rule3(t.sends[sk], None)
            rule7(t.sends[sk], None)
    else:
        for r in t.recvs.values():
            if r.key not in M:
                rule2(r)
                rule6(r)
        for s in t.sends.values():
            rk = recv_of.get(s.key)
            if rk is None:
                rule3(s, None)
                rule7(s, None)
    for cs in sets.values():
        rule4(cs)

    def drain() -> None:
        while work:
            rank, lo, hi, kept_issue = work.pop()
            if sync_out:
                rule8(rank)
            for idx in range(lo, hi):
                s = send_at.get((rank, idx))
                if s is not None:
                    rk = recv_of.get(s.key)
                    if rk is not None:
                        rule2(t.recvs[rk])                       # rule 2 asks for the send's record
                        if not (idx == lo and kept_issue):
                            rule6(t.recvs[rk])                   # rule 6 for its issue
                    for p in probes_seeing.get(s.key, ()):        # rule 5: the probe saw a message now gone
                        if idx == lo and kept_issue:
                            break                                # the send's call is kept: still issued
                        if kept(p.rank, p.idx):
                            lower(p.rank, p.idx, lambda p=p, s=s: f"{p} observes another message: {s} is never issued")
                x = recv_at.get((rank, idx))
                if x is not None:
                    sk = M.get(x.key)
                    if sk is not None:
                        rule3(t.sends[sk], x.key)
                        rule7(t.sends[sk], x.key)
                c = coll_at.get((rank, idx))
                if c is not None:
                    rule4(sets[(c.comm, c.ordinal)])

    drain()
    if deferred is None:
        _posted_only(t, cut, deprived)
        if sync_out:
            cut = Cut(cut)
            cut.dead = dict(dead)            # which chains do not reach the gap at their cut (rule 1, rule 8)
            cut.blockers = {c: (list(v) if v is not None else None) for c, v in blockers.items()}
        yield cut
        return
    yield dict(cut), dict(issued), {k for k in deprived if t.recvs[k].idx < cut[k[0]]}
    for B in Bs[1:]:
        due = [x for x in deferred if send_blocks(x[0], B)]
        if due:
            deferred = [x for x in deferred if not send_blocks(x[0], B)]
            for s, rk in due:
                rule3(s, rk)
            drain()
        yield dict(cut), dict(issued), {k for k in deprived if t.recvs[k].idx < cut[k[0]]}


def compute_cut_fixpoint(t: Trace, M: Dict[Key, Key], changed: Set[Key], B: Optional[int], mode: str = "L1",
                changed_probes: Set[Key] = frozenset(), hangs: Optional[Dict[int, str]] = None,
                changed_events: Set[Tuple[int, int]] = frozenset(),
                issued: Optional[Dict[int, int]] = None, probe_alt: Optional[Dict[Key, Key]] = None,
                bounds=None, deprived: Optional[Set[Key]] = None) -> Dict[int, int]:
    """The closure by iterating every rule over the whole trace until nothing moves: the
    reference for compute_cut, which reaches the same fixpoint with a worklist (the tests
    compare the two). changed_events: (rank, idx) of records whose outcome changes without being a receive
    or a probe, such as a Waitany completing another index; the horizon cuts after them.
    issued, if given, receives rank -> idx of a blocking send that rule 3 cut at its own
    record: the rank never gets past it, but the send *is* issued (a probe can see it).
    probe_alt maps a changed probe to the send it reports instead of the observed one.
    bounds: read bounds for rule 1, as in compute_cut. deprived receives the receives rule 6
    deprived of their message, as in compute_cut."""
    cut: Dict[int, int] = {rank: len(recs) for rank, recs in t.ranks.items()}
    if issued is None:
        issued = {}
    if deprived is None:
        deprived = set()

    def m_of(rk: Key) -> Optional[Key]:
        """The receive's message in M, none once rule 6 deprived it."""
        return None if rk in deprived else M.get(rk)

    def recv_of_send(sk: Key) -> Optional[Key]:
        rk = recv_of.get(sk)
        return None if rk in deprived else rk

    def lower(rank: int, idx: int, why: str = "", issue_kept: bool = False) -> bool:
        if idx == cut[rank] and issued.get(rank) == idx and not issue_kept:
            issued.pop(rank, None)          # (idx, issue removed) is below (idx, issue kept)
            if hangs is not None and mode == "SP" and rank not in hangs:
                hangs[rank] = why
            return True
        if idx < cut[rank]:
            cut[rank] = idx
            if issue_kept:
                issued[rank] = idx
            else:
                issued.pop(rank, None)
            if hangs is not None and mode == "SP" and rank not in hangs:
                hangs[rank] = why
            return True
        return False

    if mode == "L1":
        for rk in changed:
            r = t.recvs[rk]
            ch, ci = (r.rank, bounds.recv(t, r, M.get(rk)) - 1) if bounds is not None else r.complete_at()
            lower(ch, ci + 1)
        for pk in changed_probes:
            p = t.probes[pk]
            lower(p.rank, p.idx + 1)
        for rank, idx in changed_events:
            lower(rank, idx + 1)

    def kept(rank: int, idx: int) -> bool:
        return idx < cut[rank]

    def sent(sk: Optional[Key]) -> bool:
        """Is the send issued inside the kept prefix (kept, or a blocking send cut at its own record)?"""
        if sk is None:
            return False
        s = t.sends[sk]
        return kept(s.rank, s.idx) or issued.get(s.rank) == s.idx

    recv_of = {sk: rk for rk, sk in M.items()}
    recvs_of: Dict[int, List[Recv]] = {}
    for r in sorted(t.recvs.values(), key=lambda r: (r.rank, r.idx)):
        recvs_of.setdefault(r.rank, []).append(r)
    probe_alt = probe_alt or {}
    probes_of: Dict[int, list] = {}      # probes that report a message, with the message
    for p in sorted(t.probes.values(), key=lambda p: (p.rank, p.idx)):
        sk = probe_alt.get(p.key, p.seen)
        if p.completed and (p.flag or p.key in probe_alt) and sk is not None:
            probes_of.setdefault(p.rank, []).append((p, t.sends[sk]))
    ready = [s for s in t.sends.values() if s.ready_mode]
    while True:
        moved = False
        for r in t.recvs.values():
            if not r.completed:
                continue
            cch, cidx = r.complete_at()
            if not kept(cch, cidx):
                continue
            sk = m_of(r.key)
            if sk is None or not kept(t.sends[sk].rank, t.sends[sk].idx):
                moved |= lower(cch, cidx, f"{r} never completes: no send for it")
        # rule 6: a receive posted inside the prefix whose message is not issued there stays
        # pending through the prefix, so a later receive of its rank cannot take a message it
        # accepts (the standard's second non-overtaking clause): a blocking one is cut, a
        # nonblocking one deprived of its message, and the next one looked at
        for rank, rs in recvs_of.items():
            for i, r in enumerate(rs):
                if not kept(rank, r.idx):
                    break
                if not (r.completed or r.key in deprived) or sent(m_of(r.key)):
                    continue
                for r2 in rs[i + 1:]:
                    if not kept(rank, r2.idx):
                        break
                    sk2 = m_of(r2.key)
                    if sk2 is not None and r.accepts(t.sends[sk2]):
                        if not r2.blocking:
                            deprived.add(r2.key)
                            moved = True
                            continue
                        moved |= lower(rank, r2.idx, f"{r2} never gets {t.sends[sk2]}: {r}, posted before it and still pending, takes the message")
                        break
                for p, sp in probes_of.get(rank, ()):
                    if p.idx <= r.idx:
                        continue
                    if not kept(rank, p.idx):
                        break
                    if r.accepts(sp):
                        moved |= lower(rank, p.idx, f"{p} never reports {sp}: {r}, posted before it and still pending, takes the message")
                        break
        # rule 7: a ready send needs its receive posted
        for s in ready:
            if not kept(s.rank, s.idx) and issued.get(s.rank) != s.idx:
                continue
            rk = recv_of_send(s.key)
            if rk is None or not kept(t.recvs[rk].rank, t.recvs[rk].idx):
                moved |= lower(s.rank, s.idx, f"{s} is a ready send whose receive is never posted")
        for s in t.sends.values():
            if not s.completed or not send_blocks(s, B):
                continue
            cch, cidx = s.complete_at()
            if not kept(cch, cidx):
                continue
            rk = recv_of_send(s.key)
            if rk is None or not kept(t.recvs[rk].rank, t.recvs[rk].idx):
                moved |= lower(cch, cidx, f"{s} never completes: rendezvous with no posted receive", issue_kept=(cch, cidx) == (s.rank, s.idx))
        for cs in t.coll_sets():
            need = set(t.comm_members.get(cs[0].comm, [c.rank for c in cs]))
            pos = {r: i for i, r in enumerate(t.comm_ranks.get(cs[0].comm, []))}
            have = {c.rank for c in cs if kept(c.rank, c.idx)}
            if have >= need:
                continue
            for c in cs:
                if c.completed and kept(*c.complete_at()) and not coll_can_complete(c, have, need, pos):
                    moved |= lower(*c.complete_at(), f"collective {c.name} #{c.ordinal} on comm {c.comm} never completes: a participant never reaches it")
        for p in t.probes.values():
            if p.key in changed_probes or not p.completed or not p.flag or p.seen is None:
                continue
            if not kept(p.rank, p.idx):
                continue
            seen = t.sends[p.seen]
            if not kept(seen.rank, seen.idx) and issued.get(seen.rank) != seen.idx:
                moved |= lower(p.rank, p.idx, f"{p} observes another message: {seen} is never issued")
        if not moved:
            break
    _posted_only(t, cut, deprived)
    return cut


def witness_kept(t: Trace, cut: Dict[int, int], changed: Set[Key], changed_probes: Set[Key] = frozenset(),
                 changed_events: Set[Tuple[int, int]] = frozenset(), M: Optional[Dict[Key, Key]] = None,
                 issued: Optional[Dict[int, int]] = None, deprived: Set[Key] = frozenset()) -> bool:
    """The alternative is meaningful only if every changed receive is matched inside the
    kept prefix: a blocking receive must complete there; a nonblocking one must be posted
    there with its new message issued there (the match is decided then, whether or not the
    wait that completes it is kept), and not be deprived of it by rule 6."""
    for rank, idx in changed_events:
        if idx >= cut[rank]:
            return False
    for rk in changed:
        r = t.recvs[rk]
        if r.idx >= cut[r.rank] or rk in deprived:
            return False
        if r.completed and r.blocking and r.complete_idx is not None and r.complete_idx >= cut[r.complete_at()[0]]:
            return False
        if not r.blocking and M is not None and rk in M:
            s = t.sends[M[rk]]
            if s.idx >= cut[s.rank] and (issued is None or issued.get(s.rank) != s.idx):
                return False
    for pk in changed_probes:
        if t.probes[pk].idx >= cut[t.probes[pk].rank]:
            return False
    return True
