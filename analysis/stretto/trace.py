"""Trace model.

A trace is one JSONL file per rank (see tracer/mpitrace.c). Every record becomes one
`Rec` with two graph nodes, issue `(rank, idx, 'i')` and complete `(rank, idx, 'c')`.
Blocking operations complete at their own record; nonblocking ones complete at the
wait/test record that completed their request, or at an earlier MPI_Request_get_status
that found the request complete. An operation that never completed in
the observed run (a blocked call in a deadlocked run, an unwaited request) has
`completed == False` and no complete node takes part in delivery or rendezvous edges.

Identity of sends, receives and probes is by (rank, ordinal): the k-th send / receive /
probe issued by that rank. This is the numbering the DSL twins use. `widx` is the
wildcard ordinal used by the replay pin.

Communicators: the tracer records, at creation, the world ranks of the new communicator
in comm-rank order and the creation ordinal of that group ("gord"). The loader maps every
per-rank local id to a global id derived from (group, gord), which is consistent across
ranks by construction (creation is collective over the group). Ranks in send/recv records
are comm-local and are translated to world ranks at load time. Old traces (no `ranks`
field) keep their local ids and are assumed to use MPI_COMM_WORLD only. Creating a
communicator and freeing one are collective calls, and each is also a collective record
(`Coll` named `comm_<call>`) of the communicator it is collective over (see ON_PARENT).

Encoding of wildcards: new traces carry `anysrc`/`anytag`/`procnull` flags; old traces
encode ANY as -1.

Payloads: a trace made with STRETTO_PAYLOAD carries the packed contents of every send
(`Send.data`) and of what each rank gives to and gets from a collective (`Coll.din`,
`Coll.dout`), in hexadecimal, so that a rank can be rerun alone on the recorded messages.

Guard records (the tracer's STRETTO_GUARD=1) are kept as they are in `Trace.guards`: each
names the request of a pending operation whose buffer was misused, and the report turns them
into observed findings of family 3. They are side records, not events.
"""
from __future__ import annotations
import json
import os
from array import array
from bisect import bisect_left
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from .chains import HB, THREAD_SIDE, add_edges, split

ANY = -1
WORLD = 0

Key = Tuple[int, int]  # (rank, ordinal)


@dataclass(slots=True)
class Rec:
    rank: int
    idx: int
    op: str
    raw: Optional[dict]   # the record's fields; None once the loader has taken what it needs

    @property
    def issue(self):
        return (self.rank, self.idx, "i")

    @property
    def complete(self):
        return (self.rank, self.idx, "c")


@dataclass(slots=True)
class Send:
    key: Key
    rank: int
    idx: int
    dst: int
    tag: int
    comm: int
    count: int
    tsize: int
    blocking: bool
    mode: str
    req: Optional[int] = None
    complete_idx: Optional[int] = None
    completed: bool = True
    tsig: Optional[str] = None
    cancelled: bool = False          # a cancel record named its request: the message is withdrawn
    reserved_idx: Optional[int] = None   # idx of the Mprobe/Improbe at dst that removed it from the queue
    data: Optional[str] = None       # the packed message in hexadecimal, if the tracer recorded it (STRETTO_PAYLOAD)
    proc: Optional[int] = None       # the process (world rank); rank is the chain (docs/threads.md)
    iseq: Optional[int] = None       # the order in which MPI saw the send, when the tracer numbered it
    reserved_fn: Optional[object] = None   # several chains: can a receive still take it after its Mprobe
    sum: Optional[str] = None        # checksum of the message when the call returned (STRETTO_SUMS)
    sumc: Optional[str] = None       # checksum of its buffer at the completion of a nonblocking send
    buf: Optional[Tuple[int, int]] = None   # the addresses of its message's first byte and the byte after its last (STRETTO_BUFS)
    dense: bool = False              # every byte of buf is the message's
    complete_chain: Optional[int] = None   # the chain of its completion, when another than its own completed it

    def __post_init__(self):
        if self.proc is None:
            self.proc = self.rank

    @property
    def bytes(self) -> int:
        return self.count * self.tsize

    def available_to(self, r: "Recv") -> bool:
        """Can r take s: s accepted, not cancelled, and not already removed from the queue by
        a matched probe that precedes r on r's rank."""
        return (r.accepts(self) and not self.cancelled
                and (self.reserved_idx is None
                     or (self.reserved_idx >= r.idx if self.reserved_fn is None else self.reserved_fn(r))))

    @property
    def rendezvous_always(self) -> bool:
        return self.mode in ("ssend", "issend")

    @property
    def never_blocks(self) -> bool:
        return self.mode in ("bsend", "ibsend")

    @property
    def ready_mode(self) -> bool:
        return self.mode in ("rsend", "irsend")

    def issue_node(self):
        return (self.rank, self.idx, "i")

    def complete_at(self) -> Tuple[int, int]:
        """The record that completed it, as (chain, index): its own record, the wait or test that
        returned its request, on another chain when another thread completed it (a hand-off,
        docs/threads.md section 15)."""
        return (self.complete_chain if self.complete_chain is not None else self.rank,
                self.complete_idx if self.complete_idx is not None else self.idx)

    def complete_node(self):
        if not self.completed:
            return None
        return self.complete_at() + ("c",)

    def __str__(self):
        return f"send{self.key}->{self.dst} tag={self.tag} {self.bytes}B"


@dataclass(slots=True)
class Recv:
    key: Key
    rank: int
    idx: int
    src: int  # ANY or a world rank
    tag: int  # ANY or a tag
    comm: int
    count: int
    tsize: int
    blocking: bool
    req: Optional[int] = None
    complete_idx: Optional[int] = None
    msrc: Optional[int] = None  # observed matched source (world rank), None if never completed
    mtag: Optional[int] = None
    mcount: Optional[int] = None
    widx: Optional[int] = None
    completed: bool = True
    tsig: Optional[str] = None
    cancelled: bool = False
    mrecv: bool = False              # Mrecv/Imrecv: takes the message its Mprobe removed from the queue
    freed: bool = False              # MPI_Request_free'd while pending: completes unobserved
    proc: Optional[int] = None       # the process (world rank); rank is the chain (docs/threads.md)
    iseq: Optional[int] = None       # the order in which MPI saw the posting, when the tracer numbered it
    cancel_idx: Optional[int] = None  # the record of the first MPI_Cancel of its request (see Trace.withdrawn)
    sum: Optional[str] = None        # checksum of the bytes it received (STRETTO_SUMS)
    buf: Optional[Tuple[int, int]] = None   # the address range of its buffer, as a send's (STRETTO_BUFS)
    dense: bool = False
    complete_chain: Optional[int] = None
    cancel_chain: Optional[int] = None    # the chain of its MPI_Cancel, when another than its own cancelled it

    def __post_init__(self):
        if self.proc is None:
            self.proc = self.rank

    def cancel_at(self) -> Tuple[int, int]:
        """The record of its MPI_Cancel, as (chain, index)."""
        return (self.cancel_chain if self.cancel_chain is not None else self.rank, self.cancel_idx)

    @property
    def capacity(self) -> int:
        return self.count * self.tsize

    @property
    def wildcard(self) -> bool:
        return self.src == ANY or self.tag == ANY

    def accepts(self, s: "Send") -> bool:
        return (s.dst == self.proc and s.comm == self.comm
                and (self.src == ANY or self.src == s.proc)
                and (self.tag == ANY or self.tag == s.tag))

    def issue_node(self):
        return (self.rank, self.idx, "i")

    def complete_at(self) -> Tuple[int, int]:
        """The record that completed it, as (chain, index): its own record, the wait or test that
        returned its request, on another chain when another thread completed it (a hand-off,
        docs/threads.md section 15)."""
        return (self.complete_chain if self.complete_chain is not None else self.rank,
                self.complete_idx if self.complete_idx is not None else self.idx)

    def complete_node(self):
        if not self.completed:
            return None
        return self.complete_at() + ("c",)

    def __str__(self):
        src = "ANY" if self.src == ANY else str(self.src)
        tag = "ANY" if self.tag == ANY else str(self.tag)
        return f"recv{self.key} src={src} tag={tag} cap={self.capacity}B"


@dataclass(slots=True)
class Probe:
    """A probe is a non-consuming receive: it observes a message without taking it."""
    key: Key
    rank: int
    idx: int
    src: int
    tag: int
    comm: int
    kind: str          # probe | iprobe | mprobe | improbe
    flag: bool
    msrc: Optional[int] = None
    mtag: Optional[int] = None
    completed: bool = True
    seen: Optional[Key] = None   # the send it observed, per FIFO reconstruction
    pidx: Optional[int] = None   # wildcard probe ordinal (replay pin)
    proc: Optional[int] = None   # the process (world rank); rank is the chain (docs/threads.md)
    iseq: Optional[int] = None   # the order in which MPI saw it, when the tracer numbered the postings

    def __post_init__(self):
        if self.proc is None:
            self.proc = self.rank

    @property
    def wildcard(self) -> bool:
        return self.src == ANY or self.tag == ANY

    def accepts(self, s: Send) -> bool:
        return (s.dst == self.proc and s.comm == self.comm
                and (self.src == ANY or self.src == s.proc)
                and (self.tag == ANY or self.tag == s.tag))

    def issue_node(self):
        return (self.rank, self.idx, "i")

    def complete_node(self):
        return (self.rank, self.idx, "c") if self.completed else None

    def __str__(self):
        src = "ANY" if self.src == ANY else str(self.src)
        tag = "ANY" if self.tag == ANY else str(self.tag)
        return f"{self.kind}{self.key} src={src} tag={tag}"


@dataclass(slots=True)
class Coll:
    rank: int
    idx: int
    name: str
    comm: int
    ordinal: int  # k-th collective on this comm at this rank
    root: Optional[int] = None   # world rank of the root, if any
    req: Optional[int] = None
    complete_idx: Optional[int] = None
    completed: bool = True
    din: Optional[str] = None    # what this rank contributed, packed, in hexadecimal (STRETTO_PAYLOAD)
    dout: Optional[str] = None   # what it received
    proc: Optional[int] = None   # the process (world rank), the member; rank is the chain (docs/threads.md)
    sig: Optional[tuple] = None   # (count, type size, type signature) of the call, as recorded
    complete_chain: Optional[int] = None   # as Send's
    srcs: Optional[Tuple[int, ...]] = None   # a neighbourhood collective: world ranks of its in-neighbours

    def __post_init__(self):
        if self.proc is None:
            self.proc = self.rank

    def issue_node(self):
        return (self.rank, self.idx, "i")

    def complete_at(self) -> Tuple[int, int]:
        """The record that completed it, as (chain, index): its own record, the wait or test that
        returned its request, on another chain when another thread completed it (a hand-off,
        docs/threads.md section 15)."""
        return (self.complete_chain if self.complete_chain is not None else self.rank,
                self.complete_idx if self.complete_idx is not None else self.idx)

    def complete_node(self):
        if not self.completed:
            return None
        return self.complete_at() + ("c",)


@dataclass
class Trace:
    ranks: Dict[int, List[Rec]] = field(default_factory=dict)
    sends: Dict[Key, Send] = field(default_factory=dict)
    recvs: Dict[Key, Recv] = field(default_factory=dict)
    probes: Dict[Key, Probe] = field(default_factory=dict)
    colls: List[Coll] = field(default_factory=list)
    observed: Dict[Key, Key] = field(default_factory=dict)  # recv key -> send key
    waitany: List[Rec] = field(default_factory=list)   # Waitany/Testany/Waitsome/Testsome records
    np: int = 0
    version: int = 1                                    # trace format; 2: every member records a communicator creation
    thread_level: int = 0                               # MPI_THREAD_* level the run was given (3 = MULTIPLE)
    threads: Dict[int, int] = field(default_factory=dict)   # rank -> number of threads that made MPI calls
    node: Dict[int, int] = field(default_factory=dict)      # rank -> its node, the lowest world rank on it (traces since Nov 2026)
    comm_ranks: Dict[int, List[int]] = field(default_factory=dict)   # global comm id -> world ranks, in comm-rank order (the remote group of an intercommunicator)
    comm_members: Dict[int, List[int]] = field(default_factory=dict) # global comm id -> every rank that takes part in its collectives
    comm_ranks_by_rank: Dict[Tuple[int, int], List[int]] = field(default_factory=dict)  # (rank, comm id) -> peer ranks of an intercommunicator seen from that rank
    truncated: List[int] = field(default_factory=list)   # ranks without a finalize record
    missing: List[int] = field(default_factory=list)     # ranks without a trace file
    bad_lines: int = 0
    warnings: List[str] = field(default_factory=list)
    unmodelled: List[Tuple[int, str]] = field(default_factory=list)   # (rank, call) outside the modelled fragment
    incomplete: List[Tuple[str, str]] = field(default_factory=list)  # (reason, detail): why the trace is not a complete record of the run's communication (report.Report.degrade)
    guards: List[Rec] = field(default_factory=list)      # the buffer guard's records (misused buffers of pending operations)
    poll_seg: Dict[Tuple[int, int], int] = field(default_factory=dict)  # (rank, idx) of a failed poll -> its poll segment (poll_segments)
    poll_key: Dict[Tuple[int, int], int] = field(default_factory=dict)  # the same -> its key, the calls before it that are not failed polls
    guard: Dict[int, int] = field(default_factory=dict)  # rank -> 1 guard on, 0 asked for but off (absent: not asked for)
    sites: Dict[Tuple[int, int], dict] = field(default_factory=dict)    # (rank, site id) -> the tracer's site record
    _site_ids: Dict[int, "array"] = field(default_factory=dict, repr=False)   # rank -> site id per record, -1 if none
    # several threads (docs/threads.md, stretto.chains): a rank whose records come from several
    # chains is split into one sequence per chain, whose id takes the rank's place in ranks and
    # in every record's rank; proc maps a chain to its rank, chains a split rank to its chains
    # (main first), hb is their happens-before (chains.HB)
    multi: bool = False
    proc: Dict[int, int] = field(default_factory=dict)
    chains: Dict[int, List[int]] = field(default_factory=dict)
    chain_name: Dict[int, str] = field(default_factory=dict)
    chain_info: Dict[Tuple[int, int], dict] = field(default_factory=dict)
    hb: object = None
    # ranks whose init record says the tracer recorded synchronisation through atomics
    # (atomics:1, docs/threads.md section 17: the process has code compiled with the instrumentation)
    atomics: Set[int] = field(default_factory=set)
    # lock reordering (docs/threads.md, section 13): hb_hard is the happens-before without the
    # edges between critical sections that both contain a record (chains.HB, the full one on a
    # process whose lock order is not known), locks per rank and lock id its critical sections
    # (chains.CS) where some edge is left out, lock_limits (rank, why) where the order is kept
    hb_hard: object = None
    locks: Dict[int, Dict[int, list]] = field(default_factory=dict)
    lock_limits: List[Tuple[int, str]] = field(default_factory=list)
    fpos: Dict[Tuple[int, int], int] = field(default_factory=dict)   # (chain, idx) -> place in its rank's file
    issue_order: bool = False        # the tracer numbered the postings (MPI_THREAD_MULTIPLE)
    thread_limits: List[Tuple[str, str]] = field(default_factory=list)   # (reason, detail): what chains cannot be analysed
    overflow_chains: Set[int] = field(default_factory=set)   # chains (r.-1) holding every chain beyond the tracer's chain table
    handoffs: int = 0     # requests another chain than the posting one completed, tested or cancelled (P-T9)
    thread_overlap: List[int] = field(default_factory=list)   # ranks on which two threads were inside MPI at once

    def chains_of(self, rank: int) -> List[int]:
        """The chains of a rank (the rank itself when it has one)."""
        return self.chains.get(rank, [rank])

    def site_of(self, rank: int, idx: int) -> Optional[Tuple[str, int]]:
        """The call site of record idx of rank as (object path, offset in the object), the
        same in every process of the run; None if the tracer recorded none."""
        s = self.site_record(rank, idx)
        return None if s is None else (s.get("obj", "?"), s.get("addr", 0) - s.get("base", 0))

    def site_record(self, rank: int, idx: int) -> Optional[dict]:
        """The tracer's site record (object, return address, load address) of record idx; rank
        may be a chain, whose site ids are its process's (the tracer numbers sites per process)."""
        ids = self._site_ids.get(rank)
        sid = ids[idx] if ids is not None and idx < len(ids) else -1
        return self.sites.get((self.proc.get(rank, rank), sid)) if sid >= 0 else None

    def site_label(self, rank: int, idx: int) -> Optional[str]:
        s = self.site_of(rank, idx)
        return None if s is None else f"{os.path.basename(s[0])}+{s[1]:#x}"

    # ---------------------------------------------------------------- helpers
    def recv_by_req(self, rank: int, req: int) -> Optional[Recv]:
        return self._by_req.get(("r", rank, req))

    def recvs_of(self, rank: int) -> List[Recv]:
        return self._recvs_of.get(rank, [])

    def sends_of(self, rank: int) -> List[Send]:
        return self._sends_of.get(rank, [])

    def wild_recvs_of(self, rank: int) -> List[Recv]:
        """Wildcard-source receives of a rank in posting order: the only earlier receives
        that can take a message from a *different* source than their own match."""
        return self._wild_recvs_of.get(rank, [])

    def sends_to(self, src: int, dst: int, comm: int) -> List[Send]:
        """The (src -> dst, comm) queue in issue order."""
        return self._queues.get((src, dst, comm), [])

    def sources_to(self, dst: int, comm: int) -> List[int]:
        """Ranks with at least one send to dst on comm, ascending."""
        return self._sources_to.get((dst, comm), [])

    def earlier_competitors(self, r: Recv, s: Send) -> Tuple[Recv, ...]:
        """Receiver side of matching order (docs/model.md §2, condition 3'): for each envelope
        class that accepts s, the latest receive of r's rank posted before r. Every earlier
        receive that accepts s lies in one of the four classes (source s.rank or ANY, tag
        s.tag or ANY), and inside a class each receive accepts whatever a later one does, so
        the order reaches the rest of the class through the class members' own pairs. r may
        also be a probe. Kept per pair: every constraint graph of the trace asks again, one per
        threshold, for every pair of the observed matching."""
        k = (r.key, s.key, type(r) is Recv)
        out = self._competitors.get(k)
        if out is None:
            if self.multi and r.proc in self.chains:
                from .threads import earlier_competitors
                out = self._competitors[k] = tuple(earlier_competitors(self, r, s))
            else:
                out = self._competitors[k] = tuple(self._earlier_competitors(r, s))
        return out

    def _earlier_competitors(self, r, s: Send) -> List[Recv]:
        out = []
        for src in (s.proc, ANY):
            for tag in (s.tag, ANY):
                key = (r.rank, r.comm, src, tag)
                idx = self._recv_class_idx.get(key)
                if idx:
                    j = bisect_left(idx, r.idx)
                    if j:
                        out.append(self._recv_class[key][j - 1])
        return out

    def earlier_sends(self, r: Recv, s: Send) -> Tuple[Send, ...]:
        """Sender side of matching order (condition 2): for each tag r accepts, the latest
        send of s's channel issued before s that r could take. A receive that accepts one of
        a tag's sends accepts all of them, so the order chains through that send's own pair.
        r may also be a probe. Kept per pair, as earlier_competitors."""
        k = (r.key, s.key, type(r) is Recv)
        out = self._earlier.get(k)
        if out is None:
            if self.multi and s.proc in self.chains:
                from .threads import earlier_sends
                out = self._earlier[k] = tuple(earlier_sends(self, r, s))
            else:
                out = self._earlier[k] = tuple(self._earlier_sends(r, s))
        return out

    @property
    def reserved_sends(self) -> bool:
        """Does a matched probe reserve some send for a later receive (available_to)?"""
        v = self.__dict__.get("_reserved_sends")
        if v is None:
            v = self.__dict__["_reserved_sends"] = any(
                s.reserved_idx is not None or s.reserved_fn is not None for s in self.sends.values())
        return v

    def withdrawn(self, rank: Optional[int] = None) -> List[Recv]:
        """The receives of rank whose cancel succeeded, in posting order: posted at their record,
        withdrawn at their MPI_Cancel (cancel_idx), never matched (docs/model.md §2b,
        cancellation); without rank, those of every rank."""
        if rank is None:
            return [w for v in self._withdrawn.values() for w in v]
        return self._withdrawn.get(rank, [])

    def withdrawn_competitors(self, x, s: "Send") -> List[Recv]:
        """The withdrawn receives of x's rank and communicator that accept s and are still
        posted when x is (posted before x, cancelled after it): x, a receive or a probe, can take
        or report s only after their cancels. On a split rank "before" and "after" are
        happens-before: posted before x, and cancelled not before x is called (a cancel
        concurrent with x gets the edge too, which a schedule can always satisfy); a withdrawn
        receive concurrent with x is the orientation's business (threads.withdrawn_edges)."""
        if not self.multi or x.proc not in self.chains:
            return [w for w in self._withdrawn.get(x.rank, ())
                    if w.idx < x.idx < w.cancel_idx and w.comm == x.comm and w.accepts(s)]
        hb = self.hb
        return [w for c in self.chains_of(x.proc) for w in self._withdrawn.get(c, ())
                if w.comm == x.comm and w.accepts(s) and hb.before(w.rank, w.idx, x.rank, x.idx)
                and not hb.before(*w.cancel_at(), x.rank, x.idx)]

    def _earlier_sends(self, r, s: Send) -> List[Send]:
        q = (s.rank, s.dst, s.comm)
        tags = (r.tag,) if r.tag != ANY else self._tags_on.get(q, ())
        out = []
        for tag in tags:
            key = q + (tag,)
            idx = self._send_tag_idx.get(key)
            if not idx:
                continue
            j = bisect_left(idx, s.idx) - 1
            sends = self._send_tag[key]
            if j >= 0 and not sends[j].available_to(r):
                # removed from the queue by a matched Mprobe posted before r. A rank's receives
                # and Mprobes take each queue's messages in order, so every earlier send of the
                # queue that an Mprobe took was taken earlier still: the answer is the latest
                # earlier send no Mprobe took, one lookup instead of a walk back over them
                j = self._unreserved(key)[j]
            if j >= 0:
                out.append(sends[j])
        return out

    def _unreserved(self, key) -> List[int]:
        """For each send of a (channel, tag) list of _send_tag, the position of the latest send
        at or before it that no Mprobe took (-1 if none). Built on first use, once the
        reconstruction of the observed matching has marked the sends Mprobes took."""
        u = self._unreserved_at.get(key)
        if u is None:
            u, last = [], -1
            for j, x in enumerate(self._send_tag[key]):
                if x.reserved_idx is None:
                    last = j
                u.append(last)
            self._unreserved_at[key] = u
        return u

    def observed_send(self, r: Recv) -> Optional[Send]:
        k = self.observed.get(r.key)
        return self.sends[k] if k is not None else None

    def coll_sets(self) -> List[List[Coll]]:
        """Group collectives into match sets: the k-th collective on a comm across ranks."""
        groups: Dict[Tuple[int, int], List[Coll]] = {}
        for c in self.colls:
            groups.setdefault((c.comm, c.ordinal), []).append(c)
        return [sorted(v, key=lambda c: c.rank) for _, v in sorted(groups.items())]

    def message_sizes(self) -> List[int]:
        return sorted({s.bytes for s in self.sends.values()})

    def blocked_calls(self) -> List[Rec]:
        return [rec for recs in self.ranks.values() for rec in recs if rec.op == "blocked"]

    def fast_indexes(self):
        """Threshold-independent indexes for the fast checks (stretto.fast), built once."""
        if getattr(self, "_fast", None) is None:
            from .fast import Indexes
            self._fast = Indexes(self)
        return self._fast

    def index(self) -> None:
        self._fast = None
        self._competitors: Dict = {}         # earlier_competitors and earlier_sends, per pair
        self._earlier: Dict = {}
        self._by_req = {}
        for s in self.sends.values():
            if s.req is not None:
                self._by_req[("s", s.rank, s.req)] = s
        for r in self.recvs.values():
            if r.req is not None:
                self._by_req[("r", r.rank, r.req)] = r
        self._recvs_of = {}
        self._wild_recvs_of = {}
        for r in sorted(self.recvs.values(), key=lambda r: r.idx):
            self._recvs_of.setdefault(r.rank, []).append(r)
            if r.src == ANY:
                self._wild_recvs_of.setdefault(r.rank, []).append(r)
        self._sends_of = {}
        self._queues = {}
        for s in sorted(self.sends.values(), key=lambda s: s.idx):
            self._sends_of.setdefault(s.rank, []).append(s)
            self._queues.setdefault((s.proc, s.dst, s.comm), []).append(s)
        if self.multi:
            # a split rank's queue in the order MPI saw its sends (its chains' sends interleave)
            from .chains import physical_key
            for q, lst in self._queues.items():
                if q[0] in self.chains:
                    lst.sort(key=lambda s: physical_key(self, s))
        self._sources_to = {}
        for src, dst, comm in sorted(self._queues):
            self._sources_to.setdefault((dst, comm), []).append(src)
        # matching-order indexes: receives by (rank, comm, source or ANY, tag or ANY) in
        # posting order (cancelled ones never match and an Mrecv takes the message its
        # probe removed, so neither competes), and sends by (channel, tag) in issue order
        self._recv_class = {}
        for r in sorted(self.recvs.values(), key=lambda r: r.idx):
            if not r.cancelled and not r.mrecv:
                self._recv_class.setdefault((r.rank, r.comm, r.src, r.tag), []).append(r)
        self._recv_class_idx = {k: [r.idx for r in v] for k, v in self._recv_class.items()}
        # receives whose cancel succeeded, per rank in posting order (Trace.withdrawn)
        self._withdrawn = {}
        for r in sorted(self.recvs.values(), key=lambda r: r.idx):
            if r.cancelled and r.cancel_idx is not None and r.complete_idx is not None:
                self._withdrawn.setdefault(r.rank, []).append(r)
        self._send_tag = {}
        for s in sorted(self.sends.values(), key=lambda s: s.idx):
            if not s.cancelled:
                self._send_tag.setdefault((s.rank, s.dst, s.comm, s.tag), []).append(s)
        self._send_tag_idx = {k: [s.idx for s in v] for k, v in self._send_tag.items()}
        self._unreserved_at: Dict = {}
        self._tags_on = {}
        for src, dst, comm, tag in sorted(self._send_tag):
            self._tags_on.setdefault((src, dst, comm), []).append(tag)


# ---------------------------------------------------------------------- loading

def load(tracedir: str) -> Trace:
    t = Trace()
    files = sorted(f for f in os.listdir(tracedir) if f.startswith("rank-") and f.endswith(".jsonl"))
    if not files:
        # the tracer opens a rank's file in MPI_Init or MPI_Init_thread, through the C interface
        raise FileNotFoundError(f"no rank-*.jsonl in {tracedir} (was the run traced? A Fortran program under "
                                "Open MPI, whose bindings call PMPI directly, or one that uses MPI sessions "
                                "without MPI_Init, leaves no trace)")
    # Each rank's records are folded (_fold) as soon as they are read, so that the begin records,
    # half of the records of a code of blocking calls, never all live at once (5 Dec 2026: NPB
    # LU class A at 16 processes peaked at 4.4 GB, almost all of it the parsed records)
    folded: Dict[int, List[dict]] = {}
    for f in files:
        rank = int(f[len("rank-"):-len(".jsonl")])
        with open(os.path.join(tracedir, f)) as fh:
            # a rank the tracer could not close its file for (SIGKILL) leaves zero bytes after
            # its last record, up to the end of the window it had mapped (tracer: trace writer)
            lines = fh.read().rstrip("\0").split("\n")
        recs = _parse_all(lines)
        if recs is None:
            recs = []
            for i, line in enumerate(lines):
                line = line.strip()
                if not line:
                    continue
                try:
                    recs.append(json.loads(line))
                except json.JSONDecodeError:
                    if i == len(lines) - 1 or (i == len(lines) - 2 and not lines[-1].strip()):
                        t.warnings.append(f"rank {rank}: discarded a partial trailing record")
                    else:
                        # a record lost in the middle shifts every later ordinal of the rank:
                        # findings from such a trace would name the wrong operations
                        raise ValueError(f"{f}: unparseable record at line {i + 1}")
        del lines
        check_records(f, rank, recs)
        folded[rank] = _fold(t, rank, recs)
    nps = {r: next((x.get("np") for x in recs if x.get("op") == "init"), None) for r, recs in folded.items()}
    if len({v for v in nps.values() if v is not None}) > 1:
        raise ValueError(f"ranks disagree on the number of processes {nps}: files from different runs?")
    _build_folded(t, folded)
    return t


def _parse_all(lines: List[str]) -> Optional[List[dict]]:
    """The records of a rank's lines, parsed by one json.loads over all of them as an array:
    within one call the parser makes each key's string once, where a call per line made every
    record's keys anew (about half of a parsed record's memory), and it is faster. None when
    the lines are not all whole records (a partial trailing record, a damaged line): each line
    is then parsed alone, as the warnings and errors name the line. A line that is a record
    starts with '{' and ends with '}', and the array has one value per line."""
    body = [x for x in (line.strip() for line in lines) if x]
    if any(x[0] != "{" or x[-1] != "}" for x in body):
        return None
    try:
        recs = json.loads("[" + ",".join(body) + "]")
    except json.JSONDecodeError:
        return None
    return recs if len(recs) == len(body) else None


def check_records(fname: str, rank: int, recs: List[dict]) -> None:
    """Every record names its file's rank and the sequence numbers run without a gap (the
    tracer numbers each record of a rank, failed polls summarised by pollrepeat included)."""
    prev = None
    for k, r in enumerate(recs):
        if "r" in r and r["r"] != rank:
            raise ValueError(f"{fname}: record {k} belongs to rank {r['r']}")
        q = r.get("seq")
        if q is None:
            continue
        if prev is not None and q != prev + 1:
            raise ValueError(f"{fname}: records missing between sequence numbers {prev} and {q}")
        prev = q


SIDE_RECORDS = ("comm", "overflow", "guard")

# Communicator constructors and MPI_Comm_free are collective (MPI 4.1 §8.4), and a member may
# have to wait in one until the others have entered it: MPI_Comm_split's result depends on
# every member's colour and key, and the implementations agree on the new context by an
# allreduce; the standard leaves the rest open. Each becomes a collective record "comm_<name>" in the sequence of collectives of
# the communicator it is collective over: the parent's, the result's for the two calls that
# only the members of the result make, and the freed communicator's. Its shape is unknown
# (matching.coll_shape): a barrier for the checks, the horizon and the explorer, which is the
# sound direction for an accepted alternative (a schedule in which they synchronise is an
# execution of an implementation in which they do not, too), and no guaranteed edge for a
# deadlock claim.
ON_PARENT = frozenset({"split", "split_type", "dup", "idup", "create", "cart", "cart_sub", "graph",
                       "dist_graph", "dist_graph_adjacent", "merge"})
ON_RESULT = frozenset({"create_group", "intercomm"})
# the constructors that give some members MPI_COMM_NULL: a tracer before 22 Oct 2026 (trace
# version 1) wrote no record at those members, so who took part is not known
MAY_BE_NULL = frozenset({"split", "split_type", "create", "cart", "graph"})
# the MPI function behind a comm record's name
CREATION_CALL = {"cart": "MPI_Cart_create", "cart_sub": "MPI_Cart_sub", "graph": "MPI_Graph_create",
                 "dist_graph": "MPI_Dist_graph_create", "dist_graph_adjacent": "MPI_Dist_graph_create_adjacent",
                 "intercomm": "MPI_Intercomm_create", "merge": "MPI_Intercomm_merge"}


def creation_call(name: str) -> str:
    return CREATION_CALL.get(name, f"MPI_Comm_{name}")


def _fold_begins(raw: List[dict]) -> List[dict]:
    """Drop `begin` records that are followed by their completing record, the next record
    of the same thread when records carry `tid`; an unpaired `begin` (the rank was killed
    inside the call) becomes an `op: blocked` record. `pollrepeat` records (a failed poll
    repeated n times) carry no event of their own and are dropped: the failed poll they
    repeat is already in the trace once."""
    raw = [r for r in raw if r.get("op") != "pollrepeat"]
    # the next record of each thread, found in one backward pass (a scan per begin is quadratic).
    # Side records the tracer writes while a call is in progress (the communicator an Idup
    # completion registers, a table overflow) are not the call's completion and are skipped.
    following: List[Optional[dict]] = [None] * len(raw)
    last: Dict[Optional[int], dict] = {}
    for i in range(len(raw) - 1, -1, -1):
        following[i] = last.get(raw[i].get("tid"))
        if raw[i].get("op") not in SIDE_RECORDS and raw[i].get("op") not in THREAD_SIDE:
            last[raw[i].get("tid")] = raw[i]
    # The chain of the chains beyond the tracer's chain table (tid -1) interleaves many threads,
    # so its next record is another thread's as often as not: a begin there is paired with the
    # first later record of its call on that chain that no earlier begin took, and is a hang
    # only when there is none. The chain has no happens-before, so nothing is carried over.
    later_of: Dict[str, List[int]] = {}
    for i, r in enumerate(raw):
        if r.get("tid") == -1 and r.get("op") not in ("begin",) + SIDE_RECORDS + THREAD_SIDE:
            later_of.setdefault(r.get("op"), []).append(i)
    taken: Dict[str, int] = {}
    out = []
    for i, r in enumerate(raw):
        if r.get("op") != "begin":
            out.append(r)
            continue
        if r.get("tid") == -1:
            q, k = later_of.get(r.get("call"), []), taken.get(r.get("call"), 0)
            while k < len(q) and q[k] < i:
                k += 1
            if k < len(q):
                taken[r.get("call")] = k + 1
                continue
            taken[r.get("call")] = k
            b = dict(r)
            b["op"] = "blocked"
            out.append(b)
            continue
        nxt = following[i]
        if nxt is not None and nxt.get("op") == r.get("call") and nxt.get("op") != "begin":
            if "hafter" in r or "hafter" in nxt:
                # the hard happens-before is the full one where a record has no hafter
                nxt["hafter"] = list(r.get("hafter", r.get("after", ()))) + list(nxt.get("hafter", nxt.get("after", ())))
            if "after" in r:
                # the begin's happens-before predecessors are the call's (stretto.chains)
                nxt["after"] = list(r["after"]) + list(nxt.get("after", ()))
            if "locks" in r:
                nxt["locks"] = list(r["locks"]) + list(nxt.get("locks", ()))
            continue
        b = dict(r)
        b["op"] = "blocked"
        out.append(b)
    return out


def _fold(t: Trace, rank: int, recs: List[dict]) -> List[dict]:
    """Pass 0 of _build for one rank: its call-site records go to t.sites (a table, not
    events), and its begins are folded (_fold_begins)."""
    for r in recs:
        if r.get("op") == "site":
            t.sites[(rank, r.get("id"))] = r
    return _fold_begins([r for r in recs if r.get("op") != "site"])


def _build(t: Trace, raw_ranks: Dict[int, List[dict]]) -> None:
    _build_folded(t, {rank: _fold(t, rank, recs) for rank, recs in raw_ranks.items()})


def _build_folded(t: Trace, folded: Dict[int, List[dict]]) -> None:
    # the records of each rank as _fold left them. One sequence of records per rank, or per chain of a rank whose threads the tracer followed
    # (stretto.chains); proc_recs keeps each rank's records in file order
    proc_recs = split(t, folded, lambda ch, i, r: Rec(ch, i, r["op"], r))
    if t.multi:

        for rank, recs in proc_recs.items():
            if rank in t.chains:
                for k, rec in enumerate(recs):
                    t.fpos[(rec.rank, rec.idx)] = k
    for rank, recs in folded.items():
        for r in recs:
            if r["op"] == "init":
                t.np = max(t.np, r.get("np", 0))
                t.version = max(t.version, r.get("version", 1))
                t.thread_level = max(t.thread_level, r.get("thread", 0))
                if "node" in r:
                    t.node[rank] = r["node"]
                if "guard" in r:
                    t.guard[rank] = r["guard"]
                if r.get("atomics"):
                    t.atomics.add(rank)
            elif r["op"] == "overflow":
                what = r.get("what")
                if what in ("site table", "guard table"):
                    # call sites stop being named, or the buffer guard stops following buffers:
                    # the communication records are whole
                    t.warnings.append(f"rank {rank}: the tracer's {what} overflowed; later records of that kind may be incomplete")
                else:
                    # the message table: the Mrecv/Imrecv of a probed message lost its envelope
                    t.incomplete.append(("tracer-overflow", f"the tracer's {what} overflowed on rank {rank}, so later records lack fields"))
            elif r["op"] == "unmodelled":
                t.unmodelled.append((rank, r.get("call", "?")))
        t.guards.extend(rec for rec in proc_recs[rank] if rec.op == "guard")
        if not any(r["op"] == "finalize" for r in recs):
            t.truncated.append(rank)
    if t.np:
        t.missing = [r for r in range(t.np) if r not in t.ranks]
        if t.missing:
            t.incomplete.append(("missing-ranks", f"ranks {t.missing} have no trace file"))
    all_ranks = list(range(t.np)) if t.np else sorted(t.ranks)
    comm_map = _comm_ids(t, folded, all_ranks)   # (rank, local id) -> global id

    def gid(rank: int, local: int) -> int:
        return comm_map.get((rank, local), local)

    def worldg(comm_gid: int, r: Optional[int], rank: Optional[int] = None) -> Optional[int]:
        """Translate a comm-local rank to a world rank (on an intercommunicator the peer
        ranks name the remote group, which differs per side)."""
        if r is None or r < 0:
            return r
        members = t.comm_ranks_by_rank.get((rank, comm_gid)) if rank is not None else None
        if members is None:
            members = t.comm_ranks.get(comm_gid)
        if members is None or r >= len(members):
            return r
        return members[r]

    def world(rank: int, comm_local_id: int, r: Optional[int]) -> Optional[int]:
        return worldg(gid(rank, comm_local_id), r, rank)

    def src_of(raw: dict) -> int:
        if raw.get("anysrc"):
            return ANY
        return raw["src"]

    def tag_of(raw: dict) -> int:
        if raw.get("anytag"):
            return ANY
        return raw["tag"]

    # pass 1: operations
    legacy_null: Dict[str, List[int]] = {}      # MAY_BE_NULL creations in a version-1 trace, by name: ranks
    for rank, recs in proc_recs.items():
        nsend: Dict[int, int] = {}            # per chain (the rank itself when it has one)
        nrecv: Dict[int, int] = {}
        nprobe: Dict[int, int] = {}
        coll_ord: Dict[int, int] = {}
        pending_req: Dict[int, object] = {}
        cancelled_ops: List[object] = []       # the operations a cancel record names
        status_at: Dict[int, dict] = {}        # request -> the first MPI_Request_get_status that found it complete
        # a request another chain completed, tested or cancelled: that call names the request, so its
        # posting returned before it (premise P-T9, docs/threads.md section 15), an edge the clocks may
        # lack (pika hands requests over through atomics); (posting chain, idx, chain, idx)
        handed: List[Tuple[int, int, int, int]] = []

        def hand(obj, ch: int, idx: int) -> None:
            if ch != obj.rank:
                handed.append((obj.rank, obj.idx, ch, idx))
        for rec in recs:
            raw = rec.raw
            op = rec.op
            blocked = op == "blocked"
            call = raw.get("call") if blocked else op
            if call == "send":
                if raw.get("procnull"):
                    continue
                mode = raw.get("mode", "std")
                nb = mode in ("isend", "issend", "ibsend", "irsend")
                comm = gid(rank, raw["comm"])
                ch = rec.rank
                s = Send((ch, nsend.get(ch, 0)), ch, rec.idx, world(rank, raw["comm"], raw["dst"]), raw["tag"], comm,
                         raw["count"], raw["tsize"], not nb, mode, raw.get("req"), tsig=raw.get("tsig"),
                         data=raw.get("data"), proc=rank, iseq=raw.get("iseq"), sum=raw.get("sum"),
                         buf=tuple(raw["buf"]) if raw.get("buf") else None, dense=bool(raw.get("dense")))
                nsend[ch] = nsend.get(ch, 0) + 1
                if blocked:
                    s.completed = False
                t.sends[s.key] = s
                if nb:
                    s.completed = False      # until a wait/test completes the request
                    if raw.get("req") is not None:
                        pending_req[raw["req"]] = s
            elif call in ("recv", "irecv"):
                if raw.get("procnull"):
                    continue
                nb = call == "irecv"
                comm = gid(rank, raw["comm"])
                ch = rec.rank
                r = Recv((ch, nrecv.get(ch, 0)), ch, rec.idx, world(rank, raw["comm"], src_of(raw)), tag_of(raw), comm,
                         raw["count"], raw["tsize"], not nb, raw.get("req"),
                         widx=raw.get("widx"), tsig=raw.get("tsig"), mrecv=bool(raw.get("mrecv")),
                         proc=rank, iseq=raw.get("iseq"), buf=tuple(raw["buf"]) if raw.get("buf") else None,
                         dense=bool(raw.get("dense")))
                nrecv[ch] = nrecv.get(ch, 0) + 1
                if blocked:
                    r.completed = False
                elif not nb:
                    r.msrc = world(rank, raw["comm"], raw.get("msrc"))
                    r.mtag, r.mcount, r.sum = raw.get("mtag"), raw.get("mcount"), raw.get("sum")
                    r.cancelled = bool(raw.get("cancelled"))
                    if r.msrc is None or r.cancelled:
                        r.completed = r.completed and not r.cancelled
                else:
                    r.completed = False   # until a wait completes it
                    if raw.get("req") is not None:
                        pending_req[raw["req"]] = r
                t.recvs[r.key] = r
            elif call == "wait":
                if raw.get("kind") == "getstatus":
                    # MPI_Request_get_status leaves the request to a later wait or test, but a
                    # true flag is a result, as a successful test's is: the operation completed
                    # there, so it is its completion node (a false flag, like a failed test,
                    # says nothing, since the model has no progress guarantee)
                    if not blocked and raw.get("flag"):
                        for q in raw.get("reqs", []):
                            if q is not None and q >= 0 and q in pending_req:
                                status_at.setdefault(q, {**raw, "idx": rec.idx, "chain": rec.rank})
                    continue
                if raw.get("kind") in ("waitany", "testany", "waitsome", "testsome"):
                    t.waitany.append(rec)
                if blocked:
                    continue
                for d in raw.get("done", []):
                    q = d.get("req")
                    if q is None or q < 0:
                        continue
                    obj = pending_req.pop(q, None)
                    if obj is None:
                        continue
                    st = status_at.pop(q, None)
                    obj.complete_idx = rec.idx if st is None else st["idx"]
                    ch = st["chain"] if st is not None else rec.rank
                    if ch != obj.rank:
                        # a request completed by a thread other than the one that started it: its
                        # completion node lies on that thread (Send.complete_at, a hand-off)
                        obj.complete_chain = ch
                    hand(obj, ch, obj.complete_idx)
                    hand(obj, rec.rank, rec.idx)
                    obj.completed = True
                    if isinstance(obj, Send):
                        obj.sumc = d.get("sumc")
                    if isinstance(obj, Send) and "cancelled" in d:
                        obj.cancelled = bool(d["cancelled"])       # the completion status is authoritative
                    if isinstance(obj, Recv):
                        obj.msrc = worldg(obj.comm, d.get("msrc"), rank)
                        obj.mtag, obj.mcount, obj.sum = d.get("mtag"), d.get("mcount"), d.get("sum")
                        obj.cancelled = bool(d.get("cancelled"))
                        if obj.msrc is None or obj.cancelled:
                            obj.completed = False
            elif call == "cancel":
                obj = pending_req.get(raw.get("req"))
                if isinstance(obj, (Send, Recv)):
                    cancelled_ops.append(obj)
                if isinstance(obj, Send):
                    obj.cancelled = True     # provisional; the completion status (if any) decides
                if isinstance(obj, Recv) and obj.cancel_idx is None:
                    obj.cancel_idx = rec.idx
                    if rec.rank != obj.rank:
                        obj.cancel_chain = rec.rank       # cancelled by another thread
                if obj is not None:
                    hand(obj, rec.rank, rec.idx)
            elif call == "reqfree":
                obj = pending_req.pop(raw.get("req"), None)
                st = status_at.pop(raw.get("req"), None)
                if obj is not None:
                    hand(obj, rec.rank, rec.idx)
                if obj is not None and st is not None:
                    hand(obj, st["chain"], st["idx"])
                    _complete_at_status(obj, st, worldg, rank)
                elif isinstance(obj, Recv) and raw.get("cancelled") is not None:
                    # a cancelled receive the tracer waited for in place of the free (since 29 Oct
                    # 2026): the record has the cancel's outcome, and the status if it failed
                    _complete_at_status(obj, {**raw, "idx": rec.idx, "chain": rec.rank}, worldg, rank)
                elif isinstance(obj, Recv):
                    obj.freed = True         # the receive completes unobserved: its message is not an orphan
            elif call == "cancelstatus":
                # a cancelled receive the program never completed, tested by the tracer at
                # MPI_Finalize; null: still incomplete there, its outcome unknown
                obj = pending_req.get(raw.get("req"))
                if isinstance(obj, Recv) and raw.get("cancelled") is not None:
                    del pending_req[raw.get("req")]
                    _complete_at_status(obj, {**raw, "idx": rec.idx, "chain": rec.rank}, worldg, rank)
            elif call == "probe":
                if raw.get("procnull"):
                    continue                   # a probe of MPI_PROC_NULL returns at once and observes nothing
                comm = gid(rank, raw["comm"])
                ch = rec.rank
                p = Probe((ch, nprobe.get(ch, 0)), ch, rec.idx, world(rank, raw["comm"], src_of(raw)), tag_of(raw), comm,
                          raw.get("kind", "probe"), bool(raw.get("flag", 1)),
                          world(rank, raw["comm"], raw.get("msrc")), raw.get("mtag"), pidx=raw.get("pidx"),
                          proc=rank, iseq=raw.get("iseq"))
                nprobe[ch] = nprobe.get(ch, 0) + 1
                if blocked:
                    p.completed = False
                t.probes[p.key] = p
            elif call == "coll":
                comm = gid(rank, raw["comm"])
                k = coll_ord.get(comm, 0)
                coll_ord[comm] = k + 1
                root = raw.get("root")
                root = None if root is None or root < 0 else world(rank, raw["comm"], root)
                c = Coll(rec.rank, rec.idx, raw["name"], comm, k, root, raw.get("req"), din=raw.get("din"), dout=raw.get("dout"),
                         sig=(raw.get("count"), raw.get("tsize"), raw.get("tsig")),
                         proc=rank)
                if raw.get("srcs") is not None:   # comm ranks of a neighbourhood collective's sources
                    c.srcs = tuple(world(rank, raw["comm"], s) for s in raw["srcs"])
                if blocked:
                    c.completed = False
                elif c.req is not None:
                    c.completed = False
                    pending_req[c.req] = c
                t.colls.append(c)
            elif op == "comm":
                name, req, cid = raw.get("name"), raw.get("req"), raw.get("id", -1)
                if name == "free":
                    over = gid(rank, cid)
                elif name in ON_RESULT:
                    if cid is None or cid < 0:
                        continue
                    over = gid(rank, cid)
                elif name in ON_PARENT:
                    if name == "idup" and req is not None and cid is not None and cid >= 0:
                        continue           # the communicator of a started MPI_Comm_idup, registered at its completion
                    if name in MAY_BE_NULL and t.version < 2:
                        legacy_null.setdefault(name, []).append(rank)
                        continue
                    parent = raw.get("parent", -1)
                    if parent is None or parent < 0:
                        t.incomplete.append(("creation-unknown", f"rank {rank} created a communicator ({creation_call(name)}) "
                                             "from one the trace does not know"))
                        continue
                    over = gid(rank, parent)
                else:
                    continue               # world, self, unknown: registrations, not calls
                k = coll_ord.get(over, 0)
                coll_ord[over] = k + 1
                # an MPI_Comm_idup (since 22 Oct 2026 recorded at its call, with its request) is a
                # nonblocking collective; in older traces only its completion is recorded, and the
                # collective is placed there, after its real issue, which constrains more
                c = Coll(rec.rank, rec.idx, "comm_" + name, over, k, None, req if name == "idup" else None, proc=rank)
                if c.req is not None:
                    c.completed = False
                    pending_req[c.req] = c
                t.colls.append(c)
        for q, st in status_at.items():        # found complete, and no later call returned it
            obj = pending_req.get(q)
            if obj is not None:
                hand(obj, st["chain"], st["idx"])
                _complete_at_status(obj, st, worldg, rank)
        # a receive whose cancel succeeded is modelled: posted until its cancel, never matched
        # (Trace.withdrawn, docs/model.md §2b). A send whose cancel succeeded withdrew a message at
        # a point no matching rule describes, and a cancel whose outcome the trace does not have
        # may have withdrawn either; a cancel that failed changed nothing (an implementation may
        # always let it fail)
        for obj in cancelled_ops:
            returned = obj.complete_idx is not None      # a completion call returned the request
            if returned and obj.cancelled and isinstance(obj, Send):
                t.unmodelled.append((rank, "Cancel (succeeded)"))
            elif not returned:
                t.unmodelled.append((rank, "Cancel (outcome not recorded)"))
        if handed and rank in t.chains:
            t.handoffs += len({(a, ia) for a, ia, _, _ in handed})
            add_edges(t, rank, recs, handed)
    if legacy_null:
        t.incomplete.append(("creation-unknown",
                             "the tracer that made this trace (before 22 Oct 2026) wrote no record of "
                             + ", ".join(creation_call(n) for n in sorted(legacy_null))
                             + " at a rank that obtained MPI_COMM_NULL, so the ranks that took part in these "
                             "collectives are not known (recorded on ranks "
                             + str(sorted({r for v in legacy_null.values() for r in v})) + ")"))
    t.index()
    _reconstruct_observed(t)
    poll_segments(t)
    # call sites, 4 bytes per record, before the dictionaries that name them go
    if t.sites:
        for rank, recs in t.ranks.items():
            ids = array("i", [-1]) * len(recs)
            for rec in recs:
                sid = rec.raw.get("site") if rec.raw is not None else None
                if sid is not None:
                    ids[rec.idx] = sid
            t._site_ids[rank] = ids
    # the bulk of a trace is point-to-point and collective records whose fields now live in
    # Send/Recv/Coll objects: drop their dictionaries (a third of the memory on large traces).
    # Blocked calls, waits, probes and the rest keep theirs; the report reads them.
    for recs in t.ranks.values():
        for rec in recs:
            if rec.op in ("send", "recv", "irecv", "coll"):
                rec.raw = None


POLL_KINDS = ("test", "testall", "testany", "testsome", "getstatus")   # wait records that may fail
# records that are not calls of the program, or that a replay need not have (the buffer guard's)
NOT_CALLS = ("overflow", "guard")


def failed_poll(rec: Rec) -> bool:
    """Is rec a poll that returned false: an Iprobe or Improbe with flag 0, a Test* or an
    MPI_Request_get_status that found nothing complete? These are the records the tracer
    passes to rb_emit_kind as failed polls."""
    raw = rec.raw
    if raw is None:
        return False
    if rec.op == "probe":
        return raw.get("flag", 1) == 0
    return rec.op == "wait" and raw.get("kind") in POLL_KINDS and raw.get("flag", 1) == 0


def poll_segments(t: Trace) -> None:
    """Number the poll segments of every rank: a segment is a maximal run of failed polls, of
    any kind, with no other record between them. A polling loop is one segment however many
    times it spins, since the replay library sees one call per iteration and the tracer folds
    repeats into one record; what ends a segment is a call that is not a failed poll, which a
    program consistent with the trace issues at the same point in every run that follows it.
    Side records that are not the program's calls (a table overflow, the buffer guard's
    records) are skipped.

    Each failed poll also gets its key (Trace.poll_key): the number of the rank's calls before
    it that are not failed polls. The flip pin (replay/pin.h, STRETTO_PIN_FLIP) names a failed
    poll by its key, which the replay library counts the same way. A segment's polls share
    one key, and two segments never do; but a replay of the same calls can have fewer or more
    segments before a given one, since a loop that finds a message at once does not fail
    between two of its calls, and the key does not change with that."""
    for rank, recs in t.ranks.items():
        seg, inside, calls = 0, False, 0
        for rec in recs:
            if rec.op in NOT_CALLS:
                continue
            if failed_poll(rec):
                if not inside:
                    seg, inside = seg + 1, True
                t.poll_seg[(rank, rec.idx)] = seg - 1
                t.poll_key[(rank, rec.idx)] = calls
            else:
                inside = False
                calls += 1


def _complete_at_status(obj, st: dict, worldg, rank: int) -> None:
    """A request that an MPI_Request_get_status record st found complete and that no later wait
    or test returned (freed, or never completed): it completed at st. A receive's status is in
    st when the tracer wrote it there (since 22 Oct 2026); without it the receive's message is
    unknown and the receive counts as freed, which the analysis treats as unmatched."""
    obj.complete_idx = st["idx"]
    if st.get("chain", obj.rank) != obj.rank:
        obj.complete_chain = st["chain"]
    obj.completed = True
    if isinstance(obj, Recv):
        obj.msrc = worldg(obj.comm, st.get("msrc"), rank)
        obj.mtag, obj.mcount = st.get("mtag"), st.get("mcount")
        obj.cancelled = bool(st.get("cancelled"))
        if obj.msrc is None or obj.cancelled:
            obj.completed = False
            obj.freed = not obj.cancelled


def _comm_ids(t: Trace, folded: Dict[int, List[dict]], all_ranks: List[int]) -> Dict[Tuple[int, int], int]:
    """Assign global communicator ids. Key = (tuple of world ranks, gord)."""
    keys: Dict[Tuple[Tuple[int, ...], int], int] = {}
    world_key = (tuple(all_ranks), 0)
    keys[world_key] = WORLD
    t.comm_ranks[WORLD] = list(all_ranks)
    t.comm_members[WORLD] = list(all_ranks)
    mapping: Dict[Tuple[int, int], int] = {}
    for rank in folded:
        mapping[(rank, 0)] = WORLD
        self_key = ((rank,), 0)
        if self_key not in keys:
            keys[self_key] = len(keys)
            t.comm_ranks[keys[self_key]] = [rank]
            t.comm_members[keys[self_key]] = [rank]
        mapping[(rank, 1)] = keys[self_key]
    for rank, recs in folded.items():
        for r in recs:
            if r.get("op") != "comm" or r.get("id", -1) is None or r.get("id", -1) < 0:
                continue
            if r.get("name") == "free":
                continue
            if "ranks" in r:
                members = r.get("members", r["ranks"])   # an intercommunicator: both groups
                key = (tuple(members), r.get("gord", 0))
                if key not in keys:
                    keys[key] = len(keys)
                    t.comm_members[keys[key]] = list(members)
                g = keys[key]
                if g not in t.comm_ranks or not r.get("inter"):
                    t.comm_ranks[g] = list(r["ranks"])
                if r.get("inter"):
                    # src/dst on this rank's side name the remote group: per-rank translation
                    t.comm_ranks_by_rank[(rank, g)] = list(r["ranks"])
                mapping[(rank, r["id"])] = g
            else:
                mapping[(rank, r["id"])] = r["id"]   # old traces: keep the local id
                t.comm_ranks.setdefault(r["id"], list(all_ranks))
                t.comm_members.setdefault(r["id"], list(all_ranks))
    return mapping


def _reconstruct_observed(t: Trace) -> None:
    """Pair every completed receive with its send, using non-overtaking: receives are
    processed in posting order per rank; each takes the earliest unconsumed send from the
    (msrc -> rank, comm, mtag) queue. Probes see the earliest send not consumed by
    receives posted before them. A send whose cancellation succeeded never reached its
    destination, so it is in no queue. Linear: one pointer per queue."""
    queues: Dict[Tuple[int, int, int, int], List[Send]] = {}
    if t.multi:
        # several chains (stretto.chains): a rank's sends and receives in the order MPI saw them
        from .chains import physical_key
        order = lambda x: (x.proc, physical_key(t, x))
        ranks = sorted({x for x in t.proc.values()})
        events_of = lambda rank: sorted([r for ch in t.chains_of(rank) for r in t.recvs_of(ch)]
                                        + [p for p in t.probes.values() if p.proc == rank], key=order)
    else:
        order = lambda s: (s.rank, s.idx)
        ranks = sorted(t.ranks)
        events_of = lambda rank: sorted(list(t.recvs_of(rank)) + [p for p in t.probes.values() if p.rank == rank],
                                        key=lambda x: x.idx)
    for s in sorted(t.sends.values(), key=order):
        if not s.cancelled:
            queues.setdefault((s.proc, s.dst, s.comm, s.tag), []).append(s)
    ptr: Dict[Tuple[int, int, int, int], int] = {}
    sendless: List[str] = []
    for rank in ranks:
        events = events_of(rank)
        reserved: Dict[Tuple[int, int, int, int], List[Send]] = {}   # removed by Mprobe, awaiting Mrecv
        mine: Dict[tuple, List[Send]] = {}                           # the same per chain (several threads)
        for e in events:
            if isinstance(e, Probe):
                if not e.flag or e.msrc is None:
                    continue
                key = (e.msrc, rank, e.comm, e.mtag)
                q = queues.get(key)
                i = ptr.get(key, 0)
                if q and i < len(q):
                    e.seen = q[i].key
                    if e.kind in ("mprobe", "improbe"):   # consuming: the message leaves the queue here
                        q[i].reserved_idx = e.idx
                        if t.multi and rank in t.chains:
                            # gone for the receives the Mprobe precedes
                            q[i].reserved_fn = lambda r, p=e: not t.hb.before(p.rank, p.idx, r.rank, r.idx)
                        reserved.setdefault(key, []).append(q[i])
                        if t.multi:
                            mine.setdefault((e.rank, key), []).append(q[i])   # its thread receives it
                        ptr[key] = i + 1
                continue
            if e.freed and not e.completed and e.src != ANY and e.tag != ANY:
                # freed while pending: it stays posted and takes the earliest message of its
                # channel by non-overtaking, though no record says when (rqfreeb of MPI-CorrBench)
                key = (e.src, rank, e.comm, e.tag)
                q = queues.get(key)
                i = ptr.get(key, 0)
                if q and i < len(q):
                    t.observed[e.key] = q[i].key
                    ptr[key] = i + 1
                continue
            if not e.completed or e.msrc is None:
                continue
            key = (e.msrc, rank, e.comm, e.mtag)
            if e.mrecv and t.multi and mine.get((e.rank, key)):
                s = mine[(e.rank, key)].pop(0)
                reserved[key].remove(s)
                t.observed[e.key] = s.key
                continue
            if e.mrecv and reserved.get(key):
                t.observed[e.key] = reserved[key].pop(0).key
                continue
            q = queues.get(key)
            i = ptr.get(key, 0)
            if not q or i >= len(q):
                t.warnings.append(f"{e}: completed from {e.msrc} tag {e.mtag} but no such send in the trace")
                sendless.append(f"{e} from {e.msrc} tag {e.mtag}")
                continue
            t.observed[e.key] = q[i].key
            ptr[key] = i + 1
    if sendless:
        # a sender the tracer did not see (a library calling PMPI directly, as Open MPI's Fortran
        # bindings do, or a rank without a trace file): the happens-before lacks these messages
        t.incomplete.append(("unmatched-completions",
                             f"{len(sendless)} receive(s) took a message that no send in the trace matches "
                             f"(first: {sendless[0]}): a sender that was not traced, such as a Fortran library "
                             "under Open MPI, or a rank without a trace file"))
    if t.multi:
        # the reconstruction of a split rank rests on the order of the postings (premise P-T4 of
        # docs/threads.md): a pair whose sizes disagree shows that it does not hold
        for rk, sk in t.observed.items():
            r, s = t.recvs[rk], t.sends[sk]
            if r.proc in t.chains or s.proc in t.chains:
                if r.mcount is not None and r.tsize and s.tsize and r.mcount * r.tsize != s.bytes:
                    t.incomplete.append(("reconstruction", f"{r} took {r.mcount * r.tsize} B but its reconstructed "
                                         f"message {s} has {s.bytes} B: the observed matching of the threads is not known"))
                    break
