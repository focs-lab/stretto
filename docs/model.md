# Formal core (WP0 draft)

This is the working definition set behind `analysis/stretto`. Every claim here has, or must
get, a test in `analysis/tests` before it is written up as a theorem.

## 1. Trace

A trace σ is one sequence of records per rank. Each record `e` has two nodes, `issue(e)` and
`complete(e)`. Blocking operations complete at their own record; a nonblocking operation
completes at the wait/test record that completed its request, or at the first
`MPI_Request_get_status` that found it complete, if that comes earlier: a true flag is a result,
like a successful test's, so the match precedes it and rule 1 cuts after it (before 22 Oct 2026
such queries were dropped, and an alternative could need the match after the query that had
seen it done; `C_RequestGetStatus`). A false flag, like a failed test, says nothing about the
matching, since the model guarantees no progress; it is a result all the same, and another
execution may give the other one (flag flips, §3, since 26 Oct 2026).

Objects:

- send `s = (rank, ordinal)`: dst, tag, comm, bytes, blocking?
- receive `r = (rank, ordinal)`: src ∈ ranks ∪ {ANY}, tag ∈ tags ∪ {ANY}, comm, capacity; and,
  if it completed, the observed metadata (msrc, mtag, mcount)
- collective `c`: name, comm, ordinal on that comm; the k-th collective on a comm across all
  ranks forms one match set `cmatch(C)`

`r accepts s` iff dst(s) = rank(r), comm agree, src(r) ∈ {ANY, rank(s)}, tag(r) ∈ {ANY, tag(s)}.

Operations on `MPI_PROC_NULL` return at once and are no objects of the model: sends, receives,
probes (before 22 Oct 2026 a probe of `MPI_PROC_NULL` was loaded as an `ANY_SOURCE` probe) and
the `MPI_Mrecv`/`MPI_Imrecv` of the message such a probe returns.

Creating and freeing communicators. The constructors and `MPI_Comm_free` are collective (MPI
4.1 §8.4), and a member may have to wait in one until the others have entered it:
`MPI_Comm_split`'s result depends on every member's colour and key, and Open MPI and MPICH agree
on the new context by an allreduce; the standard leaves the rest open. Each such call is a collective
`comm_<call>` in the sequence of collectives of the communicator it is collective over: the
parent's (split, split_type, dup, idup, create, cart_create, cart_sub, graph_create,
dist_graph_create and its adjacent form, intercomm_merge), the result's for the two that only
its members call (create_group, intercomm_create, over both groups), and the freed one's. Its
shape is unknown: a barrier in the graph, the horizon (rule 4) and the explorer, and no edge
of the graph of guaranteed edges. That is the sound direction for acceptance: the barrier only
adds constraints, and a schedule in which the creation synchronises is an execution of an
implementation that synchronises less too, since delays are arbitrary; a deadlock claim never
rests on it (a rank cut at a creation is not one at which a contained deadlock stops). An
`MPI_Comm_idup` is a nonblocking collective from its call to the completion of its request. A
trace of the tracer before 22 Oct 2026 (format version 1) has no record of the idup's call,
and the collective is placed at the completion, after its real issue, which constrains more;
nor does it have a record at a member that obtained `MPI_COMM_NULL`, so a split, split_type,
create, cart_create or graph_create cannot be placed at every member, and such a trace counts
as incomplete (observed findings only). Before 22 Oct 2026 creations were side records with no
synchronisation, and an alternative could need a rank out of a split before another had
entered it (`C_CommunicatorCreation`).

The observed matching `M₀` is reconstructed offline: receives per rank in posting order, each
takes the earliest unconsumed send from (msrc → rank, comm, mtag). Non-overtaking makes this
exact (`trace._reconstruct_observed`). A send whose cancellation succeeded never reached its
destination and takes no part in it (before 22 Oct 2026 it did: a receive was paired with the
withdrawn message, and the message it really took became an orphan).

## 2. Alternative matching and its feasibility

An alternative matching `M'` is a partial injective map receives → sends with `r accepts M'(r)`.
Buffering threshold `B ∈ ℕ ∪ {∞}`: a send with bytes > B completes only once matched.

`M'` is **feasible at B** (`feasible.check`) iff, over the kept prefix `H` (section 3):

1. **injective**: no send consumed twice;
2. **non-overtaking (sender side)**: if `M'(r) = s`, every earlier send `s'` from the same
   (src, dst, comm) that `r` accepts is matched to a receive at dst posted before `r`, and that
   match comes first: edge `m(M'⁻¹(s'), s') → m(r, s)`;
3. **receiver order**: every receive `r'` at dst posted before `r` that accepts `s` is matched
   (to something other than `s`);
3'. **receiver order on matches**: such an `r'` is matched before `r` takes `s`: edge
   `m(r', M'(r')) → m(r, s)` (MOPPER's "conditional matches-before", stated on matches);
4. **acyclic**: the constraint graph on `H` has no cycle. Its nodes are `issue(e)` and
   `complete(e)` for the operations of `H` and a **match node** `m(r, s)` for every pair of
   `M'` whose receive is posted and whose send is issued in `H`. A blocking receive is matched
   in its own call, so its completion node serves as its match node (reachability is the same);
   a nonblocking receive has a node of its own, since its wait comes later. The edges are
   - program order: `issue(e) → complete(e) → issue(next)`;
   - match: `issue(r) → m`, `issue(s) → m`, `m → complete(r)`;
   - rendezvous: `m → complete(s)` when the send's request completes only once matched:
     `ssend`/`issend` always, `bsend`/`ibsend` never, otherwise bytes(s) > B; ready-mode sends
     add `issue(r) → issue(s)`;
   - order: the edges of 2 and 3'. They are built from the latest earlier member of each
     envelope class that accepts `s` (source `rank(s)` or ANY, tag `tag(s)` or ANY) and the
     latest earlier send of each tag of `s`'s channel that `r` accepts; within a class each
     member accepts what a later one accepts, so the order reaches the rest of the class
     through the members' own pairs (`Trace.earlier_competitors`, `Trace.earlier_sends`); a
     receive withdrawn by a successful cancel orders its cancel before the matches it would
     have taken (§2b, cancellation);
   - collectives, by shape: barrier-like (barrier, allreduce, allgather(v), alltoall(v/w),
     reduce_scatter) all-to-all; bcast/scatter(v) root → others; reduce/gather(v)
     others → root; scan/exscan i → j for i < j; a neighbourhood collective (MPI 4.1 §8.6)
     each in-neighbour of the member in the communicator's topology → the member, from the
     sources the tracer records (`srcs`; without them, a barrier). Unknown collectives are treated as barriers,
     which is sound for feasibility claims but *not* for deadlock claims (the family-②
     report uses guaranteed edges only);
   - probes: `issue(seen) → complete(probe)` for the send the probe observed, and the order
     edges of 2 and 3' into `complete(probe)`: the matches of earlier receives of the rank that
     accept `seen`, and of earlier messages of its channel that the probe accepts, come first.
   Collectives of a root shape without a recorded root synchronise everyone, as in the horizon
   and the explorer.

Why match nodes. Matching order binds the *match* of the later receive, not a completion. With
the order edges attached to `complete(r)` (as before 20 Oct 2026), two shapes were accepted
that MPI cannot produce: a pending nonblocking receive overtaken by a later one, and a
rendezvous send matched after its own completion (the counterexamples under T1 below, now
`C_MatchNodes` in `analysis/tests/test_checker.py`).
Matching-order obligations (2, 3, 3') are evaluated for every receive *posted* inside `H`,
whatever its completion index: MPI decides matching at posting time. Operations that never
completed in the observed run (blocked calls, unwaited requests) contribute program-order nodes
only. Conditions 1–4 are evaluated at the breakpoints {0} ∪ message sizes ∪ {∞}: the report
prints the feasibility profile, bisected between the two ends by theorem T2 (§2b) and judged
at every breakpoint on request (`--full-profile`, the differential).

Cost. The generic check (`feasible.check`) builds the closure and the graph from scratch,
O(n + m) per alternative and threshold; it is the reference. The fast checks
(`stretto.fast`) answer the same questions for single-change alternatives from indexes:
the closure runs as a worklist over ranks, where a cut on one rank finds the earliest
receive, rendezvous sender, collective or probe it drags along by a suffix-minimum query on
a per-pair-of-ranks list, O(P log n) per lowering of a rank (and a scan of the rank's later
collectives, in which a member stays until its own issue of a group is cut, since a
nonblocking collective issued later can complete earlier; before 22 Oct 2026 a member left
the scan at the first completion it lost, and the other group of an intercommunicator was not
scanned, `C_CollectiveRule`). Those lists name the competitor of a pending receive by the message each later
receive took in the run, so the changed receive, which now takes another message, is looked up
apart: per envelope class, the earliest receive left pending by the cut among the receivers of
the removed sends (`Indexes.r6c`), which deprives the changed receive if it is posted before it
and accepts the new message. Before 22 Oct 2026 the fast check missed that case and accepted a
steal that MPI cannot produce, with a pending Irecv(ANY, tag 1) before a blocking Recv(ANY,
ANY) that steals a tag-1 message (`C_RematchedCompetitor`). Matching order follows from the
kernel that enumerated the candidate (the send is the earliest unconsumed one of its
source), so only the receives of the changed rank are looked at; and, for a steal at a
*blocking* receive, acyclicity reduces to reachability queries on the observed graph of the
threshold, answered by vector clocks computed once per threshold (match nodes carry no
timestamp of their own, like hubs; a row of the clock is stored only where a predecessor on
another rank joins, and the nodes between two joins share it). The worklist takes the rank
whose first removed record is earliest in the Lamport times of the observed run at B = ∞
(`Indexes.lamport`): a removal makes the operations that need the removed one lose their
completion, and those come later, so a rank is usually processed once, at the cut where it
ends, and a closure costs O(P² log n). The order is a heuristic, not a bound: rule 6 cuts at
a receive's posting and rule 2 at the call of the wait that completes a receive, which can
precede the removed send in that order, so a rank can be processed again, up to once per
record. Nor is O(P log n) a bound on one processing: the scan of rule 4 can visit every later
collective of the rank, with all its members, and when the competitor a suffix query names is
re-matched, dropped or the changed probe, rule 6 judges each pending receive of the suffix
alone. The worst case proved is therefore quadratic in n per closure, and O(P log n) per
lowering, O(P² log n) per closure in Lamport order and O(n P log n) per closure are what the
measurements below show, not bounds (theorem T4). Taken last in first
out, as before 22 Oct 2026, the closure of a probe of AMG's trace processed each rank 4.0
times on average at 16 processes, 5.5 at 32 and 7.7 at 64, so that its cost grew with the
trace (5, 27 and 190 ms); in Lamport order each rank once (2, 7 and 34 ms). The greatest
fixpoint does not depend on the order (the appendix's lemma on the worklist); only the reason
recorded first for a rank does, so a closure that records the single-path hangs (the observed
run's verdict) keeps the old order and its texts. Rule 1 cuts the rank right after the receive, so the
only kept successor of the new match is the completion of a rendezvous send, and a cycle
exists iff that completion reaches one of the match's predecessors: the receive's issue or
the match nodes of its order edges. Reachability in the observed graph over the whole trace
over-approximates reachability in the alternative's graph minus the new match, so the test
is sound (it may reject an alternative the generic check accepts). Steals at nonblocking
receives, whose match has later receives of the rank as successors, and swaps go to the
generic check, at every breakpoint, since T2 does not cover them. Since 29 Oct 2026 that
profile shares its work between thresholds (`feasible.check_profile`): B enters the generic
check only through `send_blocks`, in rule 3 of the closure and in the rendezvous edges of the
graph, so the closure, which records the sends whose blocking it asks about, takes the same
steps at every threshold at which each of them blocks as it does at the first, and over such a
run of thresholds the graph keeps its nodes and only loses rendezvous edges as B grows. A run
is judged with one closure and one graph search at its least threshold, and, if that graph is
cyclic, at its greatest and by bisection between. The verdicts are those of a check at each
threshold (`C_CheckProfile`); on a SuperLU_DIST trace of 7 403 records with 431 steals at
nonblocking receives over 57 breakpoints, the analysis went from 1 072 s to 24 s. Since 1 Dec
2026, on a trace of one chain per rank, the closure is not repeated per run either: it is
closed at the greatest threshold and continued downwards (`horizon.compute_cuts`). A send that
blocks at B blocks at every smaller threshold and every rule is monotone, so the greatest
fixpoint at a threshold lies below the one at the next greater threshold, and the worklist
reaches it from there by firing rule 3 at the sends that start to block; the work over all
thresholds is that of one closure. The checks before the graph run once per horizon, and a
graph is not built when the vector clocks of the observed run at its threshold show it acyclic
(`feasible._acyclic_by_clocks`): for an alternative that changes one pair, every edge outside
the new match node is an edge of the observed graph, so a cycle must leave that node and
return to it, and the clocks say whether any of its successors reaches any of its
predecessors. An alternative's indexes are the observed matching's, corrected at its changed
receives (`matching.observed_index`). NPB MG 2.4.1 (class S, MPICH) at 16, 32 and 64
processes took 36, 176 and 958 s before and 4.3, 12.5 and 45 s after (focs, median of three),
with peak memory 90, 160 and 310 MB before and 104, 237 and 667 MB after (the clocks), and the
same reports. Collectives enter the graph
through hub nodes, 2P edges each. Preparation is O(n log n) per trace and O((n + m) P) per
threshold. The fast check is a separate algorithm, and nothing proves it equal to the generic
check, for which the theorems are proved; what supports it is a comparison of the two. The
tests compare their verdicts, and horizons where they accept, on every alternative of every
traced idiom and of the module's traces, and on random runs drawn with the shapes on which
the fast check was found wrong on 22 Oct 2026 (`C_FastEqualsGenericRandom`: Irecvs that a
message sent later reaches, ANY_TAG receives after them, swaps, nonblocking collectives waited
out of issue order, probes). The report also confirms each acceptance of the fast check with
the generic check, on traces of up to 1 000 records and on any trace with `stretto analyze
--cross-check`; a disagreement is reported and the generic verdict used
(`report._profiles_fast`). The corpus programs, the idioms and E6's programs are below that
size; on HYPRE 2.10.1's trace at 8 processes (about 6 900 records) the cross-check makes the
text report about nine times slower and the full profile forty times. (Relation to POPL'26 Thm 1.9: with rf fixed and every channel synchronous,
consistency is acyclicity of the send-receive graph; MPI's per-pair single-producer queues
keep it linear for mixed regimes.)

Probe closures in a chain. The fast check of a probe alternative (p, s) splits it in two. The
horizon is the closure of the observed matching with rule 1 cutting p's rank right after p,
in which p itself is exempt from rules 5 and 6, since it reports s and not the message it saw
(`Observed.closure(changed_probes=[p])`); it does not depend on s. Before 22 Oct 2026 the
exemption held where a pending receive is judged alone but not in the suffix-minimum query over
the receivers of a cut rank's sends, which named p by the message it saw, so the probe's own
closure could cut p where the generic check keeps it (completeness only;
`test_probe_closure_exempts_the_probe_in_the_suffix_query`). What does depend on s is
judged on that horizon, per alternative (`Observed.check_probe`): p is kept, s is issued
inside the horizon, no earlier receive of p's rank without a message accepts s, and no earlier
receive that accepts s has lost its message to the horizon (it would stay pending and take s:
rule 6 for s's envelope, which the generic check builds into its closure). The closure part is
shared between the probes of a rank. Write F_c for the rules with rule 1 cutting at c, without
the exemption; F_c is deflationary and monotone (appendix, lemma on the worklist), and for
c1 ≤ c2 on one rank F_c1 ≤ F_c2 pointwise, as cutting earlier only adds a target. Every
fixpoint Z of F_c1 then satisfies Z = F_c1(Z) ⊆ F_c2(Z), so it lies below gfp(F_c2), and
gfp(F_c1) is the greatest fixpoint of F_c1 below min(c1, gfp(F_c2)): the worklist reaches it
from that prefix, and as F_c1 and F_c2 differ in rule 1 only, the only work left is the new cut
and what it removes. The report takes each rank's probes last to first
(`report._profiles_fast`), so each closure continues the previous one
(`Observed.probe_closure`): on AMG's trace a chained closure processes 3.8 ranks on average at
16 processes, 4.7 at 32 and 5.7 at 64. A rank whose cut moved by at most 2P records since it
was last processed has those records taken one by one, the rules applied to each, instead of
the suffix-minimum queries over its whole removed suffix, whose earlier part was applied
before. A chained closure equals the probe's own exempt closure whenever it keeps p: the
exemption drops only rule instances that target p, which then did not fire, and since every
condition of a rule says that some event is not in the prefix, they do not fire on the exempt
closure either, which contains the chained one; so each is a fixpoint of the other's rules.
When the chain cuts p, the probe's own closure is computed instead (on AMG's traces at 16, 32
and 64 processes, at B0 and at B = ∞, the chain never cut a probe; on random runs it does below
B0, where the observed run is not realisable). Along a chain the cut of each rank only
decreases, so the closures of all the
probes of a rank together lower each rank at most once per record, n lowerings per rank and
threshold, against that many per probe for unchained closures in the worst case (each at the
cost of one processing, O(P log n) as measured, more in the worst case: see the cost
paragraph above). Tests:
`closure_orders_agree` on the idioms, the module's traces, E6's random programs and random runs
with many probes per rank (`C_ClosureOrderRandom`), and `test_probe_chain_that_cuts_the_probe`.

Pruning. `matching.candidates_full` drops a kernel head s of a wildcard receive r when the
completion c(r) reaches issue(s) in the observed graph at B = ∞ (`observed_hb`, or the vector
clocks of `fast.Observed`): an execution with r ← s has issue(s) → m(r, s) → c(r). The observed
graph stands in for the alternative's, so the path may not use an edge the alternative drops,
those of the pairs (r, M₀(r)) and (r₂, s), r₂ the receive that took s in σ. As the observed
graph is acyclic, an edge into or out of m(r₂, s) follows issue(s) and lies on no path into
it, and one at m(r, M₀(r)) precedes c(r), except at a blocking r, where m(r, M₀(r)) is c(r)
itself and the path's first edge may be dropped. That leaves the ready-mode edge
issue(r₂) → issue(s), which the alternative replaces by issue(r) → issue(s): for a ready send
matched in σ the query asks whether c(r) reaches the program-order predecessor of issue(s)
(`matching._follows`). A pair pruned so is one the check rejects at every threshold. Every
later edge of the path is an edge of the alternative's graph whose source the horizon keeps
whenever it keeps the target (rules 2–7 are written so), and the first leaves c(r) for a node
the horizon removes: the next record of r's rank, a later receive or probe there (rule 1), or
the completion of M₀(r) as a synchronous send that now has no receive (rule 3). So the horizon
removes issue(s) and the witness is cut; with read bounds (rule H1') the path can lie inside the
horizon, and then it closes a cycle with issue(s) → m(r, s) → c(r). Before 22 Oct 2026 the
query did not set the ready edge aside: E8b found a steal of a ready send that the check
accepts and the explorer realises pruned (synthetic program 037; `C_PruneOnKeptEdges`, and
`C_EnumerationComplete` over E6's programs).

Ready sends. MPI 4.1 §4.4 lets a ready-mode send start only once its matching receive is
posted, and the model says so of the receive the send is matched to: the edge
issue(r₂) → issue(s) and rule 7. Before 22 Oct 2026 the explorer was looser: it raised
rsend-no-receive only when no posted receive accepted the send at its issue, so a ready send
issued while a wildcard that accepts it was pending, then taken by a receive posted later, was
correct to it (E6's synthetic program 017: the pending Irecv(ANY, ANY) takes the sender's
earlier message). Such executions can realise a pair the check rightly rejects, and can hide an
accepted pair that no correct execution realises; E6's generator also drew its traces from
them. The explorer now keeps with each pending ready send the receives posted at its issue that
accept it and checks the receive that takes it at the match, where that receive is first known
(deciding at the issue would need a guess of which receive will take it, one more branch per
send); a send that keeps no such receive, because each took another message or none was
posted, is erroneous whatever follows, and so is one that nothing takes by the end of the path.
E6 and E8b count an execution only if every ready send is correct in it that the alternative's
horizon keeps or that must be issued before a pair they compare is matched (such a pair lies
beyond the horizon when the check rejects the alternative; `model_executions` in
`experiments/e6_checker_vs_explorer.py`); any other ready send is not the claim's business.
Tests `C_ReadySendBeforeItsReceive` and `T14_ReadyMode`.
A recorded run whose every execution with the observed matching posts r₂ after issuing s (over
guaranteed edges at B = ∞, the graph without ready edges reaches issue(r₂) from issue(s)) did
issue the ready send before its receive; Open MPI and MPICH usually deliver such a send, so the
run may finish. Its observed graph is cyclic at every threshold: theorem T2 has no B0, the
pruning no acyclic graph to argue on, the fast checks no vector clocks. The report states an
observed finding of class 2-ready, or one for a set of ready sends whose edges close a cycle
together and of which at least one is erroneous, and predicts nothing else
(`matching.observed_ready_errors`). Before 22 Oct 2026 it failed there with a ValueError; on a
graph cyclic for another reason `fast.Observed.reaches` now answers by search, as `observed_hb`
does.

## 2b. Theorems

Statements in the form of *Soundness of Predictive Concurrency Analyses* (OOPSLA'25): a trace,
a class of programs consistent with it, and a claim about every program of the class. Each
theorem names the test that exercises it; the proofs are sketched here and written out in the
paper.

**Programs consistent with a trace.** A program gives each rank a function from the results
its calls have returned so far (request handles, statuses with source, tag, count and data,
test and probe flags, Waitany indices, cancel flags) to its next MPI call. A program P is
consistent with trace σ on a prefix H (one prefix per rank) if, for every rank and every record
k of that rank in H, P's function applied to the results σ records for that rank's records
0..k-1 yields record k's call. The single-path program SP(σ) issues σ's calls whatever they
return. L1 makes no assumption beyond consistency on H. (The earlier wording, "every execution
that reaches the same calls continues to issue them", was circular; audit of 20 Oct 2026.)

Premises of every theorem below, stated because the proofs use them: message delays are
arbitrary (any interleaving the matching rules allow is an execution); a Waitany or Waitsome
may return any completed request; a send that does not block at B completes at once
(unbounded buffering below the threshold); collectives synchronise by their shape and do not
depend on B; no cancel of a send succeeded in σ, and the successful cancel of a receive took
effect at its call (below, cancellation); and σ records every communication call of the run.

The report enforces the last premise as far as the trace shows it, and states observed findings
only (with a note that names the reason) when it fails: a call the tracer marks `unmodelled`
(one-sided windows, persistent neighbourhood collectives, dynamic processes, generalised requests, MPI-IO,
whose collective calls synchronise and whose library communicates underneath, unless traced with
`STRETTO_MPIIO=coll`, which records them as barrier-shaped collectives (threads.md §18), and the MPI-4
calls it does not model: large-count, partitioned, sessions, Isendrecv,
Intercomm_create_from_groups; the tracer probes the MPI library for them rather than trusting
MPI_VERSION); a rank without a trace file; a receive that took a
message no send in the trace matches (a sender the tracer did not see, such as a Fortran
library under Open MPI, which calls `PMPI_*` directly); and the tracer's message table
overflowing, which leaves the receives of probed messages without their envelope. A
collective that lacks only ranks without a trace file is then not an observed `2-collective`
error either: the trace is incomplete, not the program. Before 22 Oct 2026 the last three only
added notes, and predictions were made on a happens-before relation with message edges
missing (`C_IncompleteTrace`). The report's status names the reason: `degraded:` with
`unmodelled`, `missing-ranks`, `unmatched-completions`, `tracer-overflow` or `creation-unknown`.

Cancellation. A cancel that failed changed nothing, and it fails in every alternative execution
too, since an implementation may always let a cancel fail (MPI 4.1 §4.8.4). A receive whose
cancel succeeded (its completion reports `MPI_Test_cancelled` true) is modelled since 29 Oct
2026: it is posted at its record, withdrawn at its `MPI_Cancel` and matched to nothing, in the
run and in every alternative (`Trace.withdrawn`; it is never a candidate either). While it is
posted it takes any message it accepts before a receive posted after it, and no probe reports
such a message (MPI 4.1 §4.5), so a pair `(r, s)` whose receive or probe is posted after the
withdrawn receive `w`, before its cancel `c`, with `w` accepting `s`, gets the order edge
`complete(c) → m(r, s)` (a probe: `→ complete(probe)`): `r` takes `s` only after the cancel. A
receive or probe that completes before the cancel then closes a cycle, and one completed after it
is accepted. When the horizon cuts the rank before `c`, `w` stays posted over the kept prefix and
counts as a receive without a message for conditions 3 and the probes (the run's own matches of
the rank are then checked too); a contained deadlock counts it as a posted receive. The edge
rests on a premise: the cancel takes effect at its call (Open MPI and MPICH withdraw a pending
receive inside `MPI_Cancel`), which is why it is no guaranteed edge (`strong_only`). The
single-path explorer and the L2 twins have no cancel, and are skipped on such a trace
(`explorer-skipped`).

The tracer records the outcome where it can: at the completion call that returns the request
(the status's cancel flag, as before); at an `MPI_Request_free` of a cancelled receive, which it
replaces by a wait (local for a cancelled operation) to read that flag; and at `MPI_Finalize`,
for a cancelled receive the program never completed (Swift/T's ADLB cancels its pre-posted
`Irecv(MPI_ANY_SOURCE)` at shutdown, `sync.c:208-211`, and leaves them), by one `MPI_Test` and a
`cancelstatus` record. A cancel whose outcome the trace still lacks (older traces, a test at
finalize that found the receive incomplete) and a successful cancel of a send (a message
withdrawn after it was issued, which a receive posted before then may have taken) stay outside
the model: the report gives observed findings only (`degraded: unmodelled`). Before 22 Oct 2026
cancelled operations were simply left out of the competitors and of the channel order, which
accepts steals that MPI cannot realise (`C_Cancellation`).

**Theorem T1 (soundness of the L1 check).** Let M' be a matching, R* the receives whose match
differs from M₀, and H the kept prefix of §3 for (M', R*, B). If `feasible.check(σ, M', R*, B,
L1)` accepts, then for every program P consistent with σ on H there is an execution of P at
threshold B in which every operation of H is issued and whose matching agrees with M' on every
receive *judged* by H: a receive posted inside H that M' leaves unmatched, or whose M' message
is issued inside H (a match is decided once message and receive are both present, so a
nonblocking receive whose wait lies beyond H is judged all the same), but for the receives rule
6 deprived (§3), whose match is left open.
*Sketch.* The constraint graph on H is acyclic, so it has a topological order; replay the
operations of H in that order. Program order is respected by construction. Every delivery edge
`issue(s) → complete(r)` puts the send before the receive's completion; the matching-order
conditions 1–3' make each kept receive, when it completes, the earliest posted receive at its
rank that accepts the message and the message the earliest unconsumed one of its source that
the receive accepts, which is exactly MPI's matching rule (§4.5 of the standard: non-overtaking,
per communicator and source), so the MPI library has no choice but M' on the judged receives;
the obligations are evaluated for every receive posted inside H, which is why the claim can
cover receives that complete beyond it; rule 6 removed every receive that a pending receive of
its rank would have deprived of its message, so no kept receive is served out of posting order
(E6 found this gap on a synthetic trace before the rule existed: a pending Irecv from ANY/ANY
followed by a specific receive whose message the Irecv accepts). Rendezvous edges
`issue(r) → complete(s)` put each blocking send's completion after its receive is posted, so no
send of H blocks forever; the closure (rules 2–7) removed every operation whose completion H
cannot guarantee, so the order contains no completion the library would withhold. Consistency
with σ on H means P issues the operations of H in that order. Tests: `CheckerSoundness` (every
accepted alternative of every traced idiom is realised by the explorer) and E6 on the corpus
traces and on synthetic traces; evidence so far: 0 unsound pairs.

*Deprived receives* (rule 6 at a nonblocking receive x, since 26 Oct 2026). Before then rule 6
removed x's posting and everything after it. That was more than needed: the call that posts x
returns a request and nothing else, and the rank reads x's result only at the record that
completes x (a wait, a successful test or request query), so the records between x's posting
and its completion are issued by every program consistent with σ whatever x takes. The
refinement keeps them and leaves x's match open. The argument of T1 then needs three facts.
(i) x takes nothing a judged receive needs: a message of a judged receive posted before x goes
to that receive, which was posted first (matching order on the receiver's side, rule 3'); a
message of a judged receive r3 posted after x that x accepts is impossible, since rule 6 applied
to x, which is pending, deprives r3 (nonblocking) or cuts it (blocking), so r3 is not judged.
(ii) x's own message s is claimed by nobody: its rendezvous completion is removed (rule 3) and
a ready s is removed (rule 7), since x may not take it. (iii) A judged receive or kept probe of
x's rank that takes or reports a later message of s's channel, and accepts s, has an
obligation: s must be matched before it, and only a pending receive, which may take another
message, could take s. The matching order is therefore checked on M' without the deprived
receives (`feasible.check`): conditions 2 and the probe order then reject such an alternative,
since s has no receive. The deprived x itself is no witness: the changed receive, and the
receive a test flip or completion-order alternative completes, must keep their message
(`witness_kept`, `must_match`). Which receives end up deprived depends on the order of the
closure's steps only for receives that a later step cuts at or before their posting; the
closure keeps the deprived receives still posted (`horizon._posted_only`), and the deprivation
is antitone in the prefix, so the greatest fixpoint is unique as before. The fast checks apply
the same rule (`fast.Observed.closure`, `deprive`) and leave to the generic check every
alternative whose horizon deprives a receive of a message issued inside it (obligation (iii),
which their indexes do not answer: `Observed._orphaned`), and the observed run's single-path
verdict whenever a receive is deprived. Motivation: Cabana's CommunicationPlan (PR 835), where
the round-1 wildcard receive that takes a round-2 id was rejected at L1 because rule 6 cut the
sender's later round-2 Isends at its second round-2 Irecv (`C_DeprivedIrecv`). Rule H1' of the
read bounds had its example of an alternative H1 rejects and H1' accepts in this cut
(docs/firstread.md); with the refinement H1 accepts it too.

*Gaps found by the audit of 20 Oct 2026, all repaired.* (a) and (b) by the match nodes of §2
(regression tests `C_MatchNodes`); (c) by rule 6 over probes, rule 7 and the probe order edges
of §2, and by treating root-shaped collectives without a recorded root as barriers in the graph
(`C_ProbesReadyRoots`).
(a) The 3' edges of an unchanged pair are read from the observed matching
(`Trace.rs_edges_observed`): when a nonblocking wildcard r is re-matched, a later receive r3 of
the same rank keeps `issue(M0(r)) → complete(r3)` instead of `issue(M'(r)) → complete(r3)`.
Counterexample: A: Irecv r(ANY); Recv r3(ANY); Send x→C; Wait r. C: Recv x; Send sC→A.
σ: r←sB, r3←sD, sC unmatched. r←sC is accepted, yet MPI gives sD to the pending r.
(b) A 3' edge ends at `complete(r)`, but a rendezvous send is matched before its own
completion. Counterexample: A: Irecv r1(ANY); Irecv r2(ANY); Waitall. C: Send sC→A (4 KB);
Send x→B. B: Recv x; Send sB→A. σ: r1←sB, r2←sC. At B = 0 σ is unrealisable, yet
`observed_feasible_at(t, 0)` holds. The repair is a match node m(r, s) per pair, with
`issue(r) → m`, `issue(s) → m`, `m → complete(r)`, `m → complete(s)` when s blocks, the order
edges between match nodes, and 3' recomputed from M' for every receive posted after a changed
one. (c) Rule 6 does not cover probes and Mprobes; a ready send whose receive is cut is kept;
root-shaped collectives without a recorded root get no edges in `build_graph`, while the
horizon and the explorer treat them as barriers. The E6 generator cannot produce (a) or (b):
it has no ssend, rsend, probes or Waitany, and never sends after a receive within a round.

*What T1 does not cover: the fast check.* T1 is a statement about `feasible.check`. The report
judges steals at blocking receives, probe alternatives and completion-order alternatives with
`stretto.fast`, whose horizon is meant to be the same closure; that is tested, not proved (§2,
cost). The audit of 22 Oct 2026 found it different in four ways, all repaired: it accepted a
steal that a pending receive, posted before the changed one and left without its message,
would deprive (`C_RematchedCompetitor`; an L1 claim no execution realises); its rule 4 kept
completions of nonblocking collectives waited out of issue order, and of the other group of an
intercommunicator (`C_CollectiveRule`; a horizon too large, and an acceptance the generic check
rejects); the closure of a probe alternative cut the probe where the generic check keeps it
(completeness only); and the report of an observed run failed when rule 6 deprived a probe
under the single-path assumption. Random runs with these shapes (`C_FastEqualsGenericRandom`)
find each of them, and the report now confirms the fast check's acceptances with
`feasible.check` on traces of up to 1 000 records and with `--cross-check`. Above that size,
and without the flag, an alternative the report states rests on the fast check agreeing with
the generic one, which is evidence, not a theorem.

**Theorem T2 (monotonicity in B).** Let B0 be the least threshold at which the observed
matching is feasible. If a single-change alternative M' (one wildcard receive re-matched, §2)
is feasible at B ≥ B0, then it is feasible at every B' > B, and the kept prefix at B' contains
the kept prefix at B.

*Hypothesis added after the audit of 20 Oct 2026.* Below B0 the statement is false. An
alternative can be feasible at B = 100: rule 3 cuts a rank whose 150-byte send lost its
receive, and with it a later head-to-head 400-byte exchange. At 200 the exchange is kept and
cyclic, so the alternative is infeasible, and at infinity it is feasible again. The step
"acyclic because σ happened" below holds only for B ≥ B0. The report already states intervals
over the thresholds at which the observed run is realisable (`realisable` in
`report.analyze`), so its output follows the corrected statement. Since 21 Oct 2026 B0 is
taken over every edge of the observed graph, the probes' reports and collectives of unknown
shape included, as the proof needs; the 2-buffering finding keeps the guaranteed edges only,
so its threshold can be lower than B0 (a probe that waits for a message whose sender is
blocked in a rendezvous send is one case). Three gaps remain. The
bisection guard (`_profiles_fast`) catches only "feasible at 0, infeasible at infinity". The
cut on the changed rank is not the same at every B when the changed receive is nonblocking:
receives posted after it become judged as B grows. And swaps re-match two receives, so they
are not single changes.
*Sketch.* A send blocks at B' only if it blocks at B (`send_blocks` is antitone in B), so rule 3
removes at B' a subset of what it removes at B; rules 1, 2, 4, 5 and 6 do not mention B and are
monotone in the prefix (rule 6 fires on a receive whose send is removed, and removal only
shrinks as B grows); the closure is the greatest fixpoint, hence H(B) ⊆ H(B'). Matching
order is evaluated per kept receive and does not mention B. On the changed receive's rank the
cut comes from rule 1 and is the same at every B, so the receives judged there are the same;
a receive kept only at B' lies on another rank, where M' coincides with M₀, and its obligations
(earlier sends of its source, earlier receives of its rank) involve only operations on which M'
and M₀ agree, so they hold as they held in σ. The graph at B' over H(B') has the edges of the
graph at B over H(B), minus rendezvous edges that disappear, plus edges among and into
H(B') \ H(B); a cycle at B' cannot lie within H(B) (a subset of an acyclic graph) and cannot
enter H(B) from outside (a node of H(B) has all its predecessors in H(B): that is what the
closure computes), so it would lie in H(B') \ H(B), where every edge is one of σ's own
constraints, acyclic because σ happened. Tests: `CheckerSoundness.test_*_monotone_in_B` (full
profile monotone, bisection equal) and E2 (profiles that are not monotone: 0 on 516 traces).
Consequence: for single-change alternatives the bisecting profile is exact and the full one is
unnecessary; the report therefore profiles each alternative at the two ends of the range and
bisects between them (`stretto analyze --full-profile` judges every breakpoint and is the
differential: equal on all 516 traces). Whether the statement extends to arbitrary M' is open
(an operation newly kept on a rank where M' differs from M₀ could carry a new obligation), so
two-change alternatives are profiled at every breakpoint.

**Corollary T2' (the other profiled items).** The report also bisects three profiles that are
not receive alternatives, and the same argument covers them. The observed run itself (M' = M₀,
no changed receive: the cut and the order obligations are those of σ at every B, and only
rendezvous edges disappear as B grows). A probe alternative (§3): the one edge
`issue(s) → complete(p)` replaces `issue(seen) → complete(p)`; neither mentions B, and a send
issued inside H(B) is issued inside H(B') ⊇ H(B). A completion-order alternative (§3): the cut
after the wait record is rule 1, independent of B, and the added edge does not mention B. A
flag flip (§3) is a probe alternative whose probe saw nothing in σ (or, unflipped, reports
nothing), and a test flip a completion-order alternative: the same argument holds. Each
profile is therefore monotone in B and its bisection exact. Evidence: the bisect-versus-full
differential on the 516 traces and on AMG (3 263 probe alternatives, identical findings);
E2's full profiles cover the observed run and receive alternatives, not probes, so for probes
and completion order the differential is the only measurement. Should a profile ever come out
feasible at B = 0 and infeasible at B = ∞, `report._profiles_fast` judges it at every
breakpoint and the report says so in a note, so a counterexample cannot pass as an interval.

**Proposition T3 (deadlock predictions are not monotone).** The set of thresholds at which a
predicted deadlock occurs is neither upward- nor downward-closed in general: idiom 03
(head-to-head exchange) deadlocks below 400 bytes and not above; the loop races of MBI deadlock
under the stolen match only when the stolen message is buffered (B ≥ 4), since below that the
steal itself is infeasible. Both are witnesses, no proof needed. Each witness set is itself an
interval; an earlier wording claimed "not an interval", which they do not show.

**Theorem T4 (cost).** Let a trace have n records, an alternative matching M' (|M'| ≤ n),
P ranks, w wildcard receives of which w_q on rank q, at most T tags on any channel that an
ANY_TAG receive reads, and k distinct message sizes. Then
(i) the candidates number at most w·P steals (the non-overtaking kernel: per wildcard receive
and source, only the earliest send no earlier receive has taken) and at most Σ_q w_q(w_q−1)/2
swaps (a swap exchanges the messages of two wildcard receives of one rank, so each unordered
pair gives at most one);
(ii) one check of one alternative at one threshold (`feasible.check`) takes
O((n + |M'|·T) log n) time: the horizon closure is a worklist in which each record loses its
issue at most once and rule 6 costs one bisection (`horizon.compute_cut`), matching order costs
O(T) lookups per pair (`matching.matching_order_ok`), and the constraint graph has
O(n + |M'|·T) edges (a match node and at most four receiver-side and T sender-side order edges
per pair, P edges per collective through its hub), searched for a cycle in linear time;
(iii) a steal's profile over the breakpoints takes O(log k) checks from B0 on (T2); the profile
of a swap or of a steal at a nonblocking receive, which T2 does not cover, takes at most k + 2
closures and graph searches: one closure and O(log k) searches per run of thresholds over which
the sends the closure asks about keep their blocking (`feasible.check_profile`, §2, cost). On a
trace of one chain per rank, in L1 mode, the closures of a profile are one closure continued
over its thresholds, whose work is that of one check's (`horizon.compute_cuts`), and a search
is skipped where the observed run's vector clocks at the threshold show the graph acyclic.
The check is thus quasi-linear per alternative for any number of changed receives; what grows
with the number of changed receives is the number of alternatives, and the choice of which
receives to change is the problem that is NP-complete in general (MOPPER's), which this work
does not solve. The theorem is about the generic check, whose worklist takes records, not
ranks, and whose bound (ii) holds whatever the order. The fast check (`stretto.fast`), for
steals at blocking receives and for probe and completion-order alternatives, has no proved
bound of that form, and its equality with the generic check is not proved either: both are
measured (§2, cost: the tests, and the report's cross-check of its acceptances). It needs
O(n log n) preparation per trace and the vector clocks per threshold, O((n + m) P). A
lowering of a rank in its closure costs O(P log n) for the suffix-minimum queries, plus the
scan of rule 4 over the rank's later collectives, up to all of them with all their members,
plus, when the competitor a query names is re-matched, dropped or the changed probe, one
rule-6 lookup per pending receive of the suffix; the matching-order test of a steal reads the
wildcard and unmatched receives of the rank before the changed one. A lowering lands on a
record, so a closure is at worst quadratic in n. The bounds stated before 22 Oct 2026, O(P log
n) per lowering, O(n P log n) per closure (within a factor P of (ii)), O(P² log n) when each
rank is lowered once, which the Lamport order of the worklist makes the usual case (§2, cost),
and O(n P log n) per threshold for the chained closures of a rank's probes (§2, probe
closures), describe what was measured on AMG's traces (§2), not what holds in general.
*Sketch.* (i) by construction of `matching.candidates_full`; (ii) each rule of the closure is
evaluated at the start and then once per record whose issue it depends on, records lose their
issue at most once because cuts only decrease, and the cut states are ordered (index, issue
removed) < (index, issue kept), so the worklist reaches the greatest fixpoint that the
rescanning `compute_cut_fixpoint` reaches (tests `closure_equals_fixpoint` and the 503 corpus
traces); the order edges suffice by the chain argument of §2 (equal verdicts with the
scanning versions on 816 traces, 20 Oct 2026). The O(T) lookups per pair of matching order
include skipping the sends a matched Mprobe took from the queue before the receive: a rank's
receives and Mprobes take each queue's messages in order, so the latest earlier send no Mprobe
took is found in one step (`Trace.earlier_sends`); before 22 Oct 2026 it was found by a walk
back over the taken ones, O(n) per pair on a channel served by Mprobe and Mrecv
(`test_earlier_sends_skip_mprobed_ones_at_once`). Evidence of the practical cost: AMG at 8 ranks
(39 643 sends, 53 wildcard receives, 10 978 probes, 3 263 probe alternatives, about 260 message
sizes) 13.2 s and 0.56 GB on the second machine; Nekbone's communication suite at 8 ranks
(10.4 million records, 18 759 alternatives) 63 min and 33.3 GB (31.0 GiB), about 0.2 s per
alternative (`results.md`, E5 and E5b; measured before the changes of 20 Oct 2026, to be
remeasured).

**Lemma T5 (the single-path assumption is unsound on metadata-dependent code).** There are two
programs consistent with the same trace σ on the whole trace and a threshold B such that one
deadlocks at B under an alternative matching and the other has an execution at B realising it
that terminates. Idiom 01 (the reply goes to `MPI_SOURCE`) at B = 0 is the witness: SP(σ)
deadlocks, while the real program, written as its L2 twin, does not. Idiom 06 (a collective
guarded by `MPI_SOURCE`) is not a witness of this statement, since both programs deadlock
there; E3 records its single-path deadlock as not spurious, and nothing committed shows that
the mechanism differs from the program's. Consequence: an
L1+SP finding is a claim about SP(σ), never about the program; the report labels it so.

**Theorem T7 (deadlocks contained in the horizon).** Let M' be feasible at B with horizon H. A
set D of ranks is a *contained deadlock* if no rank of D is cut by rule 1, every rank of D stops
at an operation it issues but that nothing inside H can complete (no acceptable message issued
in H and not taken there, no acceptable posted receive still waiting, the collective's required
members missing), and every rank whose future operations could complete one of those operations
is in D or has terminated. Then for every program consistent with σ on H and on the operations
at which D stops, every execution given by T1 extends only to executions in which the ranks of D
never complete those operations.
*Sketch.* The ranks of D are not cut by rule 1, so the operations at which they stop are what
every consistent program issues; nothing H holds completes them, and the only ranks that could
are blocked in D or gone. Every cut descends from rule 1, so a contained deadlock needs a
changed rank that stops *before* its changed receive completes: a nonblocking wildcard receive
whose rank blocks on another operation before the wait. A blocking changed receive cuts its rank
right after it, and every rank that waits on that rank waits on an unknown continuation; such
deadlocks stay L1+SP or L2 claims. Implemented in `stretto.deadlock`, reported as class 1d at
level L1; tests `C_ContainedDeadlock`, and E6 checks every L1 deadlock against the explorer
(every execution with the changed match must deadlock).

## 3. Horizon as a causal closure (level L1)

Given `M'` and the set `R*` of receives whose match changed, the kept prefix `H` is the largest
set closed under (`horizon.compute_cut`):

1. for `r ∈ R*`: everything after `complete(r)` in its rank is removed (the payload and metadata
   differ; the trace does not determine the continuation); if r never completes in σ,
   everything after its posting is removed, since a later test of its request could now
   succeed. Rule H1' (`stretto analyze --reads`, `docs/firstread.md`) removes instead what
   follows the receive's read bound, the first record the program may issue after reading a
   result of r, computed from the program's sources;
2. a receive whose `M'` send is removed, or which has no `M'` send, does not complete;
3. a send with bytes > B whose receive is removed or absent does not complete; the receive is
   present when its *posting* is kept, since a rendezvous send matches a posted receive
   whether or not the receive's wait is kept;
4. a collective completes for a member only if the members its shape requires (§2: everyone,
   the root, everyone for the root, the members before it, its in-neighbours) issue it inside the kept prefix;
   otherwise that member's completion is removed;
5. a probe whose observed send is removed observes something else: the probe and what
   follows it are removed;
6. a receive posted inside the prefix whose `M'` send is not issued there (removed, or absent)
   stays pending through the prefix, so a later receive of its rank cannot take a message the
   pending one accepts (the standard's second non-overtaking clause, §4.5: the later receive
   "cannot be satisfied by this message if the first one is still unmatched"). A blocking
   receive is removed with what follows it; so is a later probe that reports such a message,
   since a probe reports what a receive posted at that point would take. A nonblocking receive
   is *deprived* instead (since 26 Oct 2026): it stays posted and loses its `M'` message, so
   that for the other rules it is a receive without a message (rule 2 removes its completion,
   rules 3 and 7 treat its message as one without a receive, and this rule applies to it in
   turn), and it is judged by nothing (`Verdict.deprived`; the matching judged is `M'` without
   it). The rule goes on past it to the later receives of the rank. The rule is what lets the
   claim cover receives that complete beyond the prefix: a pending receive competes for every
   message its rank gets;
7. a ready-mode send whose `M'` receive is not posted inside the prefix would be erroneous:
   the send and what follows it are removed.

A blocking send removed by rule 3 at its own record is still *issued*: the rank never gets
past it, but its envelope is visible to a probe. A probe alternative (`probe_alt`: the probe
observes send `s` instead of the one it saw) is feasible at B iff `s` is issued inside the
kept prefix, the probe is kept, and the graph with `issue(s) → complete(probe)` in place of the
observed probe edge is acyclic; a completion-order alternative (Waitany/Waitsome completing
another index) cuts after that record and adds `issue(s_j) → complete(wait)`. Both are
profiled over the breakpoints like receive alternatives.

**Flag flips** (since 26 Oct 2026). A poll's flag is a result, as a probe's message is, and a
polling loop branches on it. Before 26 Oct 2026 only probes that saw a message were re-matched,
so a race decided by when a polling `MPI_Iprobe` first returns true was outside the model
(HDF5 1.8.9's ph5diff, HDFFV-8003: the drain loop's `Probe(ANY, ANY)` meets a token return
only if an earlier polling Iprobe returned true). Three alternatives change a flag:

- *probe flip* (`matching.flip_candidates`): an Iprobe or Improbe p that returned false returns
  true with message s. For each source p accepts, s is the head of that source's queue among
  the messages p accepts that no receive posted before p took, no matched probe before p
  removed and no cancel withdrew (the non-overtaking kernel of probe alternatives), and that does
  not causally follow `complete(p)` in the observed graph (pruned as in §2: such a send is
  outside the horizon, which cuts p's rank right after p);
- *probe unflip*: an Iprobe or Improbe that returned true returns false;
- *test flip* (`matching.test_flip_candidates`): an `MPI_Test` or `MPI_Request_get_status` on
  the request of a receive r that returned false finds r complete, with its observed message
  s = M₀(r) (r completes later in σ, and s does not causally follow the call). Calls on several
  requests (Testall, Testany, Testsome) and tests of send requests are not flipped.

A flip of p at B is feasible (`feasible.check` with `changed_probes = {p}` and
`probe_alt = {p: s}`, or `{p: None}` for an unflip; a test flip as a completion-order
alternative, `changed_events` and `must_issue = [s]`; `fast.Observed.check_probe` and
`check_event`) iff, over the kept prefix H:

1. rule 1 cuts p's rank right after p: what the rank does after the other flag is not in the
   trace (a polling loop's other branch), and p is exempt from rules 5 and 6 (it reports s, or
   nothing, not what it saw);
2. p is kept;
3. for a flip to true: s is issued inside H (a blocking send cut at its own record counts, as its
   envelope is visible to a probe); no receive of p's rank posted before p that accepts s is
   pending through H, neither one without a message in M₀ nor one whose M₀ message is not issued
   in H (it would take s on arrival, and a probe sees only what a receive posted at its point
   would take: rule 6 for s's envelope); every earlier message of s's channel that p accepts is
   matched to a receive posted before p (the kernel), and the graph gets `issue(s) →
   complete(p)` and the order edges of conditions 2 and 3' into `complete(p)` (`build_graph`
   with `probe_alt`). For a test flip: s is issued inside H, and the graph gets `m(r, s) →
   complete(test)`: r is matched before the test returns;
4. the graph on H is acyclic. `complete(p)` has no kept successor, so no cycle passes through the
   new edges, and the graph is that of the observed matching on H with p's edges changed.

The causal condition of the request ("m not causally after the probe") is therefore the
horizon's: a send that causally follows `complete(p)` is beyond the cut (§2, pruning), and the
enumeration prunes it beforehand. Buffering enters as for receives: a send stuck in a
rendezvous below its threshold is still issued, and the profile over B (T2') says from which
threshold on s is issued inside H. An Improbe that flips takes s off the queue; the only
receives that could have taken s are p's rank's after p, beyond H.

*Soundness* (theorem T1 for flips). The graph on H is the graph of the observed matching on H,
with p's observed edges (none for a failed probe) replaced by `issue(s) → complete(p)` and the
order edges into `complete(p)`, and it is acyclic; replay its topological order as in T1. At
`complete(p)`, the probe's return, s has been issued; it is not matched, since its receiver in
M₀, if any, lies on p's rank after p, beyond H; every earlier message of its source that p
accepts is matched (their match nodes precede `complete(p)`); and no receive of the rank posted
before p and unmatched accepts s (condition 3). So a receive posted at that point would take s,
and with arbitrary message delays s can have arrived: `MPI_Iprobe` may return it (MPI 4.1
§4.8.1). The other operations of H keep their results, as in T1, and nothing of p's rank after
p is in H, so every program consistent with σ on H issues H's operations in that order. A test
flip is the same with `m(r, s) → complete(test)`: the receive is matched, its data may have
arrived, and `MPI_Test` returns true once the operation is complete. An unflip removes edges
only, and at `complete(p)` the message may still be in transit: a single Iprobe returning false
is a correct result at any time, since only a loop that busy-waits is guaranteed to see the
message eventually (§4.8.1). Tests: `test_flips.py` (in-memory traces, the fast check against
the generic one on random runs with failed polls) and E6 with `--probes`, which forces the
probe's result in the explorer (`explore(force_probes=)`, a test flip as a marked wait) and
keeps every kept probe's recorded result (a program consistent with σ may branch on it).

*Levels.* Flips are reported at L1 only, as classes `probe-flip`, `probe-unflip` and
`test-flip`, which are warnings (not error classes), like `probe-alt`. Under the single-path
assumption SP(σ) issues σ's calls whatever they return, so a flipped flag changes nothing that
follows and the explorer would find no consequence; a polling loop never ignores its flag, so a
consequence found that way would be a statement about no real program. Nor can the trace supply
the other branch: the calls after a true flag are usually a receive of the probed envelope,
which the trace shows at the loop's later success, but splicing that continuation into an
earlier iteration assumes that the loop's state (counters, which branch, the data) is the same
at both, which the trace does not show. So no L1+SP and no L2 consequence of a flip is stated
(re-execution, `stretto.rerun`, has no probes or tests in its shim). The consequence is checked
by replay: the pin forces the flip and the program runs its own branch, and the control forces
the recorded result (`STRETTO_PIN_FLIP`, below).

*Naming a failed poll.* A polling loop spins a number of times that differs from run to run,
and the tracer folds repeated failed polls into one record. A poll is an Iprobe or Improbe, or
an MPI_Test, Testall, Testany, Testsome or MPI_Request_get_status; it failed when it returned
false (no index, for Testany and Testsome). A failed poll is named by its key
(`Trace.poll_key`, `trace.poll_segments`): the number of the rank's calls before it that are
not failed polls, the buffer guard's and overflow records skipped. A program consistent with σ
issues the same calls between its failed polls, so the replay library counts the same keys
(`replay/pin.h`, `STRETTO_PIN_FLIP=rank:key:src[:tag]@comm:tag:site:found`: the first call of
that identity after exactly key such calls, whose source and tag arguments admit the pinned
ones, waits until the message is available and returns it; `-1`, the control, returns false
without polling; `-2` completes a test's request; "matched flip key=K" reports the forced call
returning true, and only that line confirms the flip). The polls of one key are those of one
poll segment, a maximal run of failed polls with no other call between them; but the ordinal of
a segment is not a name: a loop that finds its message at once in a replay does not fail
between two of its calls, and the later segments are numbered one lower. A name by segment
ordinal sent forced calls to an earlier loop, where they waited for a message that the rank's
own later calls hold back (on a driver of deal.II's NBX consensus algorithm, 28 Oct 2026, 9 of
the first 33 replays hung so). A replay that follows the trace only up to a point can still
reach a key after other calls; found, the number of the wildcard probes of the poll's
envelope (its communicator and tag argument; of all the rank's wildcard probes for a test) that
found a message before the call, is compared at the call, and a replay that meets it after
another number ends as misapplied (inconclusive) instead. A replay whose forced call never
returns ends by the timeout without "matched flip" and is inconclusive. The records of one key
have only failed polls between them, which have no edge but program order, so a flip at a later
record is the flip at the first record of its identity and call site, with the same horizon;
only that one is enumerated. An unflip is pinned by the probe's ordinal among the wildcard
probes of its envelope that found a message (`STRETTO_PIN_PROBE=rank:pidx:-1@comm:tag:site:n`:
the call returns false once), as every probe pin is since 29 Oct 2026. Before, a probe was
named by its ordinal among all the rank's wildcard probes, and a rank that drains two tags
through one call site (VTK's `vtkPLagrangianParticleTracker`, tags 622 and 624) found their
messages in another order in the replay: the ordinal then fell on a probe of the other tag, and
40 of 40 replays of one alternative ended misapplied. The envelope's ordinal equals the rank's
where the rank's wildcard probes have one envelope. A flip or unflip is replayed by
`horizon_pins` like any alternative: the flip's pin or the unflip's in the alternative, the
recorded result in the control, every other wildcard operation of the horizon pinned to its
observed sender in both.

`R*` must survive the closure (`witness_kept`): a blocking changed receive must complete inside
H, a nonblocking one must be posted inside H with its new message issued inside H (the match
is decided then; the wait that completes it may lie beyond H, as when a later blocking
receive of the rank never completes). Otherwise the alternative is not realisable within what
the trace determines. Consequence, by design: a *swap* of two receives on one rank
cuts at the earlier one, so only the first re-match is certified at L1 (the audit's finding 13);
the second is a claim about the continuation and belongs to L1+SP or L2. A receive that never
completed in the trace imposes nothing on the closure (rule 2 applies to completed receives),
so a leaked request does not silence its rank; but a never-completed receive posted before `r`
that accepts `s` does block `r <- s` (it would take the message).

Level **L1+SP** (MOPPER's setting) drops rule 1: the continuation is *assumed* identical, so
an operation removed by rules 2–7 is one its rank never completes: a hang. `feasible.check`
in SP mode therefore rejects a matching whose closure removes anything, naming the rank and
the operation; that is how the observed run's buffering profile (§4) detects a rendezvous
send that nobody receives. For the consequences of an alternative the prototype runs the
exhaustive explorer over the trace as a straight-line program with the changed match forced
(`report.analyze`), and compares them with the program's executions without the change: a
deadlock that every unforced execution has, or an orphan send that every unforced execution
leaves, is the observed run's own and is not attributed to the alternative. Each L1+SP
finding says whether *every* execution containing the pair has the consequence or only
*some*, and its pin fixes every wildcard receive of one witness execution, so that a replay
realises that execution rather than the first changed pair alone. Idioms 01
and 06 show that this assumption is unsound on metadata-dependent code: the explorer reports a
deadlock that the real program cannot reach (01) or reaches for a different reason (06). With
read bounds (`stretto analyze --reads`, `docs/firstread.md`), a consequence one of whose
witness executions has no rank issue a record past the read bound of a result that differs is
an L1 finding: every consistent program that respects the bounds has that execution.

Level **L2** is represented by the DSL twins in `analysis/tests/idioms_dsl.py`: the same
programs with their metadata dependencies (`Send(dst=lambda env: env["st"].src)`,
`If(lambda env: env["st"].src == 1, ...)`). The explorer over a twin is the ground truth for
what a skeleton-aware analysis should predict. The twin can also be the program itself
(`stretto.rerun`, `docs/l2-auto.md`): each rank follows its trace while its results are the
recorded ones and is re-executed alone under a shim (`rerun/`) from the first result that
differs. Its claims are about the traced program under premises R1-R4 there (a rank's calls are
a function of its results; the shim serves what MPI would; recorded payloads; P1), with no
horizon: an execution that reaches a continuation the shim cannot determine is `unknown`.

## 4. Observed run and family ②

The observed matching itself may be infeasible at small B (idiom 03): the smallest breakpoint
at which `observed_feasible_at(M₀, B).ok` holds is the threshold below which the run cannot be
realised, and the report states "deadlocks on any implementation with eager threshold < X".
E2 replays such programs with the implementation's eager limit forced down (`experiments/
b_impl.py` measures the effective sizes); a bound below the smallest eager size the transport
accepts (256 bytes on Open MPI 4.1.6) cannot be tested that way.

The deadlock claim rests on guaranteed edges only (`strong_only`). Since 3 Dec 2026 these leave
out the edge from a match into a completion recorded at a successful poll (`MPI_Test`,
`Testall`, `Testany`, `Testsome`, `MPI_Request_get_status`), as they leave out a probe's report:
where the operation cannot complete, the poll returns false instead of blocking, and what the
rank does then is not in the trace. A cycle through such a node shows that the run is not
realisable as recorded below the bound, which the report states as a note (the threshold from
which it is realisable), not that it deadlocks. Before, polling progress loops (StarPU-MPI,
MUMPS's buffer module, SuperLU_DIST's communication trees) were reported as observed
deadlocks that untraced runs at 0 eager bytes do not have. A loop that polls one request until
it succeeds would hang there, but that is a claim about the program's branch, which the trace
does not record.

*Cycles through a wildcard receive* (since 4 Dec 2026, `report.deadlock_thresholds`). The cycle
is one of the observed matching. Where it runs through the match of a wildcard receive, another
message may match that receive and release the chain: PETSc's `MatGetRowMaxAbs_MPISBAIJ` sends
up the ranks with blocking sends and receives from any source, and the recorded run, where rank 2
took rank 0's message first, is not realisable at B=0, but the run in which it takes rank 1's
first is (10 of 10 untraced runs at 0 eager bytes pass). When the cycle at B=0 has such a
receive, each breakpoint below the bound is judged: the claim holds at B if the observed run's
cycle there is broken by no alternative at a wildcard receive on it that is feasible at B (L1,
§2). By theorem T1 a feasible alternative is realised by an execution at B, so the run need not
deadlock there; the report says so in a note and claims only the remaining thresholds ("B in
…", or "B < X" as before when none is freed). A cycle whose wildcard receives are never posted
(head to head, as in SPARTA's and SPPARKS's `Irregular` count exchange) stays: an alternative
there needs the receive posted, which the blocked send before it prevents. The check is one-step
(one changed receive) and looks only at the cycle the checker returns, so it may keep a claim
that a pair of changes would refute (a false alarm, as before) and may drop one that another
cycle at the same threshold would show (a missed deadlock); MADNESS's shape, a cycle through two
wildcard receives that only change together, is of the first kind if it occurs.

## 4b. Errors are not terminal

The explorer records a count overflow or a collective name mismatch as an error on the path
and continues (as under `MPI_ERRORS_RETURN`); the terminal outcome carries the errors. This keeps
every transition commutative, which the persistent-set reduction needs; a differential test
against the unreduced explorer (`tests/test_explorer.py`, T10) checks the outcome sets agree on
the idiom twins and 200 random programs.

## 5. What the explorer is

`explore.explore(program, B, force)` is an exhaustive interleaving explorer with a persistent-set
reduction: branch evaluation, send issue, receive posting, enabled waits, enabled collectives,
and matches of specific-source receives (unique by non-overtaking) are taken alone; only
wildcard-source matches and `Waitany` choices branch. Collectives complete by the same shapes
as the checker's edges (§2): a bcast root returns once it has issued, a reduce root waits for
everyone, a scan member for those before it, a neighbourhood collective's member for its
in-neighbours; a collective without a known root or sources synchronises everyone. A ready-mode send that no receive posted before its issue takes is an error on the
path (rsend-no-receive): it is recorded at the issue when no posted receive accepts the send,
at the match when a receive posted later takes it, once every receive that accepted it at its
issue has taken another message, or at the end of a path on which nothing takes it (§2, ready
sends). Since that depends on the order of posting and issue, a program with a ready-mode send
is explored without the reduction. Outcomes: done, deadlock, truncate, rsend-no-receive,
collective-mismatch, each with its matching, its orphan sends and one witness execution.
Ground truth for 2–4 ranks; the differential test T10 compares the reduced and the unreduced
explorer on the idiom twins and on random programs with every send mode, sub-communicators,
shaped collectives and metadata branches.

## 6. Open questions

- Flag flips (§3) beyond one call: the flips of Testall, Testany and Testsome and of tests of
  send requests; two flips together (a loop's later iteration flipped too); and consequences
  of a flip above L1, which need the code after the other flag (re-execution with probes and
  tests in its shim).
- Multi-change alternatives: the check is linear for any M' (T4); the enumeration of
  k-change alternatives by kernel heads on distinct ranks is the next rung, and its count the
  question.
- L2: the minimal skeleton. The twins show what is needed: destination-of-send and
  branch-guarding-a-collective as functions of `MPI_SOURCE` / `Waitany` index; a value
  skeleton (`payload == sender rank`) for the benchmark-shaped races. Re-execution
  (`docs/l2-auto.md`) needs none of it written down; what it lacks is probes, tests and
  communicator creation in the shim. Its claim is a theorem of the paper since 6 Nov 2026
  (`thm:rerun`, under premises R1-R4).
- Buffer races (family ③), §7: request spans are in the trace; accesses are not, except the ones
  the tracer's buffer guard (`STRETTO_GUARD=1`) catches in the run itself: the first access
  between MPI calls to a pending operation's buffer, a send buffer changed before its
  completion, two pending operations owning the same bytes. These are observed findings
  (class 3-local), with the thresholds at which they change data (§7); predicting one for
  another run would need the program's accesses, not its calls.
- Several threads calling MPI: analysed since 29 Oct 2026 as chains ordered by recorded
  happens-before ([threads.md](threads.md); before, the analysis stopped at observed findings
  when a rank's records came from more than one thread). The soundness of L1 with chains, of
  L1+L and of lock-order deadlocks is proved in the paper's appendix (6 Nov 2026, threads.md
  section 21); monotonicity in B does not hold with chains, and completeness is not claimed
  (the orientation picks, and for L1+L a bounded search of an NP-hard question). Open: a
  complete check that branches on the picks; replays that hold the order of atomics.

## 7. Buffers

An operation owns its buffer from its call (a persistent request's Start) to its completion.
The buffer guard (`STRETTO_GUARD=1`, `tracer/mpitrace.c`) records the program touching it in
that interval (class 3-local); whether the touch changes data depends on when MPI itself moves
the bytes, which the standard leaves open and the protocol decides. `stretto.buffers` states it
per threshold B, with the premises:

| premise | statement | if it fails |
|---|---|---|
| P-B1 eager copy | a standard or ready send of at most B bytes, and a buffered send at any size, is read from the send buffer inside the call; a synchronous send is never assumed copied (MPICH over UCX read a pending 40-byte Issend after the call with its rendezvous threshold above 40 bytes) | a write the report calls harmless changes the message. Over Open MPI's TCP transport an eager 4 000-byte Isend, the first message to its peer, carried a later write, and after a warm-up exchange did not (our reading: the message waits for the connection and is then read from the buffer); a transport that runs out of fragments may queue a send likewise |
| P-B2 rendezvous | a larger message is read after its match and before both completions, of its send and of its receive; an implementation may send a prefix with the request (Open MPI's `rndv_eager_limit`) | none for the claims of "some executions"; a write into that prefix is copied in the call |
| P-B3 delivery | a receive's buffer is written after its match and before its completion, under any protocol (an eager message that has arrived is copied at the posting, a rendezvous one fetched at once by single-copy or RDMA, or sent after the receiver's answer) | none known |

Each operation x has a transfer window: a send copied at B, its own call; a send above B, from
its match m(r, x) to the completion of r or of x; a receive, from its match to its completion. A
program access a, placed between the records around it (a guard record stands in its rank's
program order where the access was, a changed send buffer between the call and the completion),
or another operation's window, is judged against x's window in the constraint graph of the
observed matching at B (§2): *harmless* when the window ends before a over guaranteed edges,
*every* execution with the observed matching when a ends before the window starts over them
(the message carries the write, the message overwrites it, a read sees the earlier content),
*some* executions when neither order holds over any edge, unknown collectives as barriers (so
either order is realisable, as for an accepted alternative). Reading a pending send buffer is
allowed (MPI 3.0 on) and has no consequence. The graph loses rendezvous edges as B grows and a
send's copy starts at its size, so each verdict holds over runs of breakpoints, found by
bisection; the report gives the 3-local finding the thresholds at which data can change (`B <
4000` for a write to the buffer of a pending 4 000-byte Isend, `any B` for one to a pending
receive buffer) and a line per run of thresholds.

So a write to a pending send buffer is harmless while the message is copied and changes it under
rendezvous; a touch of a pending receive buffer is never made harmless by the protocol, and the
protocol decides which order a run shows: a message that has arrived is in place when an eager
receive is posted, and the write corrupts it, while a rendezvous without single-copy delivers
after the receiver has answered, and the message overwrites the write.

Confirmation (`experiments/guard/thresholds.py`, `run.sh thresholds`): the program is traced
again with message checksums (`STRETTO_SUMS=1`: a send's at the call, a receive's of what it
got) and the eager threshold just below and at the misused message's size, Open MPI by
`btl_vader_eager_limit` (B + 56 bytes, the transport's header) and MPICH by UCX's rendezvous
threshold through its netmod; a message changed when its receive's checksum differs from its
send's. Open MPI sends up to 256 bytes inline at any limit, so smaller messages are untestable
there. Tests: `analysis/tests/test_buffers.py` (idioms 37 and 38, both protocols).

### Prediction (L1)

An operation is a read (a send) or a write (a receive) of its buffer over its interval, from its
call to its completion; a freed send's interval ends at the completion of the receive that took
it, the earliest point at which the program can know its buffer is free (MPI 4.1 §3.7.3). Two
operations of a process race when their buffers share bytes, one of them writes, and no
happens-before orders their intervals: the constraint graph of the observed matching (§2) with
the chains' synchronisation (docs/threads.md, milestones A-D: threads, OpenMP tasks), all its
edges, unknown collectives as barriers, at B = ∞, where it has the fewest. Then some execution
with the observed matching has both pending at once (T1-T: the graph with the reversed order
acyclic is a schedule). One chain orders its own operations, so a race needs two chains; a
single thread that reorders is not one. The consequence is judged as above on the two transfer
windows, per threshold: a race whose windows are ordered at every B (a reply sent after the
first message was received) is harmless and counted in a note; the others are findings of class
3-race at L1, with the thresholds at which data can change.

| premise | statement | if it fails |
|---|---|---|
| P-B4 addresses | the records' address ranges (`STRETTO_BUFS=1`: the first and last byte of each point-to-point operation's message, dense when its type is contiguous) name the memory the operations use, and memory is not freed and reused between two of them without a recorded synchronisation | two operations on reused memory (an allocation freed and returned again) look like a race: a false positive. A range of a type with holes only bounds the bytes, and the finding says so |
| P-T1, P-T2 | as for message races (docs/threads.md §2.3) | an order the tracer does not record (a spin flag, an atomic) makes a race that cannot happen |

Program accesses enter the same way: a guard access record carries its chain and, with several
chains or `STRETTO_BUFS=1`, its place in the chain (the seq of its last record and its count of
synchronisation operations), and with `STRETTO_BUFS=1` the faults of threads that never call MPI
are recorded too, so an access by a worker thread or task is judged against the operation over
happens-before. The guard sees only accesses while the operation is pending (it is off under
`MPI_THREAD_MULTIPLE`, where another thread's call lifts the protection), so for accesses this
version judges what the run showed; an access outside the interval that could fall inside it
needs the buffer watched after the completion, which is not built (cost: one fault per page and
call while watched).

Cost: the ranges add two numbers to each point-to-point record; the pairs are found by a sweep
over the ranges sorted per process, and each pair costs two reachability queries. On SLATE's
`geqrf` tester (4 ranks, 4 threads, 800 by 800) the 84 racing pairs, every one a freed `Isend`
of a tile and the `Irecv` of the same tile with the same tag on one chain (the shape of
`internal_ttmqr.cc:155-189`, by elimination: the only freed sends `geqrf` reaches), are
harmless at every threshold: the peer sends the tile back after receiving it. Idioms 39 (two
threads, no synchronisation: a 3-race at every B) and 40 (the same with a condition variable:
none); `analysis/tests/test_buffers.py`, `Races`.
