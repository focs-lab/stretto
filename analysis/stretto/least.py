"""The least-closure check of a receive alternative (docs/theory/single-change-class.tex).

The horizon check (feasible.check) judges an alternative over the greatest prefix closed under
the horizon rules, so a failed obligation or a cycle anywhere in that prefix rejects it, even
where the change does not need that part of the run (the proof appendix's first witness of
monotonicity at B = inf). This check judges it over the least set of events the new match
needs instead: the ancestors of the match node of the changed receive in the constraint graph
of the alternative over the whole trace. It accepts iff that set is acyclic, keeps nothing of
the changed receive's rank after its completion, and asks nothing the alternative cannot give:
a completion of a receive without a message, of a blocking send without a receive, a ready send
without a receive, or a failed obligation (O1)-(O3) of a match or probe in the set.

Theorem LC (docs/theory/single-change-class.tex): for a receive alternative whose changed
receive is r, at threshold B, on a trace of one chain per rank without withdrawn receives,
least_check accepts iff some execution of SP(trace) at B consists of a per-rank prefix of the
trace's calls and returns plus match events, returns every result as recorded except r's,
which carries its new message, matches every receive it matches as the alternative does, has
the match of r, and has nothing of r's rank after r's completion. Every alternative that
feasible.check accepts is accepted here; the converse fails.

A reference implementation for the tests and for the theory: one graph over the whole trace per
call, O(n + |M| T) like feasible.check, and no profile sharing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Set

from .matching import build_graph, match_node, matching_order_ok, send_blocks
from .trace import Trace
from .trace import Key


@dataclass
class LeastVerdict:
    feasible: bool
    reason: str
    cut: Dict[int, int] = field(default_factory=dict)    # per rank, records 0..cut-1 hold the set's events
    nodes: Set = field(default_factory=set)              # the least set itself (graph nodes)


def _ancestors(g, target) -> Set:
    pred: Dict = {}
    for a, bs in g.succ.items():
        for b in bs:
            pred.setdefault(b, []).append(a)
    seen, stack = {target}, [target]
    while stack:
        x = stack.pop()
        for y in pred.get(x, ()):
            if y not in seen:
                seen.add(y)
                stack.append(y)
    return seen


def least_check(t: Trace, M: Dict[Key, Key], changed: Key, B: Optional[int]) -> Optional[LeastVerdict]:
    """Judge the alternative M with the changed receive `changed` over the least set of events
    its new match needs; None for traces outside the theorem (several chains, withdrawn
    receives) or a changed receive without a message in M."""
    if t.multi or t.withdrawn() or changed not in M:
        return None
    r = t.recvs[changed]
    g = build_graph(t, M, None, B)
    m = match_node(r)
    A = _ancestors(g, m)
    sub = type(g)(nodes=[n for n in g.nodes if n in A], succ={a: [b for b in g.succ.get(a, ()) if b in A] for a in A})
    cyc = sub.find_cycle()
    cut: Dict[int, int] = {}
    for n in A:
        if isinstance(n, tuple) and len(n) == 3 and isinstance(n[0], int) and isinstance(n[1], int):
            cut[n[0]] = max(cut.get(n[0], 0), n[1] + 1)
    if cyc:
        return LeastVerdict(False, "constraint cycle", cut, A)
    # nothing of r's rank after r's completion (after its posting if it never completes)
    end = r.complete_at()[1] if r.completed else r.idx
    if any(isinstance(n, tuple) and len(n) == 3 and n[0] == r.rank and isinstance(n[1], int) and n[1] > end for n in A):
        return LeastVerdict(False, "the match needs a record of its rank after the changed receive", cut, A)
    sender_of = {sk: rk for rk, sk in M.items()}
    for y in t.recvs.values():
        c = y.complete_node()
        if c is not None and c in A and y.key not in M and not y.cancelled:
            return LeastVerdict(False, f"{y} must complete and has no message", cut, A)
    for s in t.sends.values():
        c = s.complete_node()
        if c is not None and c in A and send_blocks(s, B) and s.key not in sender_of:
            return LeastVerdict(False, f"{s} must complete and has no receive", cut, A)
        if s.ready_mode and s.issue_node() in A and s.key not in sender_of:
            return LeastVerdict(False, f"{s} is a ready send without a receive", cut, A)
    why = matching_order_ok(t, M, lambda k: match_node(t.recvs[k]) in A,
                            kept_probe=lambda q: q.complete_node() in A)
    if why:
        return LeastVerdict(False, why, cut, A)
    return LeastVerdict(True, "ok", cut, A)
