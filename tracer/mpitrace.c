/* Stretto PMPI tracer. One JSON record per MPI event, per rank, in
   $STRETTO_TRACE_DIR/rank-<r>.jsonl (default ./traces). Builds with the system MPI.

   Compile with -DSTRETTO_PIN_ONLY to get the replay library: same interposition, same
   wildcard counting and pinning, no file output.

   Record kinds (all carry "r" and "seq"):
     init      np, thread (provided level), version (of this format, TRACE_VERSION),
               node (the lowest world rank on this rank's node, by MPI_COMM_TYPE_SHARED),
               [issue:1] (MPI_THREAD_MULTIPLE: the issue lock and the blocking rewrite are on,
               and point-to-point records carry iseq), [lockorder:1] (records carry hafter and
               locks where they apply), [atomics:1] (code compiled with ThreadSanitizer's
               instrumentation ran and its atomics are recorded, section "atomics": their edges
               are in after and hafter), [threads:0] (STRETTO_THREADS=0: the
               synchronisation between threads is not followed, no record carries after).
   Threads (format 3, section "threads" at the end of the file). A rank's records form one
   chain per thread of control: a POSIX thread, the implicit task of OpenMP thread j > 0
   of a parallel region, or an explicit OpenMP task. Chain 0 is the thread that initialised
   MPI; the records of every other chain carry tid (its chain id), and before a chain's first
   record a side record
     chain     id, name, parent, kind(pthread|omp|task) names it: chain 0 is "0", the k-th thread
               created by chain c is "c.k", the implicit task of thread j of the p-th parallel
               region entered by chain c is "c/p.j", the k-th explicit task created by chain c
               is "c~k" (k and p count from 0). With STRETTO_OMP_CHAINS=thread the implicit
               tasks of thread j > 0 in all the parallel regions chain c enters are one chain,
               "c/t.j" (the regions' fork and join order them already; a code that enters a
               region per time step otherwise makes a chain per region and step).
   A record other than overflow, guard, unordered, chain, task and overlap (communicator
   records included: they are collectives of the model) carries after:[[c,s,kc,ka],...] when
   other chains' synchronisation now precedes it. Every chain counts the synchronisation
   operations the wrappers act on (acquires, releases, barrier waits, thread creation and end,
   the fork and join of a parallel region, task creation and end, taskwaits and taskgroup
   ends), from 1; an entry says that chain c's operation number kc, made after its record with
   seq s (and before its next record), happens before this chain's operation number ka, made
   since this chain's previous record (ka 0: the chain's start, the entries of its creator's
   clock at the creation or fork and, for a task, of the sibling tasks it depends on). Per chain c
   only the latest (s, then kc) is written. A barrier wait has one ordinal for its arrival and
   its departure. So the order of several synchronisation points between two records of one
   chain is known: a join of B after a creation of A, with no record between, has the larger
   ordinal on the joining chain. Since 30 Oct 2026 (init lockorder:1) a record also carries
   hafter, the same deltas of the hard happens-before (without the edges between two critical
   sections of one lock that both contain a record; written only where they differ from
   after), and locks:[[lid,n,k,type],...], the lock events of the chain since its previous
   record (section "critical sections"). Under
   issue:1 every posting of a point-to-point operation (send, recv, irecv, a Start, the
   receive half of a sendrecv, a probe that found a message) carries iseq, the order in which
   the rank posted it, among all its threads. Further side records:
     overlap   two threads were inside MPI calls at once below MPI_THREAD_MULTIPLE (once)
     task      what(untracked|detach): an MPI call was made inside an explicit OpenMP task that
               is no chain (a taskloop's), or after a detached task was created (once)
     unordered call: a posting the issue lock does not order (MPI_Sendrecv_replace; once)
     locks     locks: a chain's lock events after its last record, written when the chain ends
     overflow  with what "chain table": more than MAXCH chains (256 unless the build sets it) wrote records (later chains: tid -1);
               "atomics table": STRETTO_ATOMICS_MAX atomic locations have clocks (later ones: none)
     begin     call=<recv|wait|probe|coll|send> + the call's arguments; emitted BEFORE a
               potentially blocking call. The loader drops a begin followed by its
               record; an unpaired begin means the rank was killed inside that call.
     send      mode(std|ssend|bsend|rsend|isend|issend|ibsend|irsend), dst, tag, comm,
               count, tsize, tsig (a named type's name, or a derived type flattened into
               "MPI_INT*4,MPI_DOUBLE*2"), [req], [procnull], [persistent], [data], [sum], [buf, dense]
     recv      src, tag, comm, count, tsize, tsig, [anysrc], [anytag], [procnull], [widx],
               msrc, mtag, mcount (null when unknown), [cancelled], [pinned], [sum], [buf, dense]
     irecv     same arguments plus req ([mrecv] on both: Mrecv/Imrecv of a probed message;
               [persistent] for a Start, whose [pinned] receive ran as a shadow request)
     wait      kind(wait|waitall|waitany|waitsome|test|testall|testany|testsome), [idx],
               reqs:[ids], done:[{req, [msrc, mtag, mcount, cancelled, sum, sumc]}]; a send request that
               was cancelled carries cancelled:0|1 (did the cancel succeed)
     pollrepeat n: the previous record (a failed Test* or Iprobe/Improbe) repeated n more
               times; busy-polling loops are summarised instead of written per iteration
     cancel    req
     reqfree   req (MPI_Request_free: the operation completes unobserved); of a receive the
               program cancelled, the tracer waits for it instead of freeing it (local for a
               cancelled operation), and the record has cancelled:0|1 and, for 0, the status
     cancelstatus req, cancelled:1|0|null: at MPI_Finalize, a receive the program cancelled
               and never completed, tested once: the cancel succeeded, the receive took the
               message of its status (0), or it is still incomplete (null)
     probe     kind(probe|iprobe|mprobe|improbe), src, tag, comm, [anysrc], [anytag], flag,
               [msrc, mtag, mbytes], [pidx] (the probe's ordinal among the rank's wildcard
               probes, what STRETTO_PIN_PROBE counts; a pin with an envelope ordinal counts the
               probes of its communicator and tag argument instead, replay/pin.h)
     coll      name, comm, root(-1 if none), count, tsize, [req], [din], [dout]
     comm      name, parent(local id), id(local id), ranks:[world ranks in comm-rank order],
               gord (creation ordinal of that group); an intercommunicator carries
               inter:1, ranks = the remote group (what src/dst mean there), local = the
               local group, members = both sorted (its identity across ranks). Written after
               a constructor returns, at every member: id -1 when this member obtained
               MPI_COMM_NULL. An MPI_Comm_idup writes one with id -1 and its req at the call,
               and one with the new id and the same req when the request completes; name free
               (parent -1) is MPI_Comm_free or MPI_Comm_disconnect. The analysis makes each
               creation and release a collective of the communicator it is collective over.
     bufattach size | bufdetach
     overflow  what: a fixed table filled up and later records may be incomplete
     unmodelled call: a call whose communication the analysis does not model (one-sided
               windows, neighbourhood collectives, dynamic processes, generalised requests,
               MPI-IO (with STRETTO_MPIIO=coll only its nonblocking, split, ordered and shared
               pointer calls: section "outside the model"), MPI-4 Isendrecv, partitioned,
               large-count and session calls, the Start of
               a persistent collective); the analysis then reports observed findings only. The Start of
               a partitioned request the guard follows carries its req.
     site      id, obj, addr, base: a call site met for the first time, written just before
               the first record from it; records from user code carry site:id. obj is the
               object holding the return address of the MPI call (the executable or a library,
               such as a language binding), addr that address and base the object's load
               address, so addr - base is the same in every process
     abort     code
     finalize  [truncated]
     guard     what, req: with STRETTO_GUARD=1 (see "buffer guard" below), a buffer that the
               pending operation with request id req owns was misused. what=access: the
               application touched it before the completion, kind read|write, off its byte
               offset from the buffer argument, site the instruction that faulted (not a return
               address); what=modified: a send buffer's checksum at the completion differs from
               the one at the call; what=overlap: the buffer of call (an MPI function name, with
               its request id if it has one) overlaps the operation's, and one of the two
               writes to it; an access record of a chain other than 0 carries its tid, and with
               several chains or STRETTO_BUFS=1 at:[s, k], the seq of the faulting chain's last
               record and its count of synchronisation operations at the fault (with STRETTO_BUFS=1
               the faults of threads that never call MPI are recorded too). The init record carries guard:1 when the guard is on, guard:0 when
               it was asked for and is off (MPI_THREAD_MULTIPLE).
   A record of kind wait with kind getstatus (MPI_Request_get_status) leaves its request to a
   later completion call; with flag 1 the operation has completed, and a receive's record
   carries its msrc, mtag and mcount.
   Ranks in send/recv records are comm-local; the loader translates them.

   Payloads (STRETTO_PAYLOAD=<bytes>, off when unset or 0): a send carries data, the message
   packed with MPI_Pack in hexadecimal, and a blocking collective of a fixed-size shape
   (bcast, reduce, allreduce, scan, exscan, gather, scatter, allgather, alltoall) carries din,
   what this rank contributes, and dout, what it receives, wherever the shape gives it one; a
   buffer whose packed size exceeds the limit is written as <field>big:<size> instead, and an
   MPI_IN_PLACE one not at all. They let a rank be rerun alone on the recorded messages, which
   is how level L2 learns what it does after a result the trace did not record. */
#define _GNU_SOURCE
#include <mpi.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <link.h>
#include <pthread.h>
#include <sched.h>
#include <semaphore.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <ucontext.h>
#include <unistd.h>
#include "../replay/pin.h"

#ifndef STRETTO_PIN_ONLY
/* The tracer wraps pthread_mutex_lock and pthread_mutex_unlock (section "threads" at the end
   of the file) to follow the program's synchronisation. Its own locks must not go through
   those wrappers: every internal use below is redirected to the real functions. */
static int stretto_real_lock(pthread_mutex_t *m);
static int stretto_real_unlock(pthread_mutex_t *m);
#define pthread_mutex_lock(m) stretto_real_lock(m)
#define pthread_mutex_unlock(m) stretto_real_unlock(m)
#endif

/* MPI-4 calls that the library declares. tracer/Makefile probes for them (STRETTO_PROBED), since
   MPI_VERSION is not enough: Open MPI 5 says 3.1 and provides much of MPI 4.0, but not the
   large-count calls. Built without the probes (the replay library), MPI_VERSION decides. */
#ifdef STRETTO_PROBED
#  ifdef STRETTO_HAVE_MPI4
#    define STRETTO_MPI4 1
#  endif
#  ifdef STRETTO_HAVE_LARGE_COUNT
#    define STRETTO_LARGE_COUNT 1
#  endif
#elif MPI_VERSION >= 4
#  define STRETTO_MPI4 1
#  define STRETTO_LARGE_COUNT 1
#endif

/* ------------------------------------------------------------------ state */
/* The trace format, in the init record. 2 (22 Oct 2026): every member of a communicator
   creation records it, a MPI_COMM_NULL result included, and an MPI_Comm_idup is recorded at its
   call; the analysis takes traces without the field as version 1. 3 (29 Oct 2026): records
   name their chain (tid, chain records), carry the happens-before between chains (after), and
   under MPI_THREAD_MULTIPLE the order in which point-to-point operations were posted (iseq). */
#define TRACE_VERSION 3
static FILE *g_out = NULL;
static int g_rank = -1;
static long g_seq __attribute__((unused)) = 0;
static int g_truncated = 0;
static long g_payload = 0;        /* STRETTO_PAYLOAD: record message contents up to this many bytes */
static pthread_mutex_t g_mu = PTHREAD_MUTEX_INITIALIZER;

#ifndef STRETTO_PIN_ONLY
/* ------------------------------------------------------------- trace writer
   Since 5 Dec 2026 the records reach the rank's file through a shared mapping of it: g_out is a
   stdio stream whose writes are copied into the mapped window (tw_write), so the fflush that
   ends every record costs a copy instead of a write(2). A copied byte is in the page cache at
   once, so the file keeps every record written before the process ended, however it ended
   (SIGKILL included), as it did when each record was written by write(2). The file is
   allocated a window ahead (posix_fallocate: a full disk fails the write instead of raising
   SIGBUS in the program) and cut to the bytes written when the stream is closed
   (MPI_Finalize), at MPI_Abort, at exit, and on a signal that ends the process (the harness's
   SIGTERM at its timeout, a fatal fault: tw_signal). A process that had no chance to cut it
   (SIGKILL, _exit) leaves zero bytes after its last record, up to the window's end, which the
   loader drops (stretto.trace.load). Where the file cannot be mapped, g_out is the plain file,
   flushed per record as before. The bytes of the file are the same either way. */
#define TW_MIN (64L << 10)        /* the first window; each next one is as large as the file before it */
#define TW_MAX (8L << 20)         /* up to this */
static int g_tw_fd = -1;
static pid_t g_tw_pid;            /* the process that writes the file: a forked child never cuts it */
static char *g_tw_map;            /* the window: file offsets [g_tw_base, g_tw_base + g_tw_len) */
static off_t g_tw_base, g_tw_len, g_tw_pos;   /* g_tw_pos: bytes of the window written */
static off_t g_tw_end;            /* file offset after the last byte written (atomic: tw_signal reads it) */
static int g_tw_cut;              /* the file was cut at g_tw_end: allocate the window again before a copy */
static int g_tw_err;              /* a window could not be allocated or mapped: the stream fails */
static int g_tw_child;            /* a forked child: what its stdio flushes never reaches the file */
static struct sigaction g_tw_prev[NSIG];   /* the actions tw_signal hands a signal on to */

static int tw_window(void) {      /* map the next window */
    off_t base = g_tw_base + g_tw_len, len = base < TW_MIN ? TW_MIN : base > TW_MAX ? TW_MAX : base;
    if (g_tw_map) { munmap(g_tw_map, g_tw_len); g_tw_map = NULL; }
    if (posix_fallocate(g_tw_fd, base, len) != 0) return -1;
    void *m = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, g_tw_fd, base);
    if (m == MAP_FAILED) return -1;
    g_tw_map = m; g_tw_base = base; g_tw_len = len; g_tw_pos = 0;
    return 0;
}
static ssize_t tw_write(void *cookie, const char *buf, size_t n) {
    (void)cookie;
    size_t done = 0;
    if (g_tw_child) return n;
    if (__atomic_load_n(&g_tw_cut, __ATOMIC_ACQUIRE)) {
        off_t end = __atomic_load_n(&g_tw_end, __ATOMIC_ACQUIRE);
        if (g_tw_map && end < g_tw_base + g_tw_len && posix_fallocate(g_tw_fd, end, g_tw_base + g_tw_len - end) != 0)
            g_tw_err = 1;
        __atomic_store_n(&g_tw_cut, 0, __ATOMIC_RELEASE);
    }
    while (done < n) {
        if (g_tw_err) return done;
        if (!g_tw_map || g_tw_pos == g_tw_len) {
            if (tw_window() != 0) { g_tw_err = 1; return done; }
        }
        size_t k = n - done;
        if ((off_t)k > g_tw_len - g_tw_pos) k = g_tw_len - g_tw_pos;
        memcpy(g_tw_map + g_tw_pos, buf + done, k);
        g_tw_pos += k; done += k;
        __atomic_store_n(&g_tw_end, g_tw_base + g_tw_pos, __ATOMIC_RELEASE);
    }
    return n;
}
/* the file ends at the last byte written; async-signal-safe */
static int tw_cut(void) {
    if (g_tw_fd < 0 || g_tw_child || getpid() != g_tw_pid) return 0;
    __atomic_store_n(&g_tw_cut, 1, __ATOMIC_RELEASE);
    return ftruncate(g_tw_fd, __atomic_load_n(&g_tw_end, __ATOMIC_ACQUIRE));
}
static int tw_close(void *cookie) {
    (void)cookie;
    int rc = tw_cut() != 0 || g_tw_err ? -1 : 0;
    if (g_tw_map) munmap(g_tw_map, g_tw_len);
    g_tw_map = NULL;
    if (close(g_tw_fd) != 0) rc = -1;
    g_tw_fd = -1;
    return rc;
}
/* exit without MPI_Finalize: every record was flushed into the window, only the cut is left
   (without g_mu, which exit called from a signal handler could find taken) */
static void tw_atexit(void) { tw_cut(); }
static void tw_forked(void) { g_tw_child = 1; }
/* a signal whose action may end the process: cut the file, then the signal's own action (the
   program's or the MPI library's handler, or the default, which ends the process) */
static void tw_signal(int sig, siginfo_t *si, void *ctx) {
    int saved = errno;
    tw_cut();
    struct sigaction *p = &g_tw_prev[sig];
    if ((p->sa_flags & SA_SIGINFO) && p->sa_sigaction) p->sa_sigaction(sig, si, ctx);
    else if (!(p->sa_flags & SA_SIGINFO) && p->sa_handler != SIG_DFL && p->sa_handler != SIG_IGN) p->sa_handler(sig);
    else {
        struct sigaction d;           /* the default action: a fault faults again, a sent signal is raised */
        memset(&d, 0, sizeof d); d.sa_handler = SIG_DFL; sigemptyset(&d.sa_mask);
        sigaction(sig, &d, NULL);
        if (si == NULL || si->si_code <= 0) raise(sig);
    }
    errno = saved;
}
/* the rank's trace file as a stream over its mapping, or NULL (the caller opens it plainly) */
static FILE *tw_open(const char *path) {
    static const int sigs[] = {SIGTERM, SIGINT, SIGHUP, SIGQUIT, SIGABRT, SIGBUS, SIGFPE, SIGILL, SIGSEGV, SIGXCPU};
    const char *e = getenv("STRETTO_TRACE_MMAP");
    if (e && strcmp(e, "0") == 0) return NULL;
    g_tw_fd = open(path, O_RDWR | O_CREAT | O_TRUNC | O_CLOEXEC, 0666);
    if (g_tw_fd < 0) return NULL;
    g_tw_pid = getpid();
    cookie_io_functions_t io = {.read = NULL, .write = tw_write, .seek = NULL, .close = tw_close};
    FILE *f = tw_window() == 0 ? fopencookie(NULL, "w", io) : NULL;
    if (!f) {
        if (g_tw_map) munmap(g_tw_map, g_tw_len);
        close(g_tw_fd);
        g_tw_fd = -1; g_tw_map = NULL; g_tw_base = g_tw_len = g_tw_pos = 0;
        return NULL;
    }
    setvbuf(f, NULL, _IOFBF, 1 << 16);   /* a record reaches tw_write whole, at its fflush */
    atexit(tw_atexit);
    pthread_atfork(NULL, NULL, tw_forked);
    for (size_t i = 0; i < sizeof sigs / sizeof sigs[0]; i++) {
        struct sigaction old, sa;
        if (sigaction(sigs[i], NULL, &old) != 0 || (!(old.sa_flags & SA_SIGINFO) && old.sa_handler == SIG_IGN)) continue;
        memset(&sa, 0, sizeof sa);
        sa.sa_sigaction = tw_signal;
        sa.sa_mask = old.sa_mask;
        sa.sa_flags = SA_SIGINFO | SA_ONSTACK | (old.sa_flags & (SA_RESTART | SA_NODEFER));
        g_tw_prev[sigs[i]] = old;
        sigaction(sigs[i], &sa, NULL);
    }
    return f;
}
#endif

/* ---------------------------------------------------------- chains (state)
   A chain is a POSIX thread, or the implicit task of thread j > 0 of an OpenMP parallel region
   (thread 0 continues the chain that entered the region). Chain 0 is the thread that
   initialised MPI. A chain gets its id when it writes its first record. Each chain counts its
   synchronisation operations (k, from 1) and keeps a vector clock whose components are pairs
   (seq, k): component c is chain c's latest synchronisation point that happens before the
   chain's present point, as the seq of chain c's last record before it (-1: none) and chain
   c's ordinal k of that operation. Synchronisation objects keep clocks too (TSan's scheme at
   the granularity of records). An acquire that raises a component leaves a pending entry
   (component, seq, k there, ordinal of the acquire here), and the chain's next record carries
   its pending entries ("after").
   Every clock has a second, hard half (hs, hk): the same happens-before without the edges
   between two critical sections of one lock that both contain a record of their chain (section
   "critical sections" below). Its deltas are "hafter", written when they differ from "after". */
#ifndef MAXCH
#define MAXCH 256                 /* chains with an id; a build may raise it (-DMAXCH=4096) */
#endif
typedef struct { long s[MAXCH], k[MAXCH], hs[MAXCH], hk[MAXCH]; } vclock;
#define HELD_MAX 8
#define HX_MAX 1024
typedef struct { long lid, n, k, type; } lkev;    /* a lock event: lock id, its critical section, the chain's ordinal, type */
typedef struct thr {
    int id;                       /* chain id, -1 until the chain writes a record */
    int untracked;                /* an MPI library thread, or a runtime's pool thread outside its tasks */
    int parent;                   /* id of the nearest creating chain with records, -1 if none */
    int ncreated, nregions, ntasks;   /* threads created, parallel regions entered and OpenMP tasks created so far: the children's names */
    int done;                     /* the thread has ended: fin holds its last clock */
    int refs;                     /* its owner and the chains it created (thr_put) */
    long k;                       /* synchronisation operations so far */
    long nacq;                    /* lock acquisitions attempted so far (the ordinal of the sync log and of the lock gates) */
    struct thr *up;               /* the creating chain */
    const char *kind;             /* "pthread", "omp" or "task" */
    char name[160];
    vclock vc, fin;
    long pend_s[MAXCH], pend_kc[MAXCH], pend_ka[MAXCH];   /* pending "after" entries, by component (pend_s -1: none) */
    long hpend_s[MAXCH], hpend_kc[MAXCH], hpend_ka[MAXCH];   /* the same of the hard half ("hafter") */
    long nrec;                    /* records written */
    lkev *lk; int nlk, caplk;     /* lock events since the chain's last record ("locks") */
    struct sobj *deferred[HELD_MAX]; int ndeferred;   /* locks whose edge waits for a record of this critical section */
    lkev *hx; int nhx, caphx;     /* hard entries of this gap replaced by a later point of their chain ([i, s, kc, ka]) */
    int lkover;                   /* a list above overflowed: the loader keeps the lock order of the process */
    int lkseen;                   /* the chain has made a lock operation (sync_lock, sync_unlock) */
    long at_relk, at_relrec;      /* k and nrec at the chain's last atomic release (section "atomics"), -1 none */
    struct thr **kids; int nkids; /* STRETTO_OMP_CHAINS=thread: the chain of thread j of its parallel regions, by j */
} thr;
static int g_nch __attribute__((unused)) = 0;             /* chain ids handed out */
static int g_chain_over __attribute__((unused)) = 0;      /* more than MAXCH chains wrote records */
static int g_threads_on = 1;      /* STRETTO_THREADS != "0": follow synchronisation */
static int g_omp_merge __attribute__((unused)) = 0;   /* STRETTO_OMP_CHAINS=thread: one chain per thread of a chain's parallel regions */
static int g_issue = 0;           /* MPI_THREAD_MULTIPLE with g_threads_on: issue lock and blocking rewrite */
static int g_level = -1;          /* the provided thread level, -1 before MPI_Init */
static FILE *g_sync __attribute__((unused)) = NULL;   /* STRETTO_SYNC_ORDER=1: the rank's lock acquisitions, in order (section "lock order") */
static FILE *g_tasks __attribute__((unused)) = NULL;  /* STRETTO_SYNC_ORDER=1: the rank's OpenMP tasks in the order they started */
static int g_lockgates __attribute__((unused)) = 0;   /* the replay gates lock acquisitions (STRETTO_PIN_LOCK) */
#define TTLS(type, name) static __thread type name __attribute__((tls_model("initial-exec"), unused))
TTLS(thr *, t_cur);               /* the chain this thread runs now */
TTLS(thr *, t_self);              /* the thread's own chain (t_cur differs inside an OpenMP implicit task) */
TTLS(int, t_mpidepth);            /* MPI wrappers of this thread in progress */
/* atomics (section "atomics"): recording on, volatile accesses too, an instrumented module seen */
static int g_at_on __attribute__((unused)) = 1, g_at_volatile __attribute__((unused)) = 1, g_at_seen __attribute__((unused)) = 0;
static long g_at_max __attribute__((unused)) = 1L << 22;   /* STRETTO_ATOMICS_MAX */
#define AT_RING 32                /* relaxed loads an acquire fence takes */
#define AT_VPEND 64               /* volatile reads whose acquire waits */
TTLS(int, t_at_busy);             /* inside the atomics' bookkeeping: operations are not recorded */
TTLS(int, t_at_nvpend);
TTLS(const volatile void *, t_at_vpend[AT_VPEND]);
TTLS(int, t_at_nring);
TTLS(const volatile void *, t_at_ring[AT_RING]);
TTLS(int, t_at_fence_rel);        /* the thread made a release fence */
TTLS(long, t_at_st[4]);
#ifndef STRETTO_PIN_ONLY
static thr *cur_chain(void);
static void lk_resolve_soft(thr *c);
static void lk_push(thr *c, long lid, long n, long k, long type, int *at);
static void sync_log_close(void), sync_log_flush(void);
static void at_vflush(void), at_stats(void);
#endif

static void *xrealloc(void *p, size_t n) {
    void *q = realloc(p, n);
    if (!q) { fprintf(stderr, "stretto tracer: out of memory\n"); abort(); }
    return q;
}

typedef struct { MPI_Request req; int id; int kind; long rsize; int persistent; int active; int cancel_req; int pin1; MPI_Request *slot; uintptr_t sbase; long sbytes; int claims; struct thr *owner; } reqent; /* sbase: where a receive's or a send's message begins, for its sum (STRETTO_SUMS), 0 if none; sbytes: a send's message size; rsize: a receive's type size, taken at the posting (status_fields), -1 if none; kind: 0 send, 1 recv, 2 coll, 3 idup, 4 partitioned (guard only); pin1: the handle stretto_pin_recv gave a pinned receive (replay/pin.h), 0 if none; slot: where the program received the handle; claims: completion calls in progress that named it (req_claim); owner: the chain that posted it */
static reqent *g_reqs = NULL;
static int g_nreqs = 0, g_capreqs = 0, g_next_req = 0;

typedef struct { MPI_Comm c; int id; } comment;
static comment *g_comms = NULL;
static int g_ncomms = 0, g_capcomms = 0, g_next_comm = 0;

typedef struct { char *key; int count; } groupent;
static groupent *g_groups = NULL;
static int g_ngroups = 0, g_capgroups = 0;

/* --------------------------------------------------------------- records */
/* A record is built in the caller's frame (inl) and moves to the heap only when it outgrows it. */
#define RB_INL 512
typedef struct { char *p; size_t len, cap; void *site; char inl[RB_INL]; } rec_t;

static void rb_init(rec_t *b) { b->cap = RB_INL; b->len = 0; b->p = b->inl; b->p[0] = 0; b->site = NULL; }
static void rb_free(rec_t *b) { if (b->p != b->inl) free(b->p); b->p = b->inl; }
static void rb_printf(rec_t *b, const char *fmt, ...) {
    va_list ap;
    for (;;) {
        va_start(ap, fmt);
        int n = vsnprintf(b->p + b->len, b->cap - b->len, fmt, ap);
        va_end(ap);
        if (n < 0) return;
        if ((size_t)n < b->cap - b->len) { b->len += n; return; }
        b->cap = (b->cap + n + 1) * 2;
        if (b->p == b->inl) {
            char *q = xrealloc(NULL, b->cap);
            memcpy(q, b->inl, b->len);
            b->p = q;
        } else
            b->p = xrealloc(b->p, b->cap);
    }
}
/* Busy-polling loops (Iprobe/Improbe/Test* returning flag 0) would write one record per
   iteration, gigabytes for a loop that spins until a timeout. A failed poll identical to
   the previous record is not written; the run of repeats is summarised by one
   {"op":"pollrepeat","n":k} record before the next different record. */
#ifndef STRETTO_PIN_ONLY
static char *g_poll_body = NULL;
static long g_poll_rep = 0;

static void flush_poll_locked(void) {
    if (g_poll_rep > 0 && g_out)
        fprintf(g_out, "{\"r\":%d,\"seq\":%ld,\"op\":\"pollrepeat\",\"n\":%ld}\n", g_rank, g_seq++, g_poll_rep);
    g_poll_rep = 0;
}
#endif

#ifndef STRETTO_PIN_ONLY
/* Call sites: the return address of the MPI call, taken in the wrapper's own frame by REC.
   A site is resolved once (dladdr) and written as a site record; later records name its id.
   The helpers that write a call's record are always inlined into its wrapper, so that the
   address is the caller's; records written from other helpers carry no site. */
#define SITE_SLOTS 8192
static struct { void *ra; int id; } g_sitetab[SITE_SLOTS];
static int g_nsites = 0, g_sites_full = 0;
static void *g_self_base = NULL;

static void json_str(FILE *f, const char *s) {
    fputc('"', f);
    for (; *s; s++) {
        if (*s == '"' || *s == '\\') fputc('\\', f);
        if ((unsigned char)*s >= 0x20) fputc(*s, f);
    }
    fputc('"', f);
}

static int site_id_locked(void *ra) {
    if (!ra || g_sites_full) return -1;
    size_t h = ((uintptr_t)ra >> 2) % SITE_SLOTS;
    for (size_t k = 0; k < SITE_SLOTS; k++) {
        size_t i = (h + k) % SITE_SLOTS;
        if (g_sitetab[i].ra == ra) return g_sitetab[i].id;
        if (g_sitetab[i].ra != NULL) continue;
        if (g_nsites + 1 >= SITE_SLOTS / 2) {          /* keep probing short: stop naming new sites */
            g_sites_full = 1;
            fprintf(g_out, "{\"r\":%d,\"seq\":%ld,\"op\":\"overflow\",\"what\":\"site table\"}\n", g_rank, g_seq++);
            return -1;
        }
        Dl_info di;
        int id = -1;
        if (dladdr(ra, &di) && di.dli_fbase != g_self_base) {
            char path[PATH_MAX];
            const char *obj = di.dli_fname ? di.dli_fname : "";
            if (obj[0] != '/') {                            /* the executable, named as it was started */
                if (!(obj[0] && realpath(obj, path))) {
                    ssize_t n = readlink("/proc/self/exe", path, sizeof path - 1);
                    path[n > 0 ? n : 0] = 0;
                }
                obj = path;
            }
            id = g_nsites++;
            fprintf(g_out, "{\"r\":%d,\"seq\":%ld,\"op\":\"site\",\"id\":%d,\"obj\":", g_rank, g_seq++, id);
            json_str(g_out, obj);
            fprintf(g_out, ",\"addr\":%lu,\"base\":%lu}\n", (unsigned long)(uintptr_t)ra, (unsigned long)(uintptr_t)di.dli_fbase);
        }
        g_sitetab[i].ra = ra;
        g_sitetab[i].id = id;
        return id;
    }
    return -1;
}
#endif

#ifndef STRETTO_PIN_ONLY
static thr *g_poll_chain = NULL;     /* the chain of the failed poll in g_poll_body: polls fold per chain */
static int (*g_in_explicit_task)(void) = NULL;   /* libgomp's omp_in_explicit_task, if the program has it */
static int g_task_seen = 0;
static int g_task_unfollowed = 0;   /* a detached task was created: task completion is not followed */

/* A chain writes its first record: give it an id and describe it (not chain 0, the one that
   initialised MPI). */
static void chain_id_locked(thr *c) {
    if (c->id >= 0 || g_chain_over) return;
    if (g_nch >= MAXCH) {
        g_chain_over = 1;
        fprintf(g_out, "{\"r\":%d,\"seq\":%ld,\"op\":\"overflow\",\"what\":\"chain table\"}\n", g_rank, g_seq++);
        return;
    }
    c->id = __atomic_fetch_add(&g_nch, 1, __ATOMIC_ACQ_REL);
    if (c->id == 0) return;
    int parent = -1;
    for (thr *u = c->up; u; u = u->up) if (u->id >= 0) { parent = u->id; break; }
    c->parent = parent;
    fprintf(g_out, "{\"r\":%d,\"seq\":%ld,\"op\":\"chain\",\"id\":%d,\"name\":", g_rank, g_seq++, c->id);
    json_str(g_out, c->name);
    fprintf(g_out, ",\"parent\":%d,\"kind\":\"%s\"}\n", parent, c->kind ? c->kind : "pthread");
}
#endif
static void rb_emit_kind(rec_t *b, int failed_poll) {
    stretto_pin_record(b->p, failed_poll);     /* both builds: the flip pins count the calls between failed polls */
#ifndef STRETTO_PIN_ONLY
    thr *c = cur_chain();
    if (t_at_nvpend) at_vflush();
    pthread_mutex_lock(&g_mu);
    if (g_out) {
        if (failed_poll && g_poll_body && g_poll_chain == c && strcmp(g_poll_body, b->p) == 0) {
            g_poll_rep++;
            pthread_mutex_unlock(&g_mu);
            rb_free(b);
            return;
        }
        flush_poll_locked();
        free(g_poll_body);
        g_poll_body = failed_poll ? strdup(b->p) : NULL;
        g_poll_chain = c;
        int site = site_id_locked(b->site);
        chain_id_locked(c);
        const char *untask = g_task_unfollowed ? "detach"
                             : g_in_explicit_task && strcmp(c->kind ? c->kind : "", "task") != 0 && g_in_explicit_task() ? "untracked" : NULL;
        if (!g_task_seen && untask) {
            /* an MPI call inside an explicit OpenMP task that is no chain (a taskloop's, or one
               created while synchronisation was not followed), or after a detached task, whose
               completion is not followed */
            g_task_seen = 1;
            fprintf(g_out, "{\"r\":%d,\"seq\":%ld,\"op\":\"task\",\"what\":\"%s\"}\n", g_rank, g_seq++, untask);
        }
        long seq = g_seq++;
        /* side records (overflow, guard, unordered) are no events: they
           carry no "after" and are no point of the chain's clock */
        int side = strncmp(b->p, "\"op\":\"overflow\"", 15) == 0
                   || strncmp(b->p, "\"op\":\"guard\"", 12) == 0 || strncmp(b->p, "\"op\":\"unordered\"", 16) == 0;
        fprintf(g_out, "{\"r\":%d,\"seq\":%ld,", g_rank, seq);
        if (c->id != 0) fprintf(g_out, "\"tid\":%d,", c->id);
        if (g_threads_on && !side) {
            int n = __atomic_load_n(&g_nch, __ATOMIC_ACQUIRE), first = 1, differ = c->nhx > 0;
            if (n > MAXCH) n = MAXCH;
            lk_resolve_soft(c);       /* the critical sections this record lies in contain a record */
            for (int i = 0; i < n; i++) {
                if (i == c->id) continue;
                if (c->pend_s[i] != c->hpend_s[i] || (c->pend_s[i] >= 0 && (c->pend_kc[i] != c->hpend_kc[i] || c->pend_ka[i] != c->hpend_ka[i])))
                    differ = 1;
            }
            for (int i = 0; i < n; i++) {
                if (c->pend_s[i] < 0) continue;
                if (i != c->id) {
                    fprintf(g_out, "%s[%d,%ld,%ld,%ld]", first ? "\"after\":[" : ",", i, c->pend_s[i], c->pend_kc[i], c->pend_ka[i]);
                    first = 0;
                }
                c->pend_s[i] = -1;
            }
            if (!first) fputs("],", g_out);
            if (differ) {
                first = 1;
                fputs("\"hafter\":[", g_out);
                for (int i = 0; i < c->nhx; i++) {          /* the earlier points first */
                    fprintf(g_out, "%s[%ld,%ld,%ld,%ld]", first ? "" : ",", c->hx[i].lid, c->hx[i].n, c->hx[i].k, c->hx[i].type);
                    first = 0;
                }
                c->nhx = 0;
                for (int i = 0; i < n; i++) {
                    if (c->hpend_s[i] < 0 || i == c->id) continue;
                    fprintf(g_out, "%s[%d,%ld,%ld,%ld]", first ? "" : ",", i, c->hpend_s[i], c->hpend_kc[i], c->hpend_ka[i]);
                    first = 0;
                }
                fputs("],", g_out);
            }
            for (int i = 0; i < n; i++) c->hpend_s[i] = -1;
            if (c->lkover) { lk_push(c, -1, 0, 0, 0, NULL); c->lkover = 0; }
            if (c->nlk) {
                fputs("\"locks\":[", g_out);
                for (int i = 0; i < c->nlk; i++)
                    fprintf(g_out, "%s[%ld,%ld,%ld,%ld]", i ? "," : "", c->lk[i].lid, c->lk[i].n, c->lk[i].k, c->lk[i].type);
                fputs("],", g_out);
                c->nlk = 0;
            }
        }
        if (!side) c->nrec++;
        if (c->id >= 0 && !side) { c->vc.s[c->id] = c->vc.hs[c->id] = seq; c->vc.k[c->id] = c->vc.hk[c->id] = c->k; }
        fwrite(b->p, 1, b->len, g_out);
        if (site >= 0) fprintf(g_out, ",\"site\":%d", site);
        fwrite("}\n", 1, 2, g_out);
        fflush(g_out);
    }
    pthread_mutex_unlock(&g_mu);
#else
    (void)failed_poll;
#endif
    rb_free(b);
}
static void rb_emit(rec_t *b) { rb_emit_kind(b, 0); }
/* The logical name of the calling thread's chain, for the replay's chain pins and gates
   (replay/pin.h): the tracer's, NULL in the replay library, which does not follow threads. */
__attribute__((visibility("hidden"))) const char *stretto_chain_name(void) {
#ifndef STRETTO_PIN_ONLY
    return cur_chain()->name;
#else
    return NULL;
#endif
}
#define REC(b, op) rec_t b; rb_init(&b); b.site = __builtin_return_address(0); rb_printf(&b, "\"op\":\"%s\"", op)

/* ----------------------------------------------------------- buffer guard
   STRETTO_GUARD=1 records local concurrency on buffers (family 3): the application touching
   a buffer that a pending nonblocking operation owns, from the call to its completion (from
   the Start of a persistent request). The bytes each pending operation owns are kept as
   spans. Outside MPI calls their pages are write-protected, and pages that lie wholly inside
   a point-to-point receive buffer are read-protected too; every wrapper lifts the protection
   on entry and restores it on exit, so the library's own accesses run unprotected. The
   SIGSEGV handler records a fault that a thread calling MPI takes inside a pending span from
   its own code, then lets the access proceed by unprotecting the page until the next MPI
   call; a fault elsewhere on the page (other data shares it), in another thread or from
   inside the MPI library unprotects the page unrecorded. The record is written at the next
   MPI call, since the handler can only note it. Two checks need no protection: a send
   buffer's checksum at the completion against the one at the call (catching what a page
   opened by another access let through), and every call's buffers against the pending spans
   (two operations that own overlapping bytes, one of them writing).

   Only bytes known exactly are tracked: a datatype is flattened into at most GUARD_SPANS
   contiguous pieces, MPI_IN_PLACE and arguments not significant at the rank are skipped,
   and so are intercommunicator collectives. Pages are protected only in private writable
   mappings off the calling thread's stack: a protected page also makes a system call that
   writes to it fail with EFAULT, and a stack page holds the frames of every call. Remote
   reads by single-copy transports (CMA) still succeed on read-only pages, which is why a
   page holding anything but a point-to-point receive buffer is never made inaccessible.
   The guard is off under MPI_THREAD_MULTIPLE, where another thread's MPI call would lift
   the protection under the access. */
#define GUARD_SPANS 64            /* contiguous pieces per buffer; a datatype with more is not tracked */
#define GUARD_BUDGET 4096         /* type-map elements visited per buffer */
#define GUARD_MAX 65536           /* spans tracked at once */
#define GUARD_NOTES 1024          /* records waiting for the next MPI call */
#define GUARD_LIBS 256            /* executable segments of the MPI library and its components */
#define GTLS(type, name) static __thread type name __attribute__((tls_model("initial-exec")))

typedef struct { const void *buf; long count; MPI_Datatype dt; int write, p2p; } gbuf;   /* write: MPI writes it; p2p: a point-to-point receive */
typedef struct { uintptr_t lo, hi, base; uint64_t sum; int req; unsigned char write, p2p, prot, flags; } gspan;   /* flags: 1 access recorded, 2 overlap */
typedef struct { uintptr_t lo, hi; int prot; } grun;
typedef struct { int what, req, kind, with, chain; long off, cseq, ck; uintptr_t pc; const char *call; int ready; } gnote;   /* chain, cseq, ck: where the faulting chain was (its last record and its synchronisation count), chain -1 if unknown */
typedef struct { void *ra; int outer; } gctx;    /* outer: the program's own call, not one MPI makes inside it */
enum { G_ACCESS, G_MODIFIED, G_OVERLAP };

static int g_guard = 0, g_guard_asked = 0;
static int g_bufs;                              /* STRETTO_BUFS: buffer ranges in the records, faults of every thread recorded */
static long g_pagesize = 4096;
static gspan *g_spans; static int g_nspans;     /* sorted by lo */
static grun *g_runs; static int g_nruns;        /* the page runs protected outside MPI calls, sorted */
static int g_applied, g_gdirty, g_gfull;        /* runs in force; spans changed since the runs; table full */
static uintptr_t g_gmaxlen;                     /* the longest span tracked so far: bounds the overlap search */
static unsigned g_gseq;                         /* seqlock over spans and runs, for the handler */
static gnote *g_notes; static int g_nnotes;
GTLS(int, t_gdepth);                            /* MPI calls of this thread in progress */
GTLS(int, t_gcaller);                           /* this thread calls MPI: its faults are recorded */
GTLS(int, t_gwriting);                          /* this thread is updating the tables */
GTLS(uintptr_t, t_stack_lo); GTLS(uintptr_t, t_stack_hi);
GTLS(void *, t_call_ra);                        /* the return address of the program's MPI call in progress */
#ifndef STRETTO_PIN_ONLY
static struct { uintptr_t lo, hi; } g_libtext[GUARD_LIBS]; static int g_nlibtext;
static struct sigaction g_prev_segv;            /* the handler faults that are not the guard's go to */
static int (*real_sigaction)(int, const struct sigaction *, struct sigaction *);
GTLS(uintptr_t, t_lastfault);
#endif

static void gw_begin(void) { t_gwriting = 1; __atomic_add_fetch(&g_gseq, 1, __ATOMIC_SEQ_CST); }
static void gw_end(void) { __atomic_add_fetch(&g_gseq, 1, __ATOMIC_SEQ_CST); t_gwriting = 0; }

static void guard_note(int what, int req, int kind, long off, uintptr_t pc, int with, const char *call) {
    int i = __atomic_fetch_add(&g_nnotes, 1, __ATOMIC_ACQ_REL);
    if (i >= GUARD_NOTES) return;
    gnote *x = &g_notes[i];
    x->what = what; x->req = req; x->kind = kind; x->with = with; x->off = off; x->pc = pc; x->call = call; x->chain = -1;
#ifndef STRETTO_PIN_ONLY
    thr *c = what == G_ACCESS ? t_cur : NULL;      /* the faulting thread's chain, read from its own TLS in the handler */
    if (c && c->id >= 0) { x->chain = c->id; x->cseq = c->vc.s[c->id]; x->ck = c->k; }
#endif
    __atomic_store_n(&x->ready, 1, __ATOMIC_RELEASE);
}
static void guard_flush(void) {
    static const char *what[] = {"access", "modified", "overlap"};
    int n = __atomic_load_n(&g_nnotes, __ATOMIC_ACQUIRE);
    if (n > GUARD_NOTES) n = GUARD_NOTES;
    for (int i = 0; i < n; i++) {
        gnote *x = &g_notes[i];
        if (!__atomic_load_n(&x->ready, __ATOMIC_ACQUIRE)) continue;
        rec_t b; rb_init(&b); b.site = (void *)x->pc;
        rb_printf(&b, "\"op\":\"guard\",\"what\":\"%s\",\"req\":%d", what[x->what], x->req);
        if (x->what == G_ACCESS) rb_printf(&b, ",\"kind\":\"%s\",\"off\":%ld", x->kind ? "write" : "read", x->off);
        if (x->what == G_ACCESS && x->chain >= 0 && (g_bufs || g_nch > 1)) {   /* the faulting chain, and where it was: after its record cseq and ck synchronisations */
            if (x->chain > 0) rb_printf(&b, ",\"tid\":%d", x->chain);
            rb_printf(&b, ",\"at\":[%ld,%ld]", x->cseq, x->ck);
        }
        if (x->what == G_OVERLAP) { rb_printf(&b, ",\"call\":\"%s\"", x->call); if (x->with >= 0) rb_printf(&b, ",\"with\":%d", x->with); }
        rb_emit(&b);
        x->ready = 0;
    }
    if (n) __atomic_store_n(&g_nnotes, 0, __ATOMIC_RELEASE);
}

/* ---- spans of a buffer: count elements of a datatype, flattened into contiguous pieces */
typedef struct { MPI_Aint off, len; } grel;
typedef struct { grel s[GUARD_SPANS]; int n, budget; } grels;
static int grel_add(grels *o, MPI_Aint off, MPI_Aint len) {
    if (len <= 0) return 0;
    if (--o->budget < 0) return -1;
    if (o->n && o->s[o->n - 1].off + o->s[o->n - 1].len == off) { o->s[o->n - 1].len += len; return 0; }
    if (o->n == GUARD_SPANS) return -1;
    o->s[o->n].off = off; o->s[o->n].len = len; o->n++;
    return 0;
}
/* 1 if one element of dt has no holes (its bytes are [true lb, true lb + size)), 0 if it has, -1 on error */
static int type_dense(MPI_Datatype dt, MPI_Aint *tlb, MPI_Aint *ext, MPI_Aint *size) {
    MPI_Aint lb, tex; int sz;
    if (PMPI_Type_get_extent(dt, &lb, ext) != MPI_SUCCESS || PMPI_Type_get_true_extent(dt, tlb, &tex) != MPI_SUCCESS
        || PMPI_Type_size(dt, &sz) != MPI_SUCCESS) return -1;
    *size = sz;
    return sz == tex;
}
static int type_grels(MPI_Datatype dt, MPI_Aint base, grels *o, int depth) {
    MPI_Aint tlb, ext, size;
    int d = type_dense(dt, &tlb, &ext, &size), ni, na, nd, comb;
    if (d) return d < 0 ? -1 : grel_add(o, base + tlb, size);
    if (depth > 16 || PMPI_Type_get_envelope(dt, &ni, &na, &nd, &comb) != MPI_SUCCESS || comb == MPI_COMBINER_NAMED) return -1;
    int *ints = malloc(sizeof(int) * (ni > 0 ? ni : 1)); MPI_Aint *addrs = malloc(sizeof(MPI_Aint) * (na > 0 ? na : 1));
    MPI_Datatype *types = malloc(sizeof(MPI_Datatype) * (nd > 0 ? nd : 1));
    int r = -1;
    if (PMPI_Type_get_contents(dt, ni, na, nd, ints, addrs, types) == MPI_SUCCESS) {
        MPI_Aint e = 0, l;
        if (nd > 0) PMPI_Type_get_extent(types[0], &l, &e);
        r = 0;
        switch (comb) {
        case MPI_COMBINER_DUP: case MPI_COMBINER_RESIZED:
            r = type_grels(types[0], base, o, depth + 1); break;
        case MPI_COMBINER_CONTIGUOUS:
            for (int i = 0; i < ints[0] && r >= 0; i++) r = type_grels(types[0], base + i * e, o, depth + 1);
            break;
        case MPI_COMBINER_VECTOR: case MPI_COMBINER_HVECTOR:
            for (int i = 0; i < ints[0] && r >= 0; i++)
                for (int j = 0; j < ints[1] && r >= 0; j++)
                    r = type_grels(types[0], base + (comb == MPI_COMBINER_VECTOR ? (MPI_Aint)i * ints[2] * e : i * addrs[0]) + j * e, o, depth + 1);
            break;
        case MPI_COMBINER_INDEXED: case MPI_COMBINER_HINDEXED:
            for (int k = 0; k < ints[0] && r >= 0; k++)
                for (int j = 0; j < ints[1 + k] && r >= 0; j++)
                    r = type_grels(types[0], base + (comb == MPI_COMBINER_INDEXED ? (MPI_Aint)ints[1 + ints[0] + k] * e : addrs[k]) + j * e, o, depth + 1);
            break;
        case MPI_COMBINER_INDEXED_BLOCK: case MPI_COMBINER_HINDEXED_BLOCK:
            for (int k = 0; k < ints[0] && r >= 0; k++)
                for (int j = 0; j < ints[1] && r >= 0; j++)
                    r = type_grels(types[0], base + (comb == MPI_COMBINER_INDEXED_BLOCK ? (MPI_Aint)ints[2 + k] * e : addrs[k]) + j * e, o, depth + 1);
            break;
        case MPI_COMBINER_STRUCT:
            for (int k = 0; k < ints[0] && r >= 0; k++) {
                MPI_Aint ek = 0; PMPI_Type_get_extent(types[k], &l, &ek);
                for (int j = 0; j < ints[1 + k] && r >= 0; j++) r = type_grels(types[k], base + addrs[k] + j * ek, o, depth + 1);
            }
            break;
        default: r = -1;   /* subarray, darray, f90 types: not followed */
        }
        for (int k = 0; k < nd; k++) {   /* get_contents hands out references to the inner types */
            int ni2, na2, nd2, comb2;
            if (PMPI_Type_get_envelope(types[k], &ni2, &na2, &nd2, &comb2) == MPI_SUCCESS && comb2 != MPI_COMBINER_NAMED) PMPI_Type_free(&types[k]);
        }
    }
    free(ints); free(addrs); free(types);
    return r;
}
static int buf_grels(const gbuf *g, grels *o) {
    o->n = 0; o->budget = GUARD_BUDGET;
    if (g->buf == MPI_IN_PLACE || g->count <= 0 || g->dt == MPI_DATATYPE_NULL) return 0;
    MPI_Aint tlb, ext, size;
    int d = type_dense(g->dt, &tlb, &ext, &size);
    if (d < 0) return -1;
    if (d && ext == size) return grel_add(o, tlb, size * g->count);    /* contiguous elements */
    for (long i = 0; i < g->count; i++) if (type_grels(g->dt, i * ext, o, 0) < 0) return -1;
    return 0;
}

/* ---- where pages may be protected: private writable mappings, off the thread's stack */
typedef struct { uintptr_t lo, hi; int ok; } gmap;
static gmap *g_maps; static int g_nmaps, g_capmaps;
static void maps_read(void) {
    g_nmaps = 0;
    int fd = open("/proc/self/maps", O_RDONLY | O_CLOEXEC);
    if (fd < 0) return;
    size_t cap = 1 << 16, len = 0; char *buf = malloc(cap);
    for (;;) {
        if (len + 4096 > cap) buf = xrealloc(buf, cap *= 2);
        ssize_t r = read(fd, buf + len, cap - len - 1);
        if (r <= 0) break;
        len += r;
    }
    close(fd); buf[len] = 0;
    for (char *line = buf; *line; ) {
        char *end = strchr(line, '\n'), perms[8];
        unsigned long lo, hi;
        if (end) *end = 0;
        if (sscanf(line, "%lx-%lx %7s", &lo, &hi, perms) == 3) {
            if (g_nmaps == g_capmaps) { g_capmaps = g_capmaps ? 2 * g_capmaps : 256; g_maps = xrealloc(g_maps, sizeof *g_maps * g_capmaps); }
            g_maps[g_nmaps++] = (gmap){lo, hi, perms[0] == 'r' && perms[1] == 'w' && perms[3] == 'p' && !strstr(line, "[stack")};
        }
        if (!end) break;
        line = end + 1;
    }
    free(buf);
}
/* 1: [lo, hi) lies in private writable mappings, 0: it does not, -1: not in the table */
static int maps_ok(uintptr_t lo, uintptr_t hi) {
    int a = 0, b = g_nmaps - 1, k = -1;
    while (a <= b) { int m = (a + b) / 2; if (g_maps[m].lo <= lo) { k = m; a = m + 1; } else b = m - 1; }
    if (k < 0 || lo >= g_maps[k].hi) return -1;
    for (uintptr_t at = lo; ; k++) {
        if (k >= g_nmaps || g_maps[k].lo > at) return -1;
        if (!g_maps[k].ok) return 0;
        if (hi <= g_maps[k].hi) return 1;
        at = g_maps[k].hi;
    }
}
static int guard_protectable(uintptr_t lo, uintptr_t hi) {
    if (lo < t_stack_hi && hi > t_stack_lo) return 0;
    int r = maps_ok(lo, hi);
    if (r < 0) { maps_read(); r = maps_ok(lo, hi); }
    return r > 0;
}
static void guard_thread(void) {
    pthread_attr_t a; void *addr; size_t size;
    t_gcaller = 1;
    if (pthread_getattr_np(pthread_self(), &a) == 0) {
        if (pthread_attr_getstack(&a, &addr, &size) == 0) { t_stack_lo = (uintptr_t)addr; t_stack_hi = t_stack_lo + size; }
        pthread_attr_destroy(&a);
    }
}

/* ---- the span table and the protected runs */
static uint64_t guard_sum(uintptr_t lo, uintptr_t hi) {
    const unsigned char *p = (const unsigned char *)lo;
    size_t n = hi - lo;
    uint64_t h = 0x9e3779b97f4a7c15ULL;
    for (; n >= 8; p += 8, n -= 8) { uint64_t w; memcpy(&w, p, 8); h = (h ^ w) * 0x100000001b3ULL; h ^= h >> 29; }
    for (; n; p++, n--) h = (h ^ *p) * 0x100000001b3ULL;
    return h;
}
static int guard_mapped(uintptr_t a) {     /* a freed buffer may have been unmapped since */
    unsigned char v;
    return mincore((void *)(a & ~(uintptr_t)(g_pagesize - 1)), 1, &v) == 0;
}
static int span_pos(uintptr_t lo) {        /* the first span starting after lo */
    int a = 0, b = g_nspans;
    while (a < b) { int m = (a + b) / 2; if (g_spans[m].lo <= lo) a = m + 1; else b = m; }
    return a;
}
static void span_insert(const gspan *s) {
    if (g_nspans >= GUARD_MAX) {
        if (!g_gfull) { g_gfull = 1; REC(b, "overflow"); rb_printf(&b, ",\"what\":\"guard table\""); rb_emit(&b); }
        return;
    }
    int i = span_pos(s->lo);
    gw_begin();
    memmove(&g_spans[i + 1], &g_spans[i], sizeof *g_spans * (g_nspans - i));
    g_spans[i] = *s; g_nspans++;
    gw_end();
    if (s->hi - s->lo > g_gmaxlen) g_gmaxlen = s->hi - s->lo;
    if (s->prot) g_gdirty = 1;
}
/* Pending spans that share bytes with [lo, hi) where one of the two is written, each pending
   request reported once per call (seen holds the ones reported, *nseen of them). */
static int guard_overlaps(uintptr_t lo, uintptr_t hi, int write, int req, const char *call, void *ra, int *seen, int *nseen) {
    int hit = 0;
    for (int k = span_pos(hi - 1) - 1; k >= 0 && g_spans[k].lo + g_gmaxlen > lo; k--) {
        gspan *s = &g_spans[k];
        if (s->hi <= lo || s->req == req || !(write || s->write)) continue;
        hit = 1; s->flags |= 2;
        int dup = 0;
        for (int j = 0; j < *nseen; j++) dup |= seen[j] == s->req;
        if (dup || *nseen >= 16) continue;
        seen[(*nseen)++] = s->req;
        guard_note(G_OVERLAP, s->req, 0, 0, (uintptr_t)ra, req, call);
    }
    return hit;
}
/* A nonblocking call (req >= 0) owns its buffers until its completion; a blocking one
   (req = -1) is only checked against the pending ones. */
static void guard_buffers(int req, const char *call, const gbuf *gb, int n, void *ra) {
    int seen[16], nseen = 0;
    if (!g_guard || t_gdepth != 1) return;      /* a nested call is the library's own */
    for (int b = 0; b < n; b++) {
        grels o;
        if (buf_grels(&gb[b], &o) < 0) continue;
        for (int j = 0; j < o.n; j++) {
            gspan s = {0};
            s.lo = (uintptr_t)gb[b].buf + o.s[j].off; s.hi = s.lo + o.s[j].len; s.base = (uintptr_t)gb[b].buf;
            s.req = req; s.write = gb[b].write; s.p2p = gb[b].p2p;
            s.flags = guard_overlaps(s.lo, s.hi, s.write, req, call, ra, seen, &nseen) ? 2 : 0;
            if (req < 0) continue;
            s.prot = guard_protectable(s.lo, s.hi);
            if (!s.write) s.sum = guard_sum(s.lo, s.hi);
            span_insert(&s);
        }
    }
    if (req < 0) guard_flush();                 /* before the call's own records */
}
/* The completion of req (check = 1) or its MPI_Request_free (check = 0): its spans go. */
static void guard_done(int req, int check) {
    if (!g_guard || req < 0) return;
    int any = 0, flags = 0, modified = 0;
    for (int i = 0; i < g_nspans; i++) {
        gspan *s = &g_spans[i];
        if (s->req != req) continue;
        any = 1; flags |= s->flags;
        if (check && !s->write && !modified && guard_mapped(s->lo) && guard_mapped(s->hi - 1) && guard_sum(s->lo, s->hi) != s->sum) modified = 1;
    }
    if (!any) return;
    gw_begin();
    int j = 0;
    for (int i = 0; i < g_nspans; i++) {
        if (g_spans[i].req != req) g_spans[j++] = g_spans[i];
        else if (g_spans[i].prot) g_gdirty = 1;
    }
    g_nspans = j;
    gw_end();
    if (modified && !flags) guard_note(G_MODIFIED, req, 0, 0, 0, -1, NULL);
}
/* The spans of req's buffer argument base go before the completion (a received partition). */
static void __attribute__((unused)) guard_release(int req, uintptr_t base) {
    if (!g_guard || req < 0) return;
    gw_begin();
    int j = 0;
    for (int i = 0; i < g_nspans; i++) {
        if (g_spans[i].req != req || g_spans[i].base != base) g_spans[j++] = g_spans[i];
        else if (g_spans[i].prot) g_gdirty = 1;
    }
    g_nspans = j;
    gw_end();
}
/* Page runs from the spans: read-only, and inaccessible where a page lies wholly inside
   point-to-point receive buffers and holds no other tracked buffer. */
typedef struct { uintptr_t at; int any, none, other; } gev;
static int gev_cmp(const void *a, const void *b) { uintptr_t x = ((const gev *)a)->at, y = ((const gev *)b)->at; return x < y ? -1 : x > y; }
static void guard_runs(void) {
    uintptr_t pm = ~(uintptr_t)(g_pagesize - 1);
    gev *ev = malloc(sizeof *ev * (4 * (size_t)g_nspans + 1));
    int ne = 0, nr = 0, any = 0, none = 0, other = 0;
    for (int i = 0; i < g_nspans; i++) {
        gspan *s = &g_spans[i];
        if (!s->prot) continue;
        uintptr_t plo = s->lo & pm, phi = (s->hi + g_pagesize - 1) & pm, ilo = (s->lo + g_pagesize - 1) & pm, ihi = s->hi & pm;
        ev[ne++] = (gev){plo, 1, 0, !s->p2p}; ev[ne++] = (gev){phi, -1, 0, -!s->p2p};
        if (s->p2p && ilo < ihi) { ev[ne++] = (gev){ilo, 0, 1, 0}; ev[ne++] = (gev){ihi, 0, -1, 0}; }
    }
    qsort(ev, ne, sizeof *ev, gev_cmp);
    gw_begin();
    for (int i = 0; i < ne; ) {
        uintptr_t at = ev[i].at;
        for (; i < ne && ev[i].at == at; i++) { any += ev[i].any; none += ev[i].none; other += ev[i].other; }
        if (i == ne || !any) continue;
        int prot = none > 0 && other == 0 ? PROT_NONE : PROT_READ;
        if (nr && g_runs[nr - 1].hi == at && g_runs[nr - 1].prot == prot) g_runs[nr - 1].hi = ev[i].at;
        else g_runs[nr++] = (grun){at, ev[i].at, prot};
    }
    g_nruns = nr;
    gw_end();
    free(ev);
    g_gdirty = 0;
}
static void guard_open(void) {
    if (!g_applied) return;
    for (int i = 0; i < g_nruns; i++) mprotect((void *)g_runs[i].lo, g_runs[i].hi - g_runs[i].lo, PROT_READ | PROT_WRITE);
    g_applied = 0;
}
static void guard_close(void) {
    if (g_gdirty) guard_runs();
    for (int i = 0; i < g_nruns; i++) mprotect((void *)g_runs[i].lo, g_runs[i].hi - g_runs[i].lo, g_runs[i].prot);
    g_applied = g_nruns > 0;
}

/* ---- the wrappers' bracket: GUARD is the first statement of every wrapper */
/* Threads inside an MPI wrapper at once: two of them below MPI_THREAD_MULTIPLE is an overlap
   (a SERIALIZED program that calls concurrently, or a misused FUNNELED), written once. */
static int g_inmpi = 0, g_overlap_seen __attribute__((unused)) = 0;
static void overlap_check(void) {
#ifndef STRETTO_PIN_ONLY
    if (g_level < 0 || g_level >= MPI_THREAD_MULTIPLE || __atomic_load_n(&g_overlap_seen, __ATOMIC_RELAXED)) return;
    pthread_mutex_lock(&g_mu);
    if (!g_overlap_seen && g_out) {
        g_overlap_seen = 1;
        fprintf(g_out, "{\"r\":%d,\"seq\":%ld,\"op\":\"overlap\"}\n", g_rank, g_seq++);
        fflush(g_out);
    }
    pthread_mutex_unlock(&g_mu);
#endif
}
static inline gctx guard_enter(void *ra) {
    gctx g = {ra, t_call_ra == NULL};
    if (g.outer) t_call_ra = ra;                 /* the call site a pin checks (replay/pin.c) */
    if (t_mpidepth++ == 0 && __atomic_add_fetch(&g_inmpi, 1, __ATOMIC_ACQ_REL) > 1) overlap_check();
    if (g_guard && t_gdepth++ == 0) {
        if (!t_gcaller) guard_thread();
        guard_open();
        guard_flush();
    }
    return g;
}
static inline void guard_leave(gctx *g) {
    if (g->outer) t_call_ra = NULL;
    if (t_mpidepth > 0 && --t_mpidepth == 0) __atomic_sub_fetch(&g_inmpi, 1, __ATOMIC_ACQ_REL);
    if (g_guard && t_gdepth > 0 && --t_gdepth == 0) { guard_flush(); guard_close(); }
}
#define GUARD __attribute__((cleanup(guard_leave))) gctx _g = guard_enter(__builtin_return_address(0)); (void)_g
#define GUARD_BUF(req, call, buf, count, dt, write, p2p) \
    do { if (g_guard) { gbuf gb_ = {(buf), (count), (dt), (write), (p2p)}; guard_buffers((req), (call), &gb_, 1, _g.ra); } } while (0)
/* gc: an expression that fills gbuf *gb_ (malloc'ed) with a collective's buffers and gives their number */
#define GUARD_COLL(req, call, gc) \
    do { if (g_guard) { gbuf *gb_ = NULL; int k_ = (gc); guard_buffers((req), (call), gb_, k_, _g.ra); free(gb_); } } while (0)
/* MPI_Finalize, MPI_Abort: nothing is protected any more */
static void guard_finish(void) {
    if (!g_guard) return;
    guard_flush();
    gw_begin(); g_nspans = 0; g_nruns = 0; gw_end();
    g_applied = 0; g_guard = 0;
}

/* ---- the SIGSEGV handler */
#ifndef STRETTO_PIN_ONLY
static int guard_in_mpi(uintptr_t a) {
    for (int i = 0; i < g_nlibtext; i++) if (a >= g_libtext[i].lo && a < g_libtext[i].hi) return 1;
    return 0;
}
/* The access comes from the MPI library: its own code, or a leaf such as memcpy that it
   called (whose return address is still on the top of the stack). */
static int guard_by_mpi(const ucontext_t *uc) {
    uintptr_t pc = uc->uc_mcontext.gregs[REG_RIP], sp = uc->uc_mcontext.gregs[REG_RSP];
    return guard_in_mpi(pc) || guard_in_mpi(*(const uintptr_t *)sp);
}
/* The protected run holding a's page and the pending span holding a (*k = -1 if none),
   read consistently against another thread's update. 0 if the page is not protected. */
static int guard_lookup(uintptr_t a, grun *run, gspan *span, int *k) {
    for (;;) {
        unsigned s = __atomic_load_n(&g_gseq, __ATOMIC_ACQUIRE);
        if (s & 1) continue;
        int found = 0, n = g_nruns, lo = 0, hi = n - 1, at = -1;
        *k = -1;
        while (lo <= hi) { int m = (lo + hi) / 2; if (g_runs[m].lo <= a) { at = m; lo = m + 1; } else hi = m - 1; }
        if (at >= 0 && a < g_runs[at].hi) {
            found = 1; *run = g_runs[at];
            int ns = g_nspans, b = 0, e = ns;
            while (b < e) { int m = (b + e) / 2; if (g_spans[m].lo <= a) b = m + 1; else e = m; }
            for (int j = b - 1, steps = 0; j >= 0 && steps < 256 && g_spans[j].lo + g_gmaxlen > a; j--, steps++)
                if (a < g_spans[j].hi) { *span = g_spans[j]; *k = j; break; }
        }
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
        if (__atomic_load_n(&g_gseq, __ATOMIC_RELAXED) == s) return found;
    }
}
static void guard_chain(int sig, siginfo_t *si, void *ctx) {
    struct sigaction *p = &g_prev_segv;
    if ((p->sa_flags & SA_SIGINFO) && p->sa_sigaction) { p->sa_sigaction(sig, si, ctx); return; }
    if (!(p->sa_flags & SA_SIGINFO) && p->sa_handler != SIG_DFL && p->sa_handler != SIG_IGN) { p->sa_handler(sig); return; }
    struct sigaction d;                         /* the default action: the access faults again and kills */
    memset(&d, 0, sizeof d); d.sa_handler = SIG_DFL; sigemptyset(&d.sa_mask);
    real_sigaction(sig, &d, NULL);
    if (si->si_code <= 0) raise(sig);           /* sent, not a fault */
}
static void guard_segv(int sig, siginfo_t *si, void *ctx) {
    int saved = errno;
    uintptr_t a = (uintptr_t)si->si_addr;
    ucontext_t *uc = ctx;
    grun run; gspan span; int k;
    if (si->si_code != SEGV_ACCERR || t_gwriting || !guard_lookup(a, &run, &span, &k)) {
        /* not a page the guard protects, unless the guard lifted it between the fault and
           the lookup: retry the access once before handing the fault on */
        if (si->si_code == SEGV_ACCERR && !t_gwriting && a != t_lastfault) t_lastfault = a;
        else { t_lastfault = 0; guard_chain(sig, si, ctx); }
        errno = saved;
        return;
    }
    t_lastfault = 0;
    if (k >= 0 && (t_gcaller || g_bufs) && t_gdepth == 0 && !(span.flags & 1) && !guard_by_mpi(uc)) {
        __atomic_fetch_or(&g_spans[k].flags, 1, __ATOMIC_RELAXED);
        guard_note(G_ACCESS, span.req, (uc->uc_mcontext.gregs[REG_ERR] & 2) != 0, (long)(a - span.base),
                   uc->uc_mcontext.gregs[REG_RIP], -1, NULL);
    }
    uintptr_t page = a & ~(uintptr_t)(g_pagesize - 1);
    if (mprotect((void *)page, g_pagesize, PROT_READ | PROT_WRITE) != 0
        && mprotect((void *)run.lo, run.hi - run.lo, PROT_READ | PROT_WRITE) != 0) {
        static const char msg[] = "stretto tracer: the buffer guard cannot unprotect a page\n";
        if (write(2, msg, sizeof msg - 1) < 0) { /* nothing more to do */ }
        guard_chain(sig, si, ctx);
    }
    errno = saved;
}
/* The guard's handler stays installed: a program's own SIGSEGV handler becomes the one that
   faults outside the guard's pages go to. */
int sigaction(int sig, const struct sigaction *act, struct sigaction *old) {
    if (!real_sigaction) real_sigaction = (int (*)(int, const struct sigaction *, struct sigaction *))dlsym(RTLD_NEXT, "sigaction");
    if (sig != SIGSEGV || !g_guard) return real_sigaction(sig, act, old);
    struct sigaction prev = g_prev_segv;
    if (act && !((act->sa_flags & SA_SIGINFO) && act->sa_sigaction == guard_segv)) g_prev_segv = *act;
    if (old) *old = prev;
    return 0;
}
sighandler_t signal(int sig, sighandler_t h) {
    static sighandler_t (*real)(int, sighandler_t);
    if (sig != SIGSEGV || !g_guard) {
        if (!real) real = (sighandler_t (*)(int, sighandler_t))dlsym(RTLD_NEXT, "signal");
        return real(sig, h);
    }
    sighandler_t prev = (g_prev_segv.sa_flags & SA_SIGINFO) ? SIG_DFL : g_prev_segv.sa_handler;
    memset(&g_prev_segv, 0, sizeof g_prev_segv); g_prev_segv.sa_handler = h; sigemptyset(&g_prev_segv.sa_mask);
    return prev;
}
static int guard_libtext(struct dl_phdr_info *info, size_t size, void *data) {
    static const char *mpi[] = {"libmpi", "libopen-", "mca_", "libmca", "libucp", "libucs", "libuct", "libucm", "libfabric",
                                "libpmix", "libpmi", "libprrte", "libhwloc", "libevent", "libpsm", "libibverbs", "librdmacm",
                                "libxpmem", "libknem", "libnl-"};
    (void)size; (void)data;
    const char *name = info->dlpi_name ? info->dlpi_name : "", *base = strrchr(name, '/');
    base = base ? base + 1 : name;
    int ours = 0, lib = 0;
    for (size_t i = 0; i < sizeof mpi / sizeof *mpi; i++) lib |= strncmp(base, mpi[i], strlen(mpi[i])) == 0;
    for (int i = 0; i < info->dlpi_phnum; i++) {
        const ElfW(Phdr) *p = &info->dlpi_phdr[i];
        uintptr_t lo = info->dlpi_addr + p->p_vaddr;
        if (p->p_type == PT_LOAD && (uintptr_t)guard_libtext >= lo && (uintptr_t)guard_libtext < lo + p->p_memsz) ours = 1;
    }
    if (!lib && !ours) return 0;
    for (int i = 0; i < info->dlpi_phnum && g_nlibtext < GUARD_LIBS; i++) {
        const ElfW(Phdr) *p = &info->dlpi_phdr[i];
        if (p->p_type != PT_LOAD || !(p->p_flags & PF_X)) continue;
        g_libtext[g_nlibtext].lo = info->dlpi_addr + p->p_vaddr;
        g_libtext[g_nlibtext].hi = g_libtext[g_nlibtext].lo + p->p_memsz;
        g_nlibtext++;
    }
    return 0;
}
/* After MPI_Init: the library and its components are loaded, its own handlers installed. */
static void guard_init(int provided) {
    const char *e = getenv("STRETTO_GUARD");
    g_guard_asked = e && strcmp(e, "1") == 0;
    if (!g_guard_asked || provided == MPI_THREAD_MULTIPLE) return;
    g_pagesize = sysconf(_SC_PAGESIZE);
    int fl = MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, rw = PROT_READ | PROT_WRITE;
    void *s = mmap(NULL, sizeof(gspan) * GUARD_MAX, rw, fl, -1, 0), *r = mmap(NULL, sizeof(grun) * (4 * GUARD_MAX + 1), rw, fl, -1, 0);
    void *n = mmap(NULL, sizeof(gnote) * GUARD_NOTES, rw, fl, -1, 0);
    if (s == MAP_FAILED || r == MAP_FAILED || n == MAP_FAILED) return;
    g_spans = s; g_runs = r; g_notes = n;    /* own mappings: never a program's buffer, never protected */
    dl_iterate_phdr(guard_libtext, NULL);
    if (!real_sigaction) real_sigaction = (int (*)(int, const struct sigaction *, struct sigaction *))dlsym(RTLD_NEXT, "sigaction");
    struct sigaction sa;
    memset(&sa, 0, sizeof sa); sa.sa_sigaction = guard_segv; sa.sa_flags = SA_SIGINFO | SA_ONSTACK | SA_RESTART; sigemptyset(&sa.sa_mask);
    if (real_sigaction(SIGSEGV, &sa, &g_prev_segv) == 0) g_guard = 1;
}
#else
static void guard_init(int provided) { (void)provided; }   /* the replay library has no guard */
#endif

/* ---- the buffers of a collective at this rank (into *out, malloc'ed); none on an
   intercommunicator. root < 0: the operation has no root (all*, scan, exscan). */
static int gc_ctx(MPI_Comm comm, int *np, int *me, gbuf **out) {
    int inter = 0;
    if (PMPI_Comm_test_inter(comm, &inter) != MPI_SUCCESS || inter) return -1;
    PMPI_Comm_size(comm, np); PMPI_Comm_rank(comm, me);
    *out = malloc(sizeof(gbuf) * (2 * (size_t)*np + 2));
    return 0;
}
static MPI_Aint gc_ext(MPI_Datatype dt) { MPI_Aint lb = 0, ext = 0; if (dt != MPI_DATATYPE_NULL) PMPI_Type_get_extent(dt, &lb, &ext); return ext; }
#define GB(p, n, t, w) ((*out)[k++] = (gbuf){(p), (n), (t), (w), 0})
#define GC_BEGIN int np, me, k = 0; if (gc_ctx(comm, &np, &me, out) < 0) return 0
static int gc_bcast(const void *b, int n, MPI_Datatype dt, int root, MPI_Comm comm, gbuf **out) {
    GC_BEGIN; GB(b, n, dt, me != root); return k;
}
/* reduce (root >= 0), allreduce and scan (root < 0); exscan's result is undefined at rank 0 */
static int gc_reduce(const void *s, const void *r, int n, MPI_Datatype dt, int root, int exscan, MPI_Comm comm, gbuf **out) {
    GC_BEGIN;
    if (s != MPI_IN_PLACE) GB(s, n, dt, 0);
    if ((root < 0 || me == root) && !(exscan && me == 0)) GB(r, n, dt, 1);
    return k;
}
/* gather (root >= 0) and allgather; displs: the v variants */
static int gc_gather(const void *s, int sn, MPI_Datatype sdt, const void *r, int rn, const int *rc, const int *d, MPI_Datatype rdt, int root, MPI_Comm comm, gbuf **out) {
    GC_BEGIN;
    if (s != MPI_IN_PLACE) GB(s, sn, sdt, 0);
    if (root < 0 || me == root) {
        if (!d) GB(r, (long)rn * np, rdt, 1);
        else for (int i = 0; i < np; i++) GB((const char *)r + d[i] * gc_ext(rdt), rc[i], rdt, 1);
    }
    return k;
}
static int gc_scatter(const void *s, int sn, const int *sc, const int *d, MPI_Datatype sdt, const void *r, int rn, MPI_Datatype rdt, int root, MPI_Comm comm, gbuf **out) {
    GC_BEGIN;
    if (me == root) {
        if (!d) GB(s, (long)sn * np, sdt, 0);
        else for (int i = 0; i < np; i++) GB((const char *)s + d[i] * gc_ext(sdt), sc[i], sdt, 0);
    }
    if (r != MPI_IN_PLACE) GB(r, rn, rdt, 1);
    return k;
}
/* alltoall (counts NULL), alltoallv (displacements in extents), alltoallw (types per rank, bytes) */
static int gc_alltoall(const void *s, int sn, const int *sc, const int *sd, const MPI_Datatype *sdt, const void *r, int rn,
                       const int *rc, const int *rd, const MPI_Datatype *rdt, int w, MPI_Comm comm, gbuf **out) {
    GC_BEGIN;
    for (int i = 0; i < np && s != MPI_IN_PLACE; i++) {
        if (!sc) { GB(s, (long)sn * np, sdt[0], 0); break; }
        GB((const char *)s + sd[i] * (w ? 1 : gc_ext(sdt[0])), sc[i], sdt[w ? i : 0], 0);
    }
    for (int i = 0; i < np; i++) {
        if (!rc) { GB(r, (long)rn * np, rdt[0], 1); break; }
        GB((const char *)r + rd[i] * (w ? 1 : gc_ext(rdt[0])), rc[i], rdt[w ? i : 0], 1);
    }
    return k;
}
/* reduce_scatter (rc) and reduce_scatter_block (n per rank) */
static int gc_redscat(const void *s, const void *r, const int *rc, int n, MPI_Datatype dt, MPI_Comm comm, gbuf **out) {
    GC_BEGIN;
    long total = 0;
    for (int i = 0; i < np; i++) total += rc ? rc[i] : n;
    if (s != MPI_IN_PLACE) { GB(s, total, dt, 0); GB(r, rc ? rc[me] : n, dt, 1); }
    else GB(r, total, dt, 1);
    return k;
}

/* ------------------------------------------------------------ small utils */
static int tsize(MPI_Datatype dt) { int s = 0; if (dt != MPI_DATATYPE_NULL) PMPI_Type_size(dt, &s); return s; }
/* The size a receive's count is computed with at its completion (status_fields), -1 without a
   type. A nonblocking receive keeps the size, not the handle: the program may free the type
   while the receive is pending ("Any communication that is currently using this datatype will
   complete normally", MPI 4.1, MPI_TYPE_FREE), and the library releases it when the request
   completes, before the completion is recorded; MPI_Get_count on the handle then reads freed
   memory (SLATE's Tile::irecv, MPI_ERR_TYPE in traced gelqf runs, 30 Oct 2026). */
static long recv_size(MPI_Datatype dt) { return dt == MPI_DATATYPE_NULL ? -1 : tsize(dt); }
/* Type signatures (analysis/stretto/types.py reads them): a named type by its name, a
   derived type flattened into runs of named types, "MPI_INT*4,MPI_DOUBLE*2", in type-map
   order. Combiners the flattening does not follow (darray, f90) and signatures longer than
   the record field give the opaque "derived:..." form, which the analysis treats as unknown.
   Flattened strings are cached per handle; MPI_Type_free evicts, since handles are reused. */
#define SIG_RUNS 32
#define SIG_DEPTH 16
typedef struct { char name[MPI_MAX_OBJECT_NAME + 1]; long count; } sigrun;
static int sig_push(sigrun *runs, int n, const char *name, long count) {
    if (n > 0 && strcmp(runs[n - 1].name, name) == 0) { runs[n - 1].count += count; return n; }
    if (n >= SIG_RUNS) return -1;
    snprintf(runs[n].name, sizeof runs[n].name, "%s", name); runs[n].count = count;
    return n + 1;
}
static int sig_flatten(MPI_Datatype dt, long mult, sigrun *runs, int n, int depth) {
    int ni, na, nd, comb;
    if (n < 0 || depth > SIG_DEPTH || mult <= 0) return -1;
    if (PMPI_Type_get_envelope(dt, &ni, &na, &nd, &comb) != MPI_SUCCESS) return -1;
    if (comb == MPI_COMBINER_NAMED) {
        char name[MPI_MAX_OBJECT_NAME]; int len = 0;
        PMPI_Type_get_name(dt, name, &len);
        return len ? sig_push(runs, n, name, mult) : -1;
    }
    int *ints = malloc(sizeof(int) * (ni > 0 ? ni : 1)); MPI_Aint *addrs = malloc(sizeof(MPI_Aint) * (na > 0 ? na : 1));
    MPI_Datatype *types = malloc(sizeof(MPI_Datatype) * (nd > 0 ? nd : 1));
    if (PMPI_Type_get_contents(dt, ni, na, nd, ints, addrs, types) != MPI_SUCCESS) { free(ints); free(addrs); free(types); return -1; }
    int r = -1;
    switch (comb) {
    case MPI_COMBINER_DUP: case MPI_COMBINER_RESIZED:
        r = sig_flatten(types[0], mult, runs, n, depth + 1); break;
    case MPI_COMBINER_CONTIGUOUS:
        r = sig_flatten(types[0], mult * ints[0], runs, n, depth + 1); break;
    case MPI_COMBINER_VECTOR: case MPI_COMBINER_HVECTOR:
        r = sig_flatten(types[0], mult * ints[0] * ints[1], runs, n, depth + 1); break;
    case MPI_COMBINER_INDEXED_BLOCK: case MPI_COMBINER_HINDEXED_BLOCK:
        r = sig_flatten(types[0], mult * ints[0] * ints[1], runs, n, depth + 1); break;
    case MPI_COMBINER_INDEXED: case MPI_COMBINER_HINDEXED:
        r = n;
        for (int k = 1; k <= ints[0] && r >= 0; k++) if (ints[k] > 0) r = sig_flatten(types[0], mult * ints[k], runs, r, depth + 1);
        break;
    case MPI_COMBINER_STRUCT:
        r = n;
        for (int k = 0; k < ints[0] && r >= 0; k++) if (ints[1 + k] > 0) r = sig_flatten(types[k], mult * ints[1 + k], runs, r, depth + 1);
        break;
    case MPI_COMBINER_SUBARRAY: {
        long total = 1; int ndims = ints[0];
        for (int k = 0; k < ndims; k++) total *= ints[1 + ndims + k];   /* subsizes */
        r = sig_flatten(types[0], mult * total, runs, n, depth + 1); break; }
    default: r = -1;   /* darray, f90 types: not followed */
    }
    for (int k = 0; k < nd; k++) {   /* get_contents hands out references to the inner types */
        int ni2, na2, nd2, comb2;
        if (PMPI_Type_get_envelope(types[k], &ni2, &na2, &nd2, &comb2) == MPI_SUCCESS && comb2 != MPI_COMBINER_NAMED) PMPI_Type_free(&types[k]);
    }
    free(ints); free(addrs); free(types);
    return r;
}
static void tsig_compute(MPI_Datatype dt, char *out, size_t n) {
    sigrun runs[SIG_RUNS];
    int k = sig_flatten(dt, 1, runs, 0, 0);
    if (k > 0) {
        size_t len = 0; out[0] = 0;
        for (int i = 0; i < k; i++) {
            int w = runs[i].count == 1 ? snprintf(out + len, n - len, "%s%s", i ? "," : "", runs[i].name)
                                      : snprintf(out + len, n - len, "%s%s*%ld", i ? "," : "", runs[i].name, runs[i].count);
            if (w < 0 || (size_t)w >= n - len) { k = -1; break; }
            len += w;
        }
        if (k > 0) return;
    }
    int ni, na, nd, comb; MPI_Aint lb = 0, ext = 0; int sz = 0;
    PMPI_Type_get_envelope(dt, &ni, &na, &nd, &comb);
    PMPI_Type_get_extent(dt, &lb, &ext); PMPI_Type_size(dt, &sz);
    snprintf(out, n, "derived:c%d/s%d/e%ld/lb%ld", comb, sz, (long)ext, (long)lb);
}
#define SIGCACHE 64
static struct { MPI_Datatype dt; char sig[256]; } g_sigs[SIGCACHE];
static int g_nsigs = 0;
static void tsig(MPI_Datatype dt, char *out, size_t n) {
    if (dt == MPI_DATATYPE_NULL) { snprintf(out, n, "null"); return; }
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < g_nsigs; i++) if (g_sigs[i].dt == dt) { snprintf(out, n, "%s", g_sigs[i].sig); pthread_mutex_unlock(&g_mu); return; }
    pthread_mutex_unlock(&g_mu);
    tsig_compute(dt, out, n);
    pthread_mutex_lock(&g_mu);
    if (g_nsigs < SIGCACHE) { g_sigs[g_nsigs].dt = dt; snprintf(g_sigs[g_nsigs].sig, sizeof g_sigs[g_nsigs].sig, "%s", out); g_nsigs++; }
    pthread_mutex_unlock(&g_mu);
}
int MPI_Type_free(MPI_Datatype *dt) {
    GUARD;
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < g_nsigs; i++) if (g_sigs[i].dt == *dt) { g_sigs[i] = g_sigs[--g_nsigs]; break; }
    pthread_mutex_unlock(&g_mu);
    return PMPI_Type_free(dt);
}
static void rb_type(rec_t *b, int count, MPI_Datatype dt) {
    char sig[256]; tsig(dt, sig, sizeof sig);
    rb_printf(b, ",\"count\":%d,\"tsize\":%d,\"tsig\":\"%s\"", count, tsize(dt), sig);
}
static void rb_src(rec_t *b, int src) {
    if (src == MPI_ANY_SOURCE) rb_printf(b, ",\"src\":-1,\"anysrc\":1");
    else if (src == MPI_PROC_NULL) rb_printf(b, ",\"src\":-1,\"procnull\":1");
    else rb_printf(b, ",\"src\":%d", src);
}
static void rb_tag(rec_t *b, int tag) {
    if (tag == MPI_ANY_TAG) rb_printf(b, ",\"tag\":-1,\"anytag\":1");
    else rb_printf(b, ",\"tag\":%d", tag);
}
/* The contents of (buf, count, dt) packed with MPI_Pack, in hexadecimal, as field key; only
   with STRETTO_PAYLOAD set, and only up to that many packed bytes (keybig:<size> above). */
static void rb_payload(rec_t *b, const char *key, const void *buf, int count, MPI_Datatype dt) {
    if (g_payload <= 0 || buf == MPI_IN_PLACE || count < 0 || dt == MPI_DATATYPE_NULL) return;
    /* the size first in MPI_Count: a message of 2 GiB or more has a packed size that MPI_Pack_size's
       int cannot hold, and MPI_Pack then fails under the communicator's fatal error handler,
       which ended the program (MPICH's large_type_sendrec test, a 4 GiB message) */
    MPI_Count tsize = 0;
    if (PMPI_Type_size_x(dt, &tsize) != MPI_SUCCESS || tsize < 0) return;
    if (tsize * (MPI_Count)count > g_payload) { rb_printf(b, ",\"%sbig\":%lld", key, (long long)(tsize * (MPI_Count)count)); return; }
    int size = 0, pos = 0;
    if (PMPI_Pack_size(count, dt, MPI_COMM_WORLD, &size) != MPI_SUCCESS || size < 0) return;
    if (size > g_payload) { rb_printf(b, ",\"%sbig\":%d", key, size); return; }
    unsigned char *packed = xrealloc(NULL, size > 0 ? size : 1);
    if (PMPI_Pack(buf, count, dt, packed, size, &pos, MPI_COMM_WORLD) == MPI_SUCCESS) {
        static const char digits[] = "0123456789abcdef";
        char *hex = xrealloc(NULL, 2 * (size_t)pos + 1);
        for (int i = 0; i < pos; i++) { hex[2 * i] = digits[packed[i] >> 4]; hex[2 * i + 1] = digits[packed[i] & 15]; }
        hex[2 * pos] = 0;
        rb_printf(b, ",\"%s\":\"%s\"", key, hex);
        free(hex);
    }
    free(packed);
}
/* Message sums (STRETTO_SUMS=1): a send record carries sum, a checksum of the message when the
   call returns, and the completion of a receive (its recv record, or its entry in the done list
   of a wait record) the checksum of the bytes it received, so that a run shows whether a
   message carried what its send buffer held at the call (docs/model.md, "Buffers"); the
   completion of a nonblocking send carries sumc, the checksum of its buffer then. Only
   contiguous messages, whose type's elements are dense and tile its extent, have one. */
static int g_sums = 0;
static int type_dense(MPI_Datatype dt, MPI_Aint *tlb, MPI_Aint *ext, MPI_Aint *size);
static uint64_t guard_sum(uintptr_t lo, uintptr_t hi);
/* The address of the message's first byte (*esize: the size of one element), 0 if none is taken. */
static uintptr_t sum_base(const void *buf, MPI_Datatype dt, MPI_Aint *esize) {
    MPI_Aint tlb, ext, size;
    if (!g_sums || buf == MPI_IN_PLACE || dt == MPI_DATATYPE_NULL || type_dense(dt, &tlb, &ext, &size) != 1 || ext != size) return 0;
    if (esize) *esize = size;
    return (uintptr_t)buf + tlb;
}
static void rb_sum(rec_t *b, uintptr_t base, long bytes) {
    if (base && bytes >= 0) rb_printf(b, ",\"sum\":\"%016llx\"", (unsigned long long)guard_sum(base, base + bytes));
}
static void rb_send_sum(rec_t *b, int dst, const void *buf, int count, MPI_Datatype dt) {
    MPI_Aint esize = 0;
    uintptr_t base = dst != MPI_PROC_NULL && count >= 0 ? sum_base(buf, dt, &esize) : 0;
    rb_sum(b, base, (long)count * esize);
}
static void rb_recv_sum(rec_t *b, uintptr_t base, MPI_Status *st, int ok) {
    int cancelled = 0;
    MPI_Count n = 0;
    if (!base || !ok || !st || st->MPI_SOURCE == MPI_PROC_NULL) return;
    PMPI_Test_cancelled(st, &cancelled);
    if (cancelled || PMPI_Get_elements_x(st, MPI_BYTE, &n) != MPI_SUCCESS || n == MPI_UNDEFINED) return;
    rb_sum(b, base, (long)n);
}
/* Buffer ranges (STRETTO_BUFS=1): a point-to-point record carries buf:[lo,hi], the addresses
   of the first byte of its message and of the byte after its last (lo = hi when it moves
   nothing), with dense:1 when the bytes between are all the message's (a contiguous type), so
   that the analysis can tell which operations share memory (docs/model.md, "Buffers"). */
static int g_bufs = 0;   /* declared with the guard's state */
static void rb_bufrange(rec_t *b, const void *buf, int count, MPI_Datatype dt) {
    MPI_Aint tlb, ext, size, lb, tex;
    if (!g_bufs || buf == MPI_IN_PLACE || count < 0 || dt == MPI_DATATYPE_NULL) return;
    int d = type_dense(dt, &tlb, &ext, &size);
    if (d < 0 || PMPI_Type_get_true_extent(dt, &lb, &tex) != MPI_SUCCESS) return;
    uintptr_t lo = (uintptr_t)buf + tlb, hi = count && size ? lo + (uintptr_t)((count - 1) * ext + tex) : lo;
    rb_printf(b, ",\"buf\":[%lu,%lu]", (unsigned long)lo, (unsigned long)hi);
    if (d == 1 && ext == size) rb_printf(b, ",\"dense\":1");
}
static void rb_send_data(rec_t *b, int dst, const void *buf, int count, MPI_Datatype dt) {
    if (dst != MPI_PROC_NULL) rb_payload(b, "data", buf, count, dt);
    rb_send_sum(b, dst, buf, count, dt);
    if (dst != MPI_PROC_NULL) rb_bufrange(b, buf, count, dt);
}

/* ------------------------------------------------------------- comm table */
static int comm_lookup(MPI_Comm c) {
    for (int i = 0; i < g_ncomms; i++) if (g_comms[i].c == c) return g_comms[i].id;
    return -1;
}
static int comm_add(MPI_Comm c) {
    if (g_ncomms == g_capcomms) { g_capcomms = g_capcomms ? g_capcomms * 2 : 16; g_comms = xrealloc(g_comms, sizeof *g_comms * g_capcomms); }
    g_comms[g_ncomms].c = c; g_comms[g_ncomms].id = g_next_comm++; g_ncomms++;
    return g_comms[g_ncomms - 1].id;
}
static void comm_forget(MPI_Comm c) {
    for (int i = 0; i < g_ncomms; i++) if (g_comms[i].c == c) { g_comms[i] = g_comms[--g_ncomms]; return; }
}
static int group_world_ranks(MPI_Group g, int **out) {
    MPI_Group w; int n;
    PMPI_Comm_group(MPI_COMM_WORLD, &w); PMPI_Group_size(g, &n);
    int *loc = malloc(sizeof(int) * (n > 0 ? n : 1)), *wr = malloc(sizeof(int) * (n > 0 ? n : 1));
    for (int i = 0; i < n; i++) loc[i] = i;
    PMPI_Group_translate_ranks(g, n, loc, w, wr);
    PMPI_Group_free(&w);
    free(loc); *out = wr; return n;
}
static int world_ranks(MPI_Comm c, int **out) {
    MPI_Group g; PMPI_Comm_group(c, &g); int n = group_world_ranks(g, out); PMPI_Group_free(&g); return n;
}
static int remote_world_ranks(MPI_Comm c, int **out) {
    MPI_Group g; PMPI_Comm_remote_group(c, &g); int n = group_world_ranks(g, out); PMPI_Group_free(&g); return n;
}
static int cmp_int(const void *a, const void *b) { return *(const int *)a - *(const int *)b; }
static int group_ordinal(const char *key) {
    for (int i = 0; i < g_ngroups; i++) if (strcmp(g_groups[i].key, key) == 0) return g_groups[i].count++;
    if (g_ngroups == g_capgroups) { g_capgroups = g_capgroups ? g_capgroups * 2 : 16; g_groups = xrealloc(g_groups, sizeof *g_groups * g_capgroups); }
    g_groups[g_ngroups].key = strdup(key); g_groups[g_ngroups].count = 1; g_ngroups++;
    return 0;
}
static int comm_id(MPI_Comm c);
/* Register a communicator and emit its comm record (ranks + group ordinal); req: the request of
   the MPI_Comm_idup it completes, -1 if none. A creation that gave this member MPI_COMM_NULL is
   recorded too, with id -1: the call is collective over the parent, and the analysis needs
   every member's part in it. */
static int comm_register(const char *how, MPI_Comm parent, MPI_Comm c, int req) {
    if (c == MPI_COMM_NULL) {
        int pid = comm_id(parent);
        REC(b, "comm"); rb_printf(&b, ",\"name\":\"%s\",\"parent\":%d,\"id\":-1", how, pid); rb_emit(&b);
        return -1;
    }
    pthread_mutex_lock(&g_mu);
    int id = comm_lookup(c);
    if (id < 0) id = comm_add(c);
    pthread_mutex_unlock(&g_mu);
    int pid = parent == c ? id : comm_id(parent);   /* a parent created by an unwrapped call is registered first */
    int inter = 0; PMPI_Comm_test_inter(c, &inter);
    int *wr; int n = world_ranks(c, &wr);
    rec_t kb; rb_init(&kb);
    if (!inter) {
        for (int i = 0; i < n; i++) rb_printf(&kb, "%s%d", i ? "," : "", wr[i]);
    } else {
        /* identity across both sides: every member, sorted */
        int *rr; int m = remote_world_ranks(c, &rr);
        int *all = malloc(sizeof(int) * (n + m > 0 ? n + m : 1));
        for (int i = 0; i < n; i++) all[i] = wr[i];
        for (int i = 0; i < m; i++) all[n + i] = rr[i];
        qsort(all, n + m, sizeof(int), cmp_int);
        for (int i = 0; i < n + m; i++) rb_printf(&kb, "%s%d", i ? "," : "", all[i]);
        free(all); free(rr);
    }
    pthread_mutex_lock(&g_mu);
    int gord = group_ordinal(kb.p);
    pthread_mutex_unlock(&g_mu);
    REC(b, "comm");
    rb_printf(&b, ",\"name\":\"%s\",\"parent\":%d,\"id\":%d", how, pid, id);
    if (req >= 0) rb_printf(&b, ",\"req\":%d", req);
    if (!inter) rb_printf(&b, ",\"ranks\":[%s]", kb.p);
    else {
        int *rr; int m = remote_world_ranks(c, &rr);
        rb_printf(&b, ",\"inter\":1,\"ranks\":[");
        for (int i = 0; i < m; i++) rb_printf(&b, "%s%d", i ? "," : "", rr[i]);
        rb_printf(&b, "],\"local\":[");
        for (int i = 0; i < n; i++) rb_printf(&b, "%s%d", i ? "," : "", wr[i]);
        rb_printf(&b, "],\"members\":[%s]", kb.p);
        free(rr);
    }
    rb_printf(&b, ",\"gord\":%d", gord);
    rb_free(&kb); free(wr);
    rb_emit(&b);
    return id;
}
static int comm_id(MPI_Comm c) {
    pthread_mutex_lock(&g_mu);
    int id = comm_lookup(c);
    pthread_mutex_unlock(&g_mu);
    if (id >= 0) return id;
    return comm_register("unknown", MPI_COMM_WORLD, c, -1);   /* created through an unwrapped call */
}
/* For replay/pin.c, which checks that a pinned operation is the one the trace recorded: the
   communicator's local id (its creation ordinal on this rank, the "comm" field of the records)
   and the return address of the program's MPI call in progress (what a "site" record names). */
__attribute__((visibility("hidden"))) int stretto_comm_ordinal(MPI_Comm c) { return comm_id(c); }
__attribute__((visibility("hidden"))) void *stretto_call_site(void) { return t_call_ra; }

/* ---------------------------------------------------------- request table
   Pending requests can share a handle: for a send that completed at once the library may
   return one shared request (Open MPI's empty request for an inline send, MPICH's
   lightweight requests). Entries are therefore told apart by the variable the program
   received the handle in (slot), which it hands back at the completion, else by the chain
   that posted them (the calling one's first), and else by age: the oldest entry of the
   handle goes first. A new request in the slot and with the handle of a pending one replaces
   it, since the program can no longer name the old one.
   A completion call names its entries before it calls MPI (req_claim) and retires them by id
   afterwards (done_entry): inside the call the library may free a request and give its handle
   to another thread's next request before the wrapper runs again, and a lookup by handle
   after the call would then take the other thread's entry, and that thread's this one (SLATE
   posts each Isend in a variable of its own and waits on a copy of the handle; idiom 46).
   Lookups therefore pass over an entry that a completion call in progress has named while
   another entry has the handle. Before 30 Oct 2026 entries were found by slot and age only,
   and with several threads either case credited a completion to another thread's request. */
/* The chain an entry belongs to: the calling one (its chain made now if it has none yet, so
   that a thread's first request and its later lookups name the same chain). */
static thr *req_owner(void) {
#ifndef STRETTO_PIN_ONLY
    return cur_chain();
#else
    return t_cur;
#endif
}
static int req_add(MPI_Request *slot, int kind, MPI_Datatype dt, int persistent, const void *buf) {   /* buf: a receive's buffer */
    MPI_Request r = *slot;
    thr *me = req_owner();
    int dropped = -1;
    reqent *e = NULL;
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < g_nreqs && !e; i++)
        if (g_reqs[i].req == r && !g_reqs[i].claims && (g_reqs[i].persistent || g_reqs[i].slot == slot)) e = &g_reqs[i];   /* recycled handle */
    if (e && !e->persistent) dropped = e->id;
    if (!e) {
        if (g_nreqs == g_capreqs) { g_capreqs = g_capreqs ? g_capreqs * 2 : 64; g_reqs = xrealloc(g_reqs, sizeof *g_reqs * g_capreqs); }
        e = &g_reqs[g_nreqs++];
    }
    int id = g_next_req++;
    *e = (reqent){r, id, kind, kind == 1 ? recv_size(dt) : -1, persistent, !persistent, 0, 0, slot, kind == 1 ? sum_base(buf, dt, NULL) : 0, 0, 0, me};
    pthread_mutex_unlock(&g_mu);
    guard_done(dropped, 0);
    return id;
}
static reqent *req_find_locked(MPI_Request r, MPI_Request *slot) {
    if (r == MPI_REQUEST_NULL) return NULL;
    reqent *best = NULL;
    int rank_best = -1;              /* an entry no call names first; then in the slot, the calling chain's, the oldest */
    for (int i = 0; i < g_nreqs; i++) {
        reqent *e = &g_reqs[i];
        if (e->req != r) continue;
        int k = (e->claims ? 0 : 3) + (slot && e->slot == slot ? 2 : e->owner == t_cur ? 1 : 0);
        if (k > rank_best || (k == rank_best && e->id < best->id)) { best = e; rank_best = k; }
    }
    return best;
}
static reqent *req_by_id_locked(int id) {
    for (int i = 0; i < g_nreqs; i++) if (g_reqs[i].id == id) return &g_reqs[i];
    return NULL;
}
/* The entries of a completion call's requests, before the call: ids[i] is reqs[i]'s, -1 if none
   (MPI_REQUEST_NULL, or a request the tracer does not know). slots: the program's array, NULL
   if not passed. */
static void req_claim(int n, const MPI_Request reqs[], MPI_Request *slots, int ids[]) {
    (void)req_owner();               /* the calling chain, which req_find_locked prefers */
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < n; i++) {
        reqent *e = req_find_locked(reqs[i], slots ? &slots[i] : NULL);
        ids[i] = e ? e->id : -1;
        if (e) e->claims++;
    }
    pthread_mutex_unlock(&g_mu);
}
/* The entries the call named and did not complete: no longer named by it. */
static void req_unclaim(int n, const int ids[], const char *retired) {   /* retired: those done_entry took, NULL if none */
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < n; i++) {
        if (ids[i] < 0 || (retired && retired[i])) continue;
        reqent *e = req_by_id_locked(ids[i]);
        if (e && e->claims) e->claims--;
    }
    pthread_mutex_unlock(&g_mu);
}
/* A pinned nonblocking receive reports its match when the completion call returns it. */
/* A nonblocking send's message, whose checksum its completion records (STRETTO_SUMS). */
static void req_set_sendsum(MPI_Request *slot, const void *buf, int count, MPI_Datatype dt) {
    MPI_Aint esize = 0;
    uintptr_t base = count >= 0 ? sum_base(buf, dt, &esize) : 0;
    if (!base) return;
    pthread_mutex_lock(&g_mu); reqent *e = req_find_locked(*slot, slot); if (e) { e->sbase = base; e->sbytes = (long)count * esize; } pthread_mutex_unlock(&g_mu);
}
static void req_set_pin(MPI_Request *slot, int h) {   /* h: the pin handle of stretto_pin_recv, 0 none */
    pthread_mutex_lock(&g_mu); reqent *e = req_find_locked(*slot, slot); if (e) e->pin1 = h; pthread_mutex_unlock(&g_mu);
}
static int req_id(MPI_Request r, MPI_Request *slot) {
    pthread_mutex_lock(&g_mu); reqent *e = req_find_locked(r, slot); int id = e ? e->id : -1; pthread_mutex_unlock(&g_mu); return id;
}
static void req_remove(MPI_Request r, MPI_Request *slot) {
    pthread_mutex_lock(&g_mu);
    reqent *e = req_find_locked(r, slot);
    if (e) *e = g_reqs[--g_nreqs];
    pthread_mutex_unlock(&g_mu);
}
/* A persistent request gets a fresh id at every Start (each start is a new operation). */
static int req_start(MPI_Request r, int *kind) {
    pthread_mutex_lock(&g_mu);
    reqent *e = req_find_locked(r, NULL);
    int id = -1;
    if (e) { e->id = g_next_req++; e->active = 1; id = e->id; *kind = e->kind; }
    else *kind = -1;
    pthread_mutex_unlock(&g_mu);
    return id;
}

/* ------------------------------------------------------------- init/fini */
#ifndef STRETTO_PIN_ONLY
/* The trace directory with its parents, as mkdir -p does. On a cluster the directory is often
   on a node-local disk that the job prepared on the launching node only; there a single mkdir
   failed on every other node, whose ranks then wrote no trace. */
static void make_dirs(const char *dir) {
    char p[1024];
    snprintf(p, sizeof p, "%s", dir);
    for (char *s = p + 1; *s; s++)
        if (*s == '/') { *s = '\0'; mkdir(p, 0777); *s = '/'; }
    mkdir(p, 0777);
}
#endif
static void open_trace(int provided) {
    PMPI_Comm_rank(MPI_COMM_WORLD, &g_rank);
#ifndef STRETTO_PIN_ONLY
    Dl_info self;
    if (dladdr((void *)open_trace, &self)) g_self_base = self.dli_fbase;
    const char *payload = getenv("STRETTO_PAYLOAD");
    if (payload) g_payload = atol(payload);
    const char *sums = getenv("STRETTO_SUMS");
    g_sums = sums && atoi(sums) > 0;
    const char *bufs = getenv("STRETTO_BUFS");
    g_bufs = bufs && atoi(bufs) > 0;
    const char *dir = getenv("STRETTO_TRACE_DIR");
    if (!dir) dir = "traces";
    make_dirs(dir);
    char path[1024];
    snprintf(path, sizeof path, "%s/rank-%d.jsonl", dir, g_rank);
    g_out = tw_open(path);
    if (!g_out) g_out = fopen(path, "w");
    if (!g_out) {
        /* no trace for this rank: the loader reports the rank as missing, and nothing is
           written into the program's own output */
        fprintf(stderr, "stretto tracer: rank %d: cannot write %s: ", g_rank, path);
        perror(NULL);
    }
#endif
    stretto_pin_init(g_rank);
    g_level = provided;
#ifndef STRETTO_PIN_ONLY
    {   /* the initialising thread is chain 0 */
        thr *c = cur_chain();
        pthread_mutex_lock(&g_mu);
        if (c->id < 0) { c->id = 0; if (g_nch < 1) __atomic_store_n(&g_nch, 1, __ATOMIC_RELEASE); }
        snprintf(c->name, sizeof c->name, "0");
        pthread_mutex_unlock(&g_mu);
        g_issue = g_threads_on && provided == MPI_THREAD_MULTIPLE;
        g_in_explicit_task = (int (*)(void))dlsym(RTLD_DEFAULT, "omp_in_explicit_task");
        const char *so = getenv("STRETTO_SYNC_ORDER");
        if (g_threads_on && so && strcmp(so, "0") != 0) {
            snprintf(path, sizeof path, "%s/sync-%d.txt", dir, g_rank);
            FILE *f = fopen(path, "w");
            if (!f) { fprintf(stderr, "stretto tracer: rank %d: cannot write %s: ", g_rank, path); perror(NULL); }
            else fprintf(f, "# stretto sync order 1: lock chain ordinal seq [f]\n");
            __atomic_store_n(&g_sync, f, __ATOMIC_RELEASE);   /* other threads may lock already */
            snprintf(path, sizeof path, "%s/tasks-%d.txt", dir, g_rank);
            FILE *ft = fopen(path, "w");
            if (!ft) { fprintf(stderr, "stretto tracer: rank %d: cannot write %s: ", g_rank, path); perror(NULL); }
            else fprintf(ft, "# stretto task starts 1: chain\n");
            __atomic_store_n(&g_tasks, ft, __ATOMIC_RELEASE);
        }
        g_lockgates = g_threads_on && stretto_pin_locks_on();
    }
#endif
    guard_init(provided);
    int np; PMPI_Comm_size(MPI_COMM_WORLD, &np);
    REC(b, "init"); rb_printf(&b, ",\"np\":%d,\"thread\":%d,\"version\":%d", np, provided, TRACE_VERSION);
    if (g_issue) rb_printf(&b, ",\"issue\":1");
    if (g_threads_on) rb_printf(&b, ",\"lockorder\":1");
#ifndef STRETTO_PIN_ONLY
    if (g_threads_on && g_at_on && g_at_seen) rb_printf(&b, ",\"atomics\":1");
#endif
    if (!g_threads_on) rb_printf(&b, ",\"threads\":0");
    if (g_guard_asked) rb_printf(&b, ",\"guard\":%d", g_guard);
#ifndef STRETTO_PIN_ONLY
    {   /* the node: the lowest world rank that shares memory with this one. Whether two ranks
           share a node decides the transport between them, and with it the eager limit */
        MPI_Comm sh;
        int node = -1;
        if (PMPI_Comm_split_type(MPI_COMM_WORLD, MPI_COMM_TYPE_SHARED, 0, MPI_INFO_NULL, &sh) == MPI_SUCCESS) {
            PMPI_Allreduce(&g_rank, &node, 1, MPI_INT, MPI_MIN, sh);
            PMPI_Comm_free(&sh);
        }
        if (node >= 0) rb_printf(&b, ",\"node\":%d", node);
    }
#endif
    rb_emit(&b);
    comm_register("world", MPI_COMM_WORLD, MPI_COMM_WORLD, -1);   /* local id 0 */
    comm_register("self", MPI_COMM_WORLD, MPI_COMM_SELF, -1);     /* local id 1 */
}
/* MPI_Init and MPI_Init_thread count as MPI calls of their thread: the threads the library
   starts inside them are its own, and are not followed. */
int MPI_Init(int *argc, char ***argv) {
    t_mpidepth++;
    int rc = PMPI_Init(argc, argv), provided = MPI_THREAD_SINGLE;
    PMPI_Query_thread(&provided);      /* an implementation may provide more than MPI_Init asks */
    open_trace(provided);
    t_mpidepth--;
    return rc;
}
int MPI_Init_thread(int *argc, char ***argv, int req, int *prov) {
    t_mpidepth++;
    int rc = PMPI_Init_thread(argc, argv, req, prov); open_trace(*prov);
    t_mpidepth--;
    return rc;
}
/* At MPI_Finalize, the receives the program cancelled and never completed (ADLB cancels its
   pre-posted receives at shutdown and leaves them): each is tested once, which the program can
   no longer do, and a cancelstatus record says what became of it: cancelled 1 (the cancel
   succeeded, the receive took no message), 0 with its status (it took a message), or null (the
   test found it incomplete: unknown). Inlined, so that the records name the program's call of
   MPI_Finalize (REC). */
static void status_fields(rec_t *b, MPI_Status *st, long rsize, int ok);
static inline __attribute__((always_inline)) void cancelled_outcomes(void) {
    pthread_mutex_lock(&g_mu);
    int n = 0;
    reqent *left = g_nreqs ? xrealloc(NULL, sizeof *left * g_nreqs) : NULL;
    for (int i = 0; i < g_nreqs; i++)
        if (g_reqs[i].kind == 1 && g_reqs[i].cancel_req && !g_reqs[i].persistent) left[n++] = g_reqs[i];
    pthread_mutex_unlock(&g_mu);
    for (int i = 0; i < n; i++) {
        MPI_Request r = left[i].req;
        MPI_Status st;
        int flag = 0, cancelled = 0, rc = PMPI_Test(&r, &flag, &st);
        if (rc == MPI_SUCCESS && flag) PMPI_Test_cancelled(&st, &cancelled);
        REC(b, "cancelstatus"); rb_printf(&b, ",\"req\":%d", left[i].id);
        if (rc != MPI_SUCCESS || !flag) rb_printf(&b, ",\"cancelled\":null");
        else if (cancelled) rb_printf(&b, ",\"cancelled\":1");
        else { status_fields(&b, &st, left[i].rsize, 1); rb_printf(&b, ",\"cancelled\":0"); }
        rb_emit(&b);
    }
    free(left);
}
int MPI_Finalize(void) {
    GUARD;
    guard_finish();
    cancelled_outcomes();
    stretto_pin_finalize();
    REC(b, "finalize"); if (g_truncated) rb_printf(&b, ",\"truncated\":1"); rb_emit(&b);
#ifndef STRETTO_PIN_ONLY
    sync_log_close();
    at_stats();
#endif
    pthread_mutex_lock(&g_mu);
    if (g_out && (ferror(g_out) | fclose(g_out)))
        fprintf(stderr, "stretto tracer: rank %d: writing the trace failed; it is incomplete\n", g_rank);
    g_out = NULL;
    pthread_mutex_unlock(&g_mu);
    return PMPI_Finalize();
}
int MPI_Abort(MPI_Comm comm, int code) {
    GUARD;
    guard_finish();
    REC(b, "abort"); rb_printf(&b, ",\"code\":%d", code); rb_emit(&b);
#ifndef STRETTO_PIN_ONLY
    pthread_mutex_lock(&g_mu); if (g_out) { fflush(g_out); tw_cut(); } pthread_mutex_unlock(&g_mu);
    sync_log_flush();
#endif
    return PMPI_Abort(comm, code);
}

/* ------------------------------------------------------- issue order (MULTIPLE)
   Under MPI_THREAD_MULTIPLE (and STRETTO_THREADS not 0) every call that posts a point-to-point
   operation or probes runs under one per-process lock and is numbered there ("iseq"), so the
   trace has the order in which MPI saw the postings of all threads; the blocking forms are
   rewritten as the nonblocking form under the lock and a wait outside it (a probe as a loop of
   Iprobe that releases the lock between tries). Matching is unchanged by the rewrite: a
   nonblocking operation is ordered by the call that initiates it (MPI 4.1 section 4.7.4). */
static pthread_mutex_t g_issmu = PTHREAD_MUTEX_INITIALIZER;
static long g_iseq = 0;
static inline void iss_lock(void) { if (g_issue) pthread_mutex_lock(&g_issmu); }
static inline void iss_unlock(void) { if (g_issue) pthread_mutex_unlock(&g_issmu); }
static inline long iss_next(void) { return g_issue ? g_iseq++ : -1; }      /* under iss_lock */
static inline void rb_iseq(rec_t *b, long iseq) { if (iseq >= 0) rb_printf(b, ",\"iseq\":%ld", iseq); }
static int g_unordered_seen = 0;
static void unordered(const char *call) {     /* a posting the issue lock does not order, written once */
    if (!g_issue || g_unordered_seen) return;
    g_unordered_seen = 1;
    REC(b, "unordered"); rb_printf(&b, ",\"call\":\"%s\"", call); rb_emit(&b);
}

/* ------------------------------------------------------------------ sends */
static void send_fields(rec_t *b, const char *mode, int count, MPI_Datatype dt, int dst, int tag, MPI_Comm comm) {
    rb_printf(b, ",\"mode\":\"%s\"", mode);
    if (dst == MPI_PROC_NULL) rb_printf(b, ",\"dst\":-1,\"procnull\":1"); else rb_printf(b, ",\"dst\":%d", dst);
    rb_printf(b, ",\"tag\":%d,\"comm\":%d", tag, comm_id(comm));
    rb_type(b, count, dt);
}
#define BLOCKING_SEND(NAME, INAME, MODE) \
int NAME(const void *buf, int count, MPI_Datatype dt, int dst, int tag, MPI_Comm comm) { \
    GUARD; stretto_pin_before_send(); \
    int sord_ = stretto_pin_gate(STRETTO_OP_SEND, dst == MPI_PROC_NULL); \
    if (dst != MPI_PROC_NULL) GUARD_BUF(-1, #NAME, buf, count, dt, 0, 0); \
    { REC(b, "begin"); rb_printf(&b, ",\"call\":\"send\""); send_fields(&b, MODE, count, dt, dst, tag, comm); rb_emit(&b); } \
    long iseq = -1; int rc; \
    if (g_issue) { \
        MPI_Request r_; iss_lock(); iseq = iss_next(); rc = P##INAME(buf, count, dt, dst, tag, comm, &r_); iss_unlock(); \
        stretto_pin_posted(STRETTO_OP_SEND, sord_); \
        if (rc == MPI_SUCCESS) rc = PMPI_Wait(&r_, MPI_STATUS_IGNORE); \
    } else { stretto_pin_posted(STRETTO_OP_SEND, sord_); rc = P##NAME(buf, count, dt, dst, tag, comm); } \
    { REC(b, "send"); send_fields(&b, MODE, count, dt, dst, tag, comm); rb_iseq(&b, iseq); rb_send_data(&b, dst, buf, count, dt); rb_emit(&b); } \
    return rc; }
BLOCKING_SEND(MPI_Send,  MPI_Isend,  "std")
BLOCKING_SEND(MPI_Ssend, MPI_Issend, "ssend")
BLOCKING_SEND(MPI_Bsend, MPI_Ibsend, "bsend")
BLOCKING_SEND(MPI_Rsend, MPI_Irsend, "rsend")
#define NONBLOCKING_SEND(NAME, MODE) \
int NAME(const void *buf, int count, MPI_Datatype dt, int dst, int tag, MPI_Comm comm, MPI_Request *req) { \
    GUARD; stretto_pin_before_send(); \
    int sord_ = stretto_pin_gate(STRETTO_OP_SEND, dst == MPI_PROC_NULL); \
    iss_lock(); long iseq = iss_next(); int rc = P##NAME(buf, count, dt, dst, tag, comm, req); iss_unlock(); \
    stretto_pin_posted(STRETTO_OP_SEND, sord_); \
    int id = rc == MPI_SUCCESS ? req_add(req, 0, dt, 0, NULL) : -1; \
    if (id >= 0 && g_sums && dst != MPI_PROC_NULL) req_set_sendsum(req, buf, count, dt); \
    REC(b, "send"); send_fields(&b, MODE, count, dt, dst, tag, comm); if (id >= 0) rb_printf(&b, ",\"req\":%d", id); \
    rb_iseq(&b, iseq); rb_send_data(&b, dst, buf, count, dt); rb_emit(&b); \
    if (id >= 0 && dst != MPI_PROC_NULL) GUARD_BUF(id, #NAME, buf, count, dt, 0, 0); \
    return rc; }
NONBLOCKING_SEND(MPI_Isend,  "isend")
NONBLOCKING_SEND(MPI_Issend, "issend")
NONBLOCKING_SEND(MPI_Ibsend, "ibsend")
NONBLOCKING_SEND(MPI_Irsend, "irsend")

static inline __attribute__((always_inline)) void unmodelled(const char *call);
/* persistent: *_init registers; Start emits the operation */
typedef struct { int count; MPI_Datatype dt; int peer, tag; MPI_Comm comm; const char *mode; void *buf; } pinfo;
static pinfo *g_pinfo = NULL; static MPI_Request *g_preq = NULL; static int g_npers = 0, g_cappers = 0;
static void pers_add(MPI_Request r, int count, MPI_Datatype dt, int peer, int tag, MPI_Comm comm, const char *mode, void *buf) {
    pthread_mutex_lock(&g_mu);
    if (g_npers == g_cappers) { g_cappers = g_cappers ? g_cappers * 2 : 16; g_pinfo = xrealloc(g_pinfo, sizeof *g_pinfo * g_cappers); g_preq = xrealloc(g_preq, sizeof *g_preq * g_cappers); }
    g_preq[g_npers] = r; g_pinfo[g_npers] = (pinfo){count, dt, peer, tag, comm, mode, buf}; g_npers++;
    pthread_mutex_unlock(&g_mu);
}
static pinfo *pers_find(MPI_Request r) {
    for (int i = 0; i < g_npers; i++) if (g_preq[i] == r) return &g_pinfo[i];
    return NULL;
}
static void pers_remove(MPI_Request r) {
    for (int i = 0; i < g_npers; i++) if (g_preq[i] == r) { g_preq[i] = g_preq[--g_npers]; g_pinfo[i] = g_pinfo[g_npers]; break; }
}
#ifdef STRETTO_MPI4
/* Partitioned requests (MPI-4) are not modelled, but with the guard on their buffers are
   followed (request kind 4): a receive buffer is MPI's from the Start, a received partition
   the program's again once MPI_Parrived reports it; a send partition is MPI's from its
   MPI_Pready. Every partition is one buffer of count elements. */
typedef struct { MPI_Request r; const void *buf; int parts; MPI_Count count; MPI_Datatype dt; int recv; } partent;
static partent *g_parts = NULL; static int g_nparts = 0, g_capparts = 0;
static void part_add(MPI_Request r, const void *buf, int parts, MPI_Count count, MPI_Datatype dt, int recv) {
    pthread_mutex_lock(&g_mu);
    if (g_nparts == g_capparts) { g_capparts = g_capparts ? g_capparts * 2 : 8; g_parts = xrealloc(g_parts, sizeof *g_parts * g_capparts); }
    g_parts[g_nparts++] = (partent){r, buf, parts, count, dt, recv};
    pthread_mutex_unlock(&g_mu);
}
static int part_find(MPI_Request r, partent *out) {
    int found = 0;
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < g_nparts; i++) if (g_parts[i].r == r) { *out = g_parts[i]; found = 1; break; }
    pthread_mutex_unlock(&g_mu);
    return found;
}
static void part_remove(MPI_Request r) {
    for (int i = 0; i < g_nparts; i++) if (g_parts[i].r == r) { g_parts[i] = g_parts[--g_nparts]; break; }
}
static gbuf part_buf(const partent *p, int i) {
    return (gbuf){(const char *)p->buf + (MPI_Aint)i * p->count * gc_ext(p->dt), (long)p->count, p->dt, p->recv, p->recv};
}
#endif
#define PERSISTENT_SEND(NAME, MODE) \
int NAME(const void *buf, int count, MPI_Datatype dt, int dst, int tag, MPI_Comm comm, MPI_Request *req) { \
    GUARD; int rc = P##NAME(buf, count, dt, dst, tag, comm, req); if (rc != MPI_SUCCESS) return rc; \
    req_add(req, 0, dt, 1, NULL); pers_add(*req, count, dt, dst, tag, comm, MODE, (void *)buf); return rc; }
PERSISTENT_SEND(MPI_Send_init,  "isend")
PERSISTENT_SEND(MPI_Ssend_init, "issend")
PERSISTENT_SEND(MPI_Bsend_init, "ibsend")
PERSISTENT_SEND(MPI_Rsend_init, "irsend")
int MPI_Recv_init(void *buf, int count, MPI_Datatype dt, int src, int tag, MPI_Comm comm, MPI_Request *req) {
    GUARD;
    int rc = PMPI_Recv_init(buf, count, dt, src, tag, comm, req); if (rc != MPI_SUCCESS) return rc;
    req_add(req, 1, dt, 1, buf); pers_add(*req, count, dt, src, tag, comm, "irecv", buf); return rc;
}
/* A pinned Start of a persistent wildcard receive cannot change the request's source, so
   it starts a shadow request created with the pinned source instead: the caller's handle
   is replaced by the shadow until the completion that returns it to them (see
   restore_shadow), and a later Start of the same handle is a fresh, unpinned operation. */
typedef struct { MPI_Request shadow, original; } shadowent;
static shadowent *g_shadows = NULL; static int g_nshadows = 0, g_capshadows = 0;
static void shadow_add(MPI_Request shadow, MPI_Request original) {
    pthread_mutex_lock(&g_mu);
    if (g_nshadows == g_capshadows) { g_capshadows = g_capshadows ? g_capshadows * 2 : 8; g_shadows = xrealloc(g_shadows, sizeof *g_shadows * g_capshadows); }
    g_shadows[g_nshadows++] = (shadowent){shadow, original};
    pthread_mutex_unlock(&g_mu);
}
static int shadow_pop(MPI_Request shadow, MPI_Request *original) {
    int found = 0;
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < g_nshadows; i++) if (g_shadows[i].shadow == shadow) { *original = g_shadows[i].original; g_shadows[i] = g_shadows[--g_nshadows]; found = 1; break; }
    pthread_mutex_unlock(&g_mu);
    return found;
}
/* After a completion: if the slot holds a shadow, free it and give the caller their request back. */
static void restore_shadow(MPI_Request *slot, MPI_Request before) {
    MPI_Request original;
    if (before == MPI_REQUEST_NULL || !shadow_pop(before, &original)) return;
    req_remove(before, slot);
    if (*slot == before) PMPI_Request_free(slot);
    *slot = original;
}
static inline __attribute__((always_inline)) void start_one(MPI_Request *rp, void *ra, long iseq) {
    MPI_Request r = *rp;
    int kind;
    int id = req_start(r, &kind);
    pthread_mutex_lock(&g_mu); pinfo *pi = pers_find(r); pinfo copy; if (pi) copy = *pi; pthread_mutex_unlock(&g_mu);
#ifdef STRETTO_MPI4
    partent part;
    if (!pi && kind == 4 && part_find(r, &part)) {
        REC(b, "unmodelled"); rb_printf(&b, ",\"call\":\"Start of a partitioned %s\",\"req\":%d", part.recv ? "receive" : "send", id); rb_emit(&b);
        if (!part.recv || part.parts <= 0) return;
        gbuf *gb = malloc(sizeof(gbuf) * part.parts);
        for (int i = 0; i < part.parts; i++) gb[i] = part_buf(&part, i);
        guard_buffers(id, "MPI_Start", gb, part.parts, ra);
        free(gb);
        return;
    }
#endif
    if (!pi) { unmodelled("Start of an untracked persistent request"); return; }   /* persistent collective, partitioned */
    gbuf gb = {copy.buf, copy.count, copy.dt, kind != 0, kind != 0};
    if (kind == 0) {
        stretto_pin_before_send();
        REC(b, "send"); send_fields(&b, copy.mode, copy.count, copy.dt, copy.peer, copy.tag, copy.comm);
        rb_printf(&b, ",\"req\":%d,\"persistent\":1", id); rb_iseq(&b, iseq); rb_send_sum(&b, copy.peer, copy.buf, copy.count, copy.dt);
        if (copy.peer != MPI_PROC_NULL) rb_bufrange(&b, copy.buf, copy.count, copy.dt);
        rb_emit(&b);
        if (id >= 0 && copy.peer != MPI_PROC_NULL) guard_buffers(id, "MPI_Start", &gb, 1, ra);
    } else {
        int src = copy.peer, tag = copy.tag, widx = -1;
        stretto_pin_before_recv();
        int pinned = stretto_pin_recv(&src, &tag, copy.comm, &widx);
        if (pinned < 0 && src == copy.peer && tag == copy.tag) req_set_pin(rp, pinned);   /* a chain pin that only checks */
        else if (!pinned) req_set_pin(rp, 0);
        else {
            MPI_Request shadow;
            if (PMPI_Recv_init(copy.buf, copy.count, copy.dt, src, tag, copy.comm, &shadow) == MPI_SUCCESS) {
                pthread_mutex_lock(&g_mu);
                if (g_nreqs == g_capreqs) { g_capreqs = g_capreqs ? g_capreqs * 2 : 64; g_reqs = xrealloc(g_reqs, sizeof *g_reqs * g_capreqs); }
                g_reqs[g_nreqs++] = (reqent){shadow, id, 1, recv_size(copy.dt), 1, 1, 0, pinned, rp, sum_base(copy.buf, copy.dt, NULL), 0, 0, t_cur};
                pthread_mutex_unlock(&g_mu);
                shadow_add(shadow, r);
                *rp = shadow;
            } else pinned = 0;
        }
        REC(b, "irecv"); rb_src(&b, copy.peer); rb_tag(&b, copy.tag); rb_printf(&b, ",\"comm\":%d", comm_id(copy.comm));
        rb_type(&b, copy.count, copy.dt); rb_printf(&b, ",\"req\":%d,\"persistent\":1", id); rb_iseq(&b, iseq); rb_bufrange(&b, copy.buf, copy.count, copy.dt);
        if (widx >= 0) rb_printf(&b, ",\"widx\":%d", widx);
        if (pinned) rb_printf(&b, ",\"pinned\":{\"src\":%d,\"tag\":%d}", src, tag);
        rb_emit(&b);
        if (id >= 0 && copy.peer != MPI_PROC_NULL) guard_buffers(id, "MPI_Start", &gb, 1, ra);
    }
}
/* The gates of a persistent point-to-point start, before the issue lock: its chain ordinal,
   and in *kind STRETTO_OP_RECV or _SEND (-1 for another request). */
static int start_gate(MPI_Request r, int *kind) {
    pthread_mutex_lock(&g_mu); pinfo *pi = pers_find(r);
    int k = pi ? (strcmp(pi->mode, "irecv") == 0 ? STRETTO_OP_RECV : STRETTO_OP_SEND) : -1, null = pi && pi->peer == MPI_PROC_NULL;
    pthread_mutex_unlock(&g_mu);
    *kind = k;
    return k < 0 ? -1 : stretto_pin_gate(k, null);
}
int MPI_Start(MPI_Request *req) {
    GUARD; int k, o = start_gate(*req, &k);
    iss_lock(); stretto_pin_use_ord(k == STRETTO_OP_RECV ? o : -1); start_one(req, _g.ra, iss_next()); int rc = PMPI_Start(req); iss_unlock();
    if (k >= 0) stretto_pin_posted(k, o);
    return rc; }
int MPI_Startall(int n, MPI_Request reqs[]) {
    GUARD;
    int *ks = n > 0 ? malloc(sizeof(int) * 2 * n) : NULL, *os = ks ? ks + n : NULL;
    for (int i = 0; i < n && ks; i++) os[i] = start_gate(reqs[i], &ks[i]);
    iss_lock();
    for (int i = 0; i < n; i++) { stretto_pin_use_ord(ks && ks[i] == STRETTO_OP_RECV ? os[i] : -1); start_one(&reqs[i], _g.ra, iss_next()); }
    int rc = PMPI_Startall(n, reqs); iss_unlock();
    for (int i = 0; i < n && ks; i++) if (ks[i] >= 0) stretto_pin_posted(ks[i], os[i]);
    free(ks);
    return rc; }

/* -------------------------------------------------------------- receives */
/* status_fields' ok for a receive that returned rc: 1 success, 2 MPI_ERR_TRUNCATE, 0 another error */
static int recv_ok(int rc) {
    int cls = 0;
    return rc == MPI_SUCCESS ? 1 : PMPI_Error_class(rc, &cls) == MPI_SUCCESS && cls == MPI_ERR_TRUNCATE ? 2 : 0;
}
static void status_fields(rec_t *b, MPI_Status *st, long rsize, int ok) {
    int cancelled = 0;
    /* a receive that returned MPI_ERR_TRUNCATE (ok 2: a program that sets MPI_ERRORS_RETURN goes
       on) took the message of the status's source and tag; its count is not known */
    if (ok == 2 && st && st->MPI_SOURCE >= 0) {
        rb_printf(b, ",\"msrc\":%d,\"mtag\":%d,\"mcount\":null,\"trunc\":1", st->MPI_SOURCE, st->MPI_TAG);
        return;
    }
    if (!ok || !st) { rb_printf(b, ",\"msrc\":null,\"mtag\":null,\"mcount\":null"); return; }
    PMPI_Test_cancelled(st, &cancelled);
    if (cancelled) { rb_printf(b, ",\"msrc\":null,\"mtag\":null,\"mcount\":null,\"cancelled\":1"); return; }
    int cnt = -1;
    if (rsize >= 0) {          /* MPI_Get_count's arithmetic, on the size the type had at the posting */
        MPI_Count n = 0;
        PMPI_Get_elements_x(st, MPI_BYTE, &n);
        cnt = rsize == 0 ? (n ? MPI_UNDEFINED : 0) : (n % rsize || n / rsize > INT_MAX) ? MPI_UNDEFINED : (int)(n / rsize);
    }
    if (st->MPI_SOURCE == MPI_PROC_NULL) rb_printf(b, ",\"msrc\":null,\"mtag\":null,\"mcount\":0,\"procnull\":1");
    else if (cnt == MPI_UNDEFINED) rb_printf(b, ",\"msrc\":%d,\"mtag\":%d,\"mcount\":null", st->MPI_SOURCE, st->MPI_TAG);
    else rb_printf(b, ",\"msrc\":%d,\"mtag\":%d,\"mcount\":%d", st->MPI_SOURCE, st->MPI_TAG, cnt);
}
static void recv_args(rec_t *b, int src, int tag, MPI_Comm comm, int count, MPI_Datatype dt, int widx) {
    rb_src(b, src); rb_tag(b, tag); rb_printf(b, ",\"comm\":%d", comm_id(comm)); rb_type(b, count, dt);
    if (widx >= 0) rb_printf(b, ",\"widx\":%d", widx);
}
int MPI_Recv(void *buf, int count, MPI_Datatype dt, int src, int tag, MPI_Comm comm, MPI_Status *st) {
    GUARD; stretto_pin_before_recv();
    if (src != MPI_PROC_NULL) GUARD_BUF(-1, "MPI_Recv", buf, count, dt, 1, 0);
    int osrc = src, otag = tag, widx = -1;
    int rord_ = stretto_pin_gate(STRETTO_OP_RECV, src == MPI_PROC_NULL);
    int pinned = stretto_pin_recv(&src, &tag, comm, &widx);
    { REC(b, "begin"); rb_printf(&b, ",\"call\":\"recv\""); recv_args(&b, osrc, otag, comm, count, dt, widx); rb_emit(&b); }
    MPI_Status mine;
    if (st == MPI_STATUS_IGNORE) st = &mine;
    long iseq = -1; int rc;
    if (g_issue) {
        MPI_Request r_; iss_lock(); iseq = iss_next(); rc = PMPI_Irecv(buf, count, dt, src, tag, comm, &r_); iss_unlock();
        stretto_pin_posted(STRETTO_OP_RECV, rord_);
        if (rc == MPI_SUCCESS) rc = PMPI_Wait(&r_, st);
    } else { stretto_pin_posted(STRETTO_OP_RECV, rord_); rc = PMPI_Recv(buf, count, dt, src, tag, comm, st); }
    if (pinned && rc == MPI_SUCCESS) stretto_pin_matched(pinned, st->MPI_SOURCE);
    REC(b, "recv"); recv_args(&b, osrc, otag, comm, count, dt, widx); if (src != MPI_PROC_NULL) rb_bufrange(&b, buf, count, dt);
    status_fields(&b, st, recv_size(dt), recv_ok(rc)); rb_recv_sum(&b, sum_base(buf, dt, NULL), st, rc == MPI_SUCCESS);
    if (pinned) rb_printf(&b, ",\"pinned\":{\"src\":%d,\"tag\":%d}", src, tag);
    rb_iseq(&b, iseq);
    rb_emit(&b);
    return rc;
}
int MPI_Irecv(void *buf, int count, MPI_Datatype dt, int src, int tag, MPI_Comm comm, MPI_Request *req) {
    GUARD; stretto_pin_before_recv();
    int osrc = src, otag = tag, widx = -1;
    int rord_ = stretto_pin_gate(STRETTO_OP_RECV, src == MPI_PROC_NULL);
    int pinned = stretto_pin_recv(&src, &tag, comm, &widx);
    iss_lock(); long iseq = iss_next(); int rc = PMPI_Irecv(buf, count, dt, src, tag, comm, req); iss_unlock();
    stretto_pin_posted(STRETTO_OP_RECV, rord_);
    int id = rc == MPI_SUCCESS ? req_add(req, 1, dt, 0, buf) : -1;
    if (pinned && id >= 0) req_set_pin(req, pinned);
    REC(b, "irecv"); recv_args(&b, osrc, otag, comm, count, dt, widx); if (id >= 0) rb_printf(&b, ",\"req\":%d", id);
    if (osrc != MPI_PROC_NULL) rb_bufrange(&b, buf, count, dt);
    if (pinned) rb_printf(&b, ",\"pinned\":{\"src\":%d,\"tag\":%d}", src, tag);
    rb_iseq(&b, iseq);
    rb_emit(&b);
    if (id >= 0 && osrc != MPI_PROC_NULL) GUARD_BUF(id, "MPI_Irecv", buf, count, dt, 1, 1);
    return rc;
}
static inline __attribute__((always_inline)) void sendrecv_send(const void *sbuf, int scount, MPI_Datatype sdt, int dst, int stag, MPI_Comm comm, int *reqid, long siseq) {
    stretto_pin_before_send();
    pthread_mutex_lock(&g_mu); *reqid = g_next_req++; pthread_mutex_unlock(&g_mu);
    { REC(b, "send"); send_fields(&b, "isend", scount, sdt, dst, stag, comm); rb_printf(&b, ",\"req\":%d", *reqid);
      rb_iseq(&b, siseq); rb_send_data(&b, dst, sbuf, scount, sdt); rb_emit(&b); }
}
static inline __attribute__((always_inline)) int sendrecv_recv(int rcount, MPI_Datatype rdt, int *src, int *rtag, MPI_Comm comm, int *widx) {
    int osrc = *src, otag = *rtag;
    int pinned = stretto_pin_recv(src, rtag, comm, widx);
    { REC(b, "begin"); rb_printf(&b, ",\"call\":\"recv\""); recv_args(&b, osrc, otag, comm, rcount, rdt, *widx); rb_emit(&b); }
    return pinned;
}
static inline __attribute__((always_inline)) int sendrecv_common(const void *sbuf, int scount, MPI_Datatype sdt, int dst, int stag, int rcount, MPI_Datatype rdt, int *src, int *rtag, MPI_Comm comm, int *widx, int *reqid, long siseq) {
    /* Modelled as Isend + Recv + Wait. */
    sendrecv_send(sbuf, scount, sdt, dst, stag, comm, reqid, siseq);
    return sendrecv_recv(rcount, rdt, src, rtag, comm, widx);
}
static inline __attribute__((always_inline)) void sendrecv_finish(const void *rbuf, int rcount, MPI_Datatype rdt, int osrc, int otag, int src, int rtag, MPI_Comm comm, MPI_Status *st, int rc, int widx, int pinned, int reqid, long riseq) {
    if (pinned && rc == MPI_SUCCESS) stretto_pin_matched(pinned, st->MPI_SOURCE);
    { REC(b, "recv"); recv_args(&b, osrc, otag, comm, rcount, rdt, widx); status_fields(&b, st, recv_size(rdt), recv_ok(rc));
      rb_recv_sum(&b, sum_base(rbuf, rdt, NULL), st, rc == MPI_SUCCESS); if (osrc != MPI_PROC_NULL) rb_bufrange(&b, rbuf, rcount, rdt);
      if (pinned) rb_printf(&b, ",\"pinned\":{\"src\":%d,\"tag\":%d}", src, rtag);
      rb_iseq(&b, riseq);
      rb_emit(&b); }
    { REC(b, "wait"); rb_printf(&b, ",\"kind\":\"wait\",\"reqs\":[%d],\"done\":[{\"req\":%d}]", reqid, reqid); rb_emit(&b); }
}
int MPI_Sendrecv(const void *sbuf, int scount, MPI_Datatype sdt, int dst, int stag,
                 void *rbuf, int rcount, MPI_Datatype rdt, int src, int rtag, MPI_Comm comm, MPI_Status *st) {
    GUARD;
    if (g_guard) {
        gbuf gb[2]; int k = 0;
        if (dst != MPI_PROC_NULL) gb[k++] = (gbuf){sbuf, scount, sdt, 0, 0};
        if (src != MPI_PROC_NULL) gb[k++] = (gbuf){rbuf, rcount, rdt, 1, 0};
        guard_buffers(-1, "MPI_Sendrecv", gb, k, _g.ra);
    }
    int osrc = src, otag = rtag, widx = -1, reqid, rc;
    long siseq = -1, riseq = -1;
    MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int sord_ = stretto_pin_gate(STRETTO_OP_SEND, dst == MPI_PROC_NULL), rord_;
    if (g_issue && sord_ >= 0 && !stretto_pin_gate_open(STRETTO_OP_RECV, src == MPI_PROC_NULL)) {
        /* a replay whose gates hold the receive back: the send is posted first, so that another
           thread's operations can come between the two postings, as in a run of the program
           (the two are concurrent, MPI 4.1 §3.10; Open MPI's own Sendrecv posts the receive
           first). Two threads' Sendrecvs on one envelope swap their messages only so; held
           under one lock, as below and in the traced run, they never do. A receive whose gates
           are open keeps that, so that what no gate orders runs as in the traced run. */
        MPI_Request rq[2] = {MPI_REQUEST_NULL, MPI_REQUEST_NULL};
        iss_lock(); siseq = iss_next();
        sendrecv_send(sbuf, scount, sdt, dst, stag, comm, &reqid, siseq);
        rc = PMPI_Isend(sbuf, scount, sdt, dst, stag, comm, &rq[0]);
        iss_unlock();
        stretto_pin_posted(STRETTO_OP_SEND, sord_);
        rord_ = stretto_pin_gate(STRETTO_OP_RECV, src == MPI_PROC_NULL);
        int pinned = sendrecv_recv(rcount, rdt, &src, &rtag, comm, &widx);
        iss_lock(); riseq = iss_next();
        if (rc == MPI_SUCCESS) rc = PMPI_Irecv(rbuf, rcount, rdt, src, rtag, comm, &rq[1]);
        iss_unlock();
        stretto_pin_posted(STRETTO_OP_RECV, rord_);
        if (rc == MPI_SUCCESS) {
            MPI_Status sts[2];
            rc = PMPI_Waitall(2, rq, sts);
            *st = sts[1];
            if (rc == MPI_ERR_IN_STATUS) rc = sts[0].MPI_ERROR != MPI_SUCCESS ? sts[0].MPI_ERROR : sts[1].MPI_ERROR;
        }
        sendrecv_finish(rbuf, rcount, rdt, osrc, otag, src, rtag, comm, st, rc, widx, pinned, reqid, riseq);
        return rc;
    }
    rord_ = stretto_pin_gate(STRETTO_OP_RECV, src == MPI_PROC_NULL);
    if (g_issue) {
        /* both postings under one hold of the issue lock, then one wait */
        iss_lock(); siseq = iss_next(); riseq = iss_next();
        int pinned = sendrecv_common(sbuf, scount, sdt, dst, stag, rcount, rdt, &src, &rtag, comm, &widx, &reqid, siseq);
        MPI_Request rq[2] = {MPI_REQUEST_NULL, MPI_REQUEST_NULL};
        rc = PMPI_Isend(sbuf, scount, sdt, dst, stag, comm, &rq[0]);
        if (rc == MPI_SUCCESS) rc = PMPI_Irecv(rbuf, rcount, rdt, src, rtag, comm, &rq[1]);
        iss_unlock();
        stretto_pin_posted(STRETTO_OP_SEND, sord_); stretto_pin_posted(STRETTO_OP_RECV, rord_);
        if (rc == MPI_SUCCESS) {
            MPI_Status sts[2];
            rc = PMPI_Waitall(2, rq, sts);
            *st = sts[1];
            if (rc == MPI_ERR_IN_STATUS) rc = sts[0].MPI_ERROR != MPI_SUCCESS ? sts[0].MPI_ERROR : sts[1].MPI_ERROR;
        }
        sendrecv_finish(rbuf, rcount, rdt, osrc, otag, src, rtag, comm, st, rc, widx, pinned, reqid, riseq);
        return rc;
    }
    int pinned = sendrecv_common(sbuf, scount, sdt, dst, stag, rcount, rdt, &src, &rtag, comm, &widx, &reqid, -1);
    stretto_pin_posted(STRETTO_OP_SEND, sord_); stretto_pin_posted(STRETTO_OP_RECV, rord_);
    rc = PMPI_Sendrecv(sbuf, scount, sdt, dst, stag, rbuf, rcount, rdt, src, rtag, comm, st);
    sendrecv_finish(rbuf, rcount, rdt, osrc, otag, src, rtag, comm, st, rc, widx, pinned, reqid, -1);
    return rc;
}
int MPI_Sendrecv_replace(void *buf, int count, MPI_Datatype dt, int dst, int stag, int src, int rtag, MPI_Comm comm, MPI_Status *st) {
    GUARD;
    if (dst != MPI_PROC_NULL || src != MPI_PROC_NULL) GUARD_BUF(-1, "MPI_Sendrecv_replace", buf, count, dt, src != MPI_PROC_NULL, 0);
    unordered("Sendrecv_replace");
    int osrc = src, otag = rtag, widx = -1, reqid;
    int sord_ = stretto_pin_gate(STRETTO_OP_SEND, dst == MPI_PROC_NULL), rord_ = stretto_pin_gate(STRETTO_OP_RECV, src == MPI_PROC_NULL);
    int pinned = sendrecv_common(buf, count, dt, dst, stag, count, dt, &src, &rtag, comm, &widx, &reqid, -1);
    MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    stretto_pin_posted(STRETTO_OP_SEND, sord_); stretto_pin_posted(STRETTO_OP_RECV, rord_);
    int rc = PMPI_Sendrecv_replace(buf, count, dt, dst, stag, src, rtag, comm, st);
    sendrecv_finish(buf, count, dt, osrc, otag, src, rtag, comm, st, rc, widx, pinned, reqid, -1);
    return rc;
}

/* -------------------------------------------------------------- completion */
static void idup_complete(MPI_Request before, int req);
static void reqs_list(rec_t *b, int n, const int ids[]) {   /* ids: the entries req_claim named */
    rb_printf(b, ",\"reqs\":[");
    for (int i = 0; i < n; i++) { if (ids[i] >= 0) rb_printf(b, "%s%d", i ? "," : "", ids[i]); else rb_printf(b, "%snull", i ? "," : ""); }
    rb_printf(b, "]");
}
/* The completion of request before, whose entry req_claim named (claimed, -1 if none): the
   entry is retired by its id, whatever entry now has the handle. */
static void done_entry(rec_t *b, int first, MPI_Request before, int claimed, MPI_Status *st, int ok) {
    if (before == MPI_REQUEST_NULL) return;
    pthread_mutex_lock(&g_mu);
    reqent *e = claimed >= 0 ? req_by_id_locked(claimed) : NULL;
    int id = e ? e->id : -1, kind = e ? e->kind : -1, persistent = e ? e->persistent : 0, cancel_req = e ? e->cancel_req : 0;
    int pin1 = e ? e->pin1 : 0;
    long rsize = e ? e->rsize : -1;
    uintptr_t sbase = e ? e->sbase : 0;
    long sbytes = e ? e->sbytes : 0;
    if (e && !persistent) { *e = g_reqs[--g_nreqs]; }
    else if (e) { e->active = 0; e->cancel_req = 0; if (e->claims) e->claims--; }
    pthread_mutex_unlock(&g_mu);
    guard_done(id, 1);
    if (kind == 3) idup_complete(before, id);
    if (id < 0) { rb_printf(b, "%s{\"req\":null}", first ? "" : ","); return; }
    rb_printf(b, "%s{\"req\":%d", first ? "" : ",", id);
    if (kind == 1) { status_fields(b, st, rsize, ok); rb_recv_sum(b, sbase, st, ok); }
    if (kind == 0 && sbase && guard_mapped(sbase) && (!sbytes || guard_mapped(sbase + sbytes - 1)))   /* the send buffer at the completion */
        rb_printf(b, ",\"sumc\":\"%016llx\"", (unsigned long long)guard_sum(sbase, sbase + sbytes));
    if (kind == 1 && pin1 && ok && st) {
        int cancelled = 0; PMPI_Test_cancelled(st, &cancelled);
        if (!cancelled) stretto_pin_matched(pin1, st->MPI_SOURCE);
    }
    else if (kind == 0 && cancel_req) {          /* a send that was cancelled: did the cancel succeed? */
        int cancelled = 0; if (ok && st) PMPI_Test_cancelled(st, &cancelled);
        rb_printf(b, ",\"cancelled\":%d", cancelled);
    }
    rb_printf(b, "}");
}
/* MPI_Request_get_status leaves the request to a later completion call: recorded as a poll (a
   loop over it is one). A true flag says the operation completed; for a receive the record then
   carries its status, since a request that is freed afterwards is never returned with one. */
static int flip_test(MPI_Request *req, int *flag, MPI_Status *st, int query);
int MPI_Request_get_status(MPI_Request req, int *flag, MPI_Status *st) {
    GUARD;
    MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int rc = flip_test(&req, flag, st, 1);
    if (rc == -1) rc = PMPI_Request_get_status(req, flag, st);
    int id = req_id(req, NULL);
    REC(b, "wait"); rb_printf(&b, ",\"kind\":\"getstatus\",\"flag\":%d", *flag); reqs_list(&b, 1, &id); rb_printf(&b, ",\"done\":[]");
    if (*flag && rc == MPI_SUCCESS && req != MPI_REQUEST_NULL) {
        pthread_mutex_lock(&g_mu);
        reqent *e = req_find_locked(req, NULL);
        int kind = e ? e->kind : -1; long rsize = e ? e->rsize : -1;
        pthread_mutex_unlock(&g_mu);
        if (kind == 1) status_fields(&b, st, rsize, 1);
    }
    rb_emit_kind(&b, !*flag);
    return rc;
}
static inline __attribute__((always_inline)) void begin_wait(const char *kind, int n, const int ids[]) {
    REC(b, "begin"); rb_printf(&b, ",\"call\":\"wait\",\"kind\":\"%s\"", kind); reqs_list(&b, n, ids); rb_emit(&b);
}
int MPI_Wait(MPI_Request *req, MPI_Status *st) {
    GUARD;
    MPI_Request before = *req; MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int id; req_claim(1, &before, req, &id);
    begin_wait("wait", 1, &id);
    int rc = PMPI_Wait(req, st);
    REC(b, "wait"); rb_printf(&b, ",\"kind\":\"wait\""); reqs_list(&b, 1, &id); rb_printf(&b, ",\"done\":["); done_entry(&b, 1, before, id, st, rc == MPI_SUCCESS); rb_printf(&b, "]"); rb_emit(&b);
    restore_shadow(req, before);
    return rc;
}
/* before: the requests as the program passed them; ids: their entries, named before the call
   (req_claim); done: the entries a completion retired (done_entry), the others are released
   at the end (req_unclaim) */
#define COPY_REQS(n, reqs) MPI_Request *before = malloc(sizeof(MPI_Request) * ((n) > 0 ? (n) : 1)); memcpy(before, reqs, sizeof(MPI_Request) * (n)); \
    int *ids = malloc(sizeof(int) * ((n) > 0 ? (n) : 1)); char *done = calloc((n) > 0 ? (n) : 1, 1); req_claim(n, before, reqs, ids)
#define FREE_REQS(n) req_unclaim(n, ids, done); free(before); free(ids); free(done)
#define OWN_STATUSES(n, sts) MPI_Status *mine = (sts == MPI_STATUSES_IGNORE) ? malloc(sizeof(MPI_Status) * ((n) > 0 ? (n) : 1)) : NULL; if (mine) sts = mine
int MPI_Waitall(int n, MPI_Request reqs[], MPI_Status sts[]) {
    GUARD; COPY_REQS(n, reqs); OWN_STATUSES(n, sts);
    begin_wait("waitall", n, ids);
    int rc = PMPI_Waitall(n, reqs, sts);
    REC(b, "wait"); rb_printf(&b, ",\"kind\":\"waitall\""); reqs_list(&b, n, ids); rb_printf(&b, ",\"done\":[");
    int first = 1; for (int i = 0; i < n; i++) if (before[i] != MPI_REQUEST_NULL) { done_entry(&b, first, before[i], ids[i], &sts[i], rc == MPI_SUCCESS); done[i] = 1; first = 0; }
    rb_printf(&b, "]"); rb_emit(&b);
    for (int i = 0; i < n; i++) restore_shadow(&reqs[i], before[i]);
    FREE_REQS(n); free(mine);
    return rc;
}
int MPI_Waitany(int n, MPI_Request reqs[], int *idx, MPI_Status *st) {
    GUARD; COPY_REQS(n, reqs); MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    begin_wait("waitany", n, ids);
    int rc = PMPI_Waitany(n, reqs, idx, st);
    REC(b, "wait"); rb_printf(&b, ",\"kind\":\"waitany\",\"idx\":%d", *idx); reqs_list(&b, n, ids); rb_printf(&b, ",\"done\":[");
    if (*idx != MPI_UNDEFINED) { done_entry(&b, 1, before[*idx], ids[*idx], st, rc == MPI_SUCCESS); done[*idx] = 1; }
    rb_printf(&b, "]"); rb_emit(&b);
    if (*idx != MPI_UNDEFINED) restore_shadow(&reqs[*idx], before[*idx]);
    FREE_REQS(n);
    return rc;
}
int MPI_Waitsome(int n, MPI_Request reqs[], int *outcount, int idx[], MPI_Status sts[]) {
    GUARD; COPY_REQS(n, reqs); OWN_STATUSES(n, sts);
    begin_wait("waitsome", n, ids);
    int rc = PMPI_Waitsome(n, reqs, outcount, idx, sts);
    REC(b, "wait"); rb_printf(&b, ",\"kind\":\"waitsome\""); reqs_list(&b, n, ids); rb_printf(&b, ",\"done\":[");
    if (*outcount != MPI_UNDEFINED) for (int i = 0; i < *outcount; i++) { done_entry(&b, i == 0, before[idx[i]], ids[idx[i]], &sts[i], rc == MPI_SUCCESS); done[idx[i]] = 1; }
    rb_printf(&b, "]"); rb_emit(&b);
    if (*outcount != MPI_UNDEFINED) for (int i = 0; i < *outcount; i++) restore_shadow(&reqs[idx[i]], before[idx[i]]);
    FREE_REQS(n); free(mine);
    return rc;
}
/* A test a flip pin forces (STRETTO_PIN_FLIP): 1, poll until its request is complete and return
   that, as a test that found it so; -1, return flag 0 without polling. */
static int flip_test(MPI_Request *req, int *flag, MPI_Status *st, int query) {
    int x = 0, y = 0, fkey = -1;
    int flip = stretto_pin_flip(1, MPI_ANY_SOURCE, MPI_ANY_TAG, MPI_COMM_WORLD, &x, &y, &fkey);
    if (flip == 0) return -1;
    if (flip == -1) { *flag = 0; return MPI_SUCCESS; }
    int rc;
    do rc = query ? PMPI_Request_get_status(*req, flag, st) : PMPI_Test(req, flag, st);
    while (rc == MPI_SUCCESS && !*flag);
    if (*flag) stretto_pin_flip_matched(fkey, -1, -1);
    return rc;
}
int MPI_Test(MPI_Request *req, int *flag, MPI_Status *st) {
    GUARD;
    MPI_Request before = *req; MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int id; req_claim(1, &before, req, &id);
    int rc = flip_test(req, flag, st, 0);
    if (rc == -1) rc = PMPI_Test(req, flag, st);
    REC(b, "wait"); rb_printf(&b, ",\"kind\":\"test\",\"flag\":%d", *flag); reqs_list(&b, 1, &id); rb_printf(&b, ",\"done\":[");
    if (*flag) done_entry(&b, 1, before, id, st, rc == MPI_SUCCESS);
    rb_printf(&b, "]"); rb_emit_kind(&b, !*flag);
    if (*flag) restore_shadow(req, before);
    else req_unclaim(1, &id, NULL);
    return rc;
}
int MPI_Testall(int n, MPI_Request reqs[], int *flag, MPI_Status sts[]) {
    GUARD; COPY_REQS(n, reqs); OWN_STATUSES(n, sts);
    int rc = PMPI_Testall(n, reqs, flag, sts);
    REC(b, "wait"); rb_printf(&b, ",\"kind\":\"testall\",\"flag\":%d", *flag); reqs_list(&b, n, ids); rb_printf(&b, ",\"done\":[");
    if (*flag) { int first = 1; for (int i = 0; i < n; i++) if (before[i] != MPI_REQUEST_NULL) { done_entry(&b, first, before[i], ids[i], &sts[i], rc == MPI_SUCCESS); done[i] = 1; first = 0; } }
    rb_printf(&b, "]"); rb_emit_kind(&b, !*flag);
    if (*flag) for (int i = 0; i < n; i++) restore_shadow(&reqs[i], before[i]);
    FREE_REQS(n); free(mine);
    return rc;
}
int MPI_Testany(int n, MPI_Request reqs[], int *idx, int *flag, MPI_Status *st) {
    GUARD; COPY_REQS(n, reqs); MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int rc = PMPI_Testany(n, reqs, idx, flag, st);
    REC(b, "wait"); rb_printf(&b, ",\"kind\":\"testany\",\"flag\":%d,\"idx\":%d", *flag, *idx); reqs_list(&b, n, ids); rb_printf(&b, ",\"done\":[");
    if (*flag && *idx != MPI_UNDEFINED) { done_entry(&b, 1, before[*idx], ids[*idx], st, rc == MPI_SUCCESS); done[*idx] = 1; }
    rb_printf(&b, "]"); rb_emit_kind(&b, !*flag);
    if (*flag && *idx != MPI_UNDEFINED) restore_shadow(&reqs[*idx], before[*idx]);
    FREE_REQS(n);
    return rc;
}
int MPI_Testsome(int n, MPI_Request reqs[], int *outcount, int idx[], MPI_Status sts[]) {
    GUARD; COPY_REQS(n, reqs); OWN_STATUSES(n, sts);
    int rc = PMPI_Testsome(n, reqs, outcount, idx, sts);
    REC(b, "wait"); rb_printf(&b, ",\"kind\":\"testsome\",\"flag\":%d", *outcount > 0); reqs_list(&b, n, ids); rb_printf(&b, ",\"done\":[");
    if (*outcount != MPI_UNDEFINED) for (int i = 0; i < *outcount; i++) { done_entry(&b, i == 0, before[idx[i]], ids[idx[i]], &sts[i], rc == MPI_SUCCESS); done[idx[i]] = 1; }
    rb_printf(&b, "]"); rb_emit_kind(&b, *outcount == 0);
    if (*outcount != MPI_UNDEFINED) for (int i = 0; i < *outcount; i++) restore_shadow(&reqs[idx[i]], before[idx[i]]);
    FREE_REQS(n); free(mine);
    return rc;
}
/* A receive the program cancelled and then frees: the free is replaced by a wait, which MPI
   guarantees to return at once for a cancelled operation (MPI 4.1 §4.8.4: it is local, whatever
   the other processes do) and which, like the free, leaves the handle MPI_REQUEST_NULL; the
   record then says whether the cancel succeeded (cancelled 1) or the receive took a message
   (cancelled 0 and its status), which a free would not tell. Not done for a send: Open MPI does
   not cancel sends, and a wait for one would wait for its receiver. Inlined, so that the record
   names the program's call site (REC). */
static inline __attribute__((always_inline)) int free_cancelled_recv(MPI_Request *req, int id, int *rc_out) {
    pthread_mutex_lock(&g_mu);
    reqent *e = req_find_locked(*req, req);
    int take = e && e->kind == 1 && e->cancel_req && !e->persistent, pin1 = e ? e->pin1 : 0;
    long rsize = e ? e->rsize : -1;
    pthread_mutex_unlock(&g_mu);
    if (!take) return 0;
    MPI_Status st;
    int rc = *rc_out = PMPI_Wait(req, &st), cancelled = 0;
    if (rc == MPI_SUCCESS) PMPI_Test_cancelled(&st, &cancelled);
    REC(b, "reqfree"); rb_printf(&b, ",\"req\":%d", id);
    if (rc == MPI_SUCCESS && !cancelled) {
        status_fields(&b, &st, rsize, 1);
        if (pin1) stretto_pin_matched(pin1, st.MPI_SOURCE);
    }
    if (rc == MPI_SUCCESS) rb_printf(&b, ",\"cancelled\":%d", cancelled);
    rb_emit(&b);
    guard_done(id, 0);
    return 1;
}
int MPI_Request_free(MPI_Request *req) {
    GUARD;
    int id = req_id(*req, req);
    MPI_Request handle = *req;
    int rc = MPI_SUCCESS;
    if (free_cancelled_recv(req, id, &rc)) { req_remove(handle, req); *req = MPI_REQUEST_NULL; return rc; }
    REC(b, "reqfree"); rb_printf(&b, ",\"req\":%d", id); rb_emit(&b);
    guard_done(id, 0);      /* the operation completes unobserved: its buffers are no longer followed */
    MPI_Request original;
    if (shadow_pop(*req, &original)) {     /* freed while a pinned start was in flight: free both */
        req_remove(*req, req); PMPI_Request_free(req); *req = original;
    }
    req_remove(*req, req);
    pthread_mutex_lock(&g_mu); pers_remove(*req);
#ifdef STRETTO_MPI4
    part_remove(*req);
#endif
    pthread_mutex_unlock(&g_mu);
    return PMPI_Request_free(req);
}
int MPI_Cancel(MPI_Request *req) {
    GUARD;
    pthread_mutex_lock(&g_mu); reqent *e = req_find_locked(*req, req); if (e) e->cancel_req = 1; pthread_mutex_unlock(&g_mu);
    REC(b, "cancel"); rb_printf(&b, ",\"req\":%d", req_id(*req, req)); rb_emit(&b);
    return PMPI_Cancel(req);
}

/* ------------------------------------------------------------------ probe */
/* A matched Mprobe/Improbe hands out a message handle that Mrecv/Imrecv later consume.
   The handle exposes neither the communicator nor the envelope, so they are kept here. */
#define MAXMSG 256
static struct { MPI_Message m; int comm, src, tag; } g_msg[MAXMSG];
static int g_nmsg = 0;
static void msg_add(MPI_Message m, MPI_Comm comm, MPI_Status *st) {
    if (m == MPI_MESSAGE_NULL || m == MPI_MESSAGE_NO_PROC) return;
    int cid = comm_id(comm);           /* takes g_mu itself */
    pthread_mutex_lock(&g_mu);
    int full = g_nmsg >= MAXMSG;
    if (!full) { g_msg[g_nmsg].m = m; g_msg[g_nmsg].comm = cid; g_msg[g_nmsg].src = st->MPI_SOURCE; g_msg[g_nmsg].tag = st->MPI_TAG; g_nmsg++; }
    int report = full && !g_truncated;
    if (full) g_truncated = 1;
    pthread_mutex_unlock(&g_mu);
    if (report) { REC(b, "overflow"); rb_printf(&b, ",\"what\":\"message table\""); rb_emit(&b); }
}
static int msg_take(MPI_Message m, int *comm, int *src, int *tag) {
    int found = 0;
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < g_nmsg; i++) if (g_msg[i].m == m) { *comm = g_msg[i].comm; *src = g_msg[i].src; *tag = g_msg[i].tag; g_msg[i] = g_msg[--g_nmsg]; found = 1; break; }
    pthread_mutex_unlock(&g_mu);
    return found;
}
static inline __attribute__((always_inline)) void probe_rec(const char *kind, int src, int tag, MPI_Comm comm, int flag, MPI_Status *st, int rc, int pidx, int pinned, int psrc, long iseq, int pord) {
    REC(b, "probe");
    rb_printf(&b, ",\"kind\":\"%s\"", kind); rb_src(&b, src); rb_tag(&b, tag); rb_printf(&b, ",\"comm\":%d,\"flag\":%d", comm_id(comm), flag);
    if (flag && pidx >= 0) rb_printf(&b, ",\"pidx\":%d", pidx);
    if (pinned) rb_printf(&b, ",\"pinned\":{\"src\":%d}", psrc);
    if (flag && rc == MPI_SUCCESS && st) { int cnt = -1; PMPI_Get_count(st, MPI_BYTE, &cnt); rb_printf(&b, ",\"msrc\":%d,\"mtag\":%d,\"mbytes\":%d", st->MPI_SOURCE, st->MPI_TAG, cnt); }
    if (flag) rb_iseq(&b, iseq);
    if (flag) stretto_pin_probe_commit(pidx, comm, tag, rc == MPI_SUCCESS && st ? st->MPI_SOURCE : -1, rc == MPI_SUCCESS && st ? st->MPI_TAG : -1);
    if (flag && rc == MPI_SUCCESS) stretto_pin_posted(STRETTO_OP_PROBE, pord);
    rb_emit_kind(&b, !flag);
}
/* Under the issue lock a blocking probe is a loop of nonblocking ones, each under the lock, so
   that the probe is ordered with the other threads' postings at the try that found the message. */
static int issued_probe(int src, int tag, MPI_Comm comm, MPI_Message *msg, MPI_Status *st, long *iseq) {
    int rc, found = 0;
    for (;;) {
        iss_lock();
        rc = msg ? PMPI_Improbe(src, tag, comm, &found, msg, st) : PMPI_Iprobe(src, tag, comm, &found, st);
        if (rc == MPI_SUCCESS && found) *iseq = iss_next();
        iss_unlock();
        if (rc != MPI_SUCCESS || found) return rc;
        sched_yield();
    }
}
int MPI_Probe(int src, int tag, MPI_Comm comm, MPI_Status *st) {
    GUARD; MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int pord = stretto_pin_gate(STRETTO_OP_PROBE, src == MPI_PROC_NULL);
    int osrc = src, otag = tag, pidx = -1; int pinned = stretto_pin_probe(&src, &tag, comm, &pidx);
    { REC(b, "begin"); rb_printf(&b, ",\"call\":\"probe\",\"kind\":\"probe\""); rb_src(&b, osrc); rb_tag(&b, otag); rb_printf(&b, ",\"comm\":%d", comm_id(comm)); rb_emit(&b); }
    long iseq = -1;
    int rc = g_issue ? issued_probe(src, tag, comm, NULL, st, &iseq) : PMPI_Probe(src, tag, comm, st);
    probe_rec("probe", osrc, otag, comm, 1, st, rc, pidx, pinned, src, iseq, pord); return rc;
}
/* A flip pin (STRETTO_PIN_FLIP) forces this Iprobe or Improbe: flip 1 waits for the message of
   fsrc and ftag and returns it (the blocking probe of the same envelope), flip -1 returns flag 0
   without polling; a probe pin with src -1 (pinned 2) returns flag 0 too. */
int MPI_Iprobe(int src, int tag, MPI_Comm comm, int *flag, MPI_Status *st) {
    GUARD; MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int osrc = src, otag = tag, pidx = -1, fsrc = src, ftag = tag, fkey = -1, rc = MPI_SUCCESS;
    int pord = stretto_pin_gate(STRETTO_OP_PROBE, src == MPI_PROC_NULL);
    long iseq = -1;
    int flip = stretto_pin_flip(0, src, tag, comm, &fsrc, &ftag, &fkey);
    int pinned = flip ? 0 : stretto_pin_probe(&src, &tag, comm, &pidx);
    if (flip) pidx = stretto_pin_probe_ordinal(osrc, otag);
    if (flip == 1) {
        rc = PMPI_Probe(fsrc, ftag, comm, st); *flag = rc == MPI_SUCCESS;
        if (*flag) stretto_pin_flip_matched(fkey, st->MPI_SOURCE, st->MPI_TAG);
        pinned = 1; src = fsrc;
    } else if (flip == -1 || pinned == 2) *flag = 0;
    else { iss_lock(); rc = PMPI_Iprobe(src, tag, comm, flag, st); if (rc == MPI_SUCCESS && *flag) iseq = iss_next(); iss_unlock(); }
    probe_rec("iprobe", osrc, otag, comm, *flag, st, rc, pidx, pinned, src, iseq, pord); return rc;
}
int MPI_Mprobe(int src, int tag, MPI_Comm comm, MPI_Message *msg, MPI_Status *st) {
    GUARD; MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int pord = stretto_pin_gate(STRETTO_OP_PROBE, src == MPI_PROC_NULL);
    int osrc = src, otag = tag, pidx = -1; int pinned = stretto_pin_probe(&src, &tag, comm, &pidx);
    { REC(b, "begin"); rb_printf(&b, ",\"call\":\"probe\",\"kind\":\"mprobe\""); rb_src(&b, osrc); rb_tag(&b, otag); rb_printf(&b, ",\"comm\":%d", comm_id(comm)); rb_emit(&b); }
    long iseq = -1;
    int rc = g_issue ? issued_probe(src, tag, comm, msg, st, &iseq) : PMPI_Mprobe(src, tag, comm, msg, st);
    if (rc == MPI_SUCCESS) msg_add(*msg, comm, st);
    probe_rec("mprobe", osrc, otag, comm, 1, st, rc, pidx, pinned, src, iseq, pord); return rc;
}
int MPI_Improbe(int src, int tag, MPI_Comm comm, int *flag, MPI_Message *msg, MPI_Status *st) {
    GUARD; MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int osrc = src, otag = tag, pidx = -1, fsrc = src, ftag = tag, fkey = -1, rc = MPI_SUCCESS;
    int pord = stretto_pin_gate(STRETTO_OP_PROBE, src == MPI_PROC_NULL);
    long iseq = -1;
    int flip = stretto_pin_flip(0, src, tag, comm, &fsrc, &ftag, &fkey);
    int pinned = flip ? 0 : stretto_pin_probe(&src, &tag, comm, &pidx);
    if (flip) pidx = stretto_pin_probe_ordinal(osrc, otag);
    if (flip == 1) {
        rc = PMPI_Mprobe(fsrc, ftag, comm, msg, st); *flag = rc == MPI_SUCCESS;
        if (*flag) stretto_pin_flip_matched(fkey, st->MPI_SOURCE, st->MPI_TAG);
        pinned = 1; src = fsrc;
    } else if (flip == -1 || pinned == 2) *flag = 0;
    else { iss_lock(); rc = PMPI_Improbe(src, tag, comm, flag, msg, st); if (rc == MPI_SUCCESS && *flag) iseq = iss_next(); iss_unlock(); }
    if (rc == MPI_SUCCESS && *flag) msg_add(*msg, comm, st);
    probe_rec("improbe", osrc, otag, comm, *flag, st, rc, pidx, pinned, src, iseq, pord); return rc;
}
/* Mrecv/Imrecv consume the probed message: recorded as a receive whose source/tag are the
   message's (known from the probe's status), so the loader matches it by FIFO. */
int MPI_Mrecv(void *buf, int count, MPI_Datatype dt, MPI_Message *msg, MPI_Status *st) {
    GUARD; MPI_Status mine; if (st == MPI_STATUS_IGNORE) st = &mine;
    int noproc = *msg == MPI_MESSAGE_NO_PROC;     /* from a probe of MPI_PROC_NULL: receives nothing */
    if (!noproc) GUARD_BUF(-1, "MPI_Mrecv", buf, count, dt, 1, 0);
    int comm = 0, src = -1, tag = -1; msg_take(*msg, &comm, &src, &tag);
    int rc = PMPI_Mrecv(buf, count, dt, msg, st);
    if (rc == MPI_SUCCESS) { src = st->MPI_SOURCE; tag = st->MPI_TAG; }
    REC(b, "recv"); rb_printf(&b, ",\"src\":%d,\"tag\":%d,\"comm\":%d,\"mrecv\":1", src, tag, comm); rb_type(&b, count, dt); if (!noproc) rb_bufrange(&b, buf, count, dt);
    if (noproc && rc != MPI_SUCCESS) rb_printf(&b, ",\"procnull\":1");   /* else the status says so */
    status_fields(&b, st, recv_size(dt), recv_ok(rc)); rb_recv_sum(&b, sum_base(buf, dt, NULL), st, rc == MPI_SUCCESS); rb_emit(&b);
    return rc;
}
int MPI_Imrecv(void *buf, int count, MPI_Datatype dt, MPI_Message *msg, MPI_Request *req) {
    GUARD;
    int comm = 0, src = -1, tag = -1, noproc = *msg == MPI_MESSAGE_NO_PROC; msg_take(*msg, &comm, &src, &tag);
    int rc = PMPI_Imrecv(buf, count, dt, msg, req);
    int id = rc == MPI_SUCCESS ? req_add(req, 1, dt, 0, buf) : -1;
    REC(b, "irecv"); rb_printf(&b, ",\"src\":%d,\"tag\":%d,\"comm\":%d,\"mrecv\":1", src, tag, comm); rb_type(&b, count, dt); if (!noproc) rb_bufrange(&b, buf, count, dt);
    if (noproc) rb_printf(&b, ",\"procnull\":1");
    if (id >= 0) rb_printf(&b, ",\"req\":%d", id);
    rb_emit(&b);
    if (id >= 0 && !noproc) GUARD_BUF(id, "MPI_Imrecv", buf, count, dt, 1, 1);
    return rc;
}

/* ------------------------------------------------------------ collectives */
/* What this rank contributes to a collective and what it receives, written as din and dout
   when payloads are recorded; a NULL buffer is left out. */
typedef struct { const void *in; int nin; MPI_Datatype tin; const void *out; int nout; MPI_Datatype tout; } cdata;
static inline __attribute__((always_inline)) void coll_rec(const char *name, MPI_Comm comm, int root, int count, MPI_Datatype dt, int reqid, int begin, const cdata *d) {
    REC(b, begin ? "begin" : "coll");
    if (begin) rb_printf(&b, ",\"call\":\"coll\"");
    rb_printf(&b, ",\"name\":\"%s\",\"comm\":%d,\"root\":%d", name, comm_id(comm), root); rb_type(&b, count, dt);
    if (reqid >= 0) rb_printf(&b, ",\"req\":%d", reqid);
    if (d && d->in) rb_payload(&b, "din", d->in, d->nin, d->tin);
    if (d && d->out) rb_payload(&b, "dout", d->out, d->nout, d->tout);
    rb_emit(&b);
}
/* This rank's rank in comm and the size of comm, when payloads are recorded; -1 otherwise and
   on an intercommunicator, whose collectives are recorded without payloads. */
static int coll_me(MPI_Comm comm, int *np) {
    int me = -1, inter = 0;
    *np = 0;
    if (g_payload <= 0) return -1;
    PMPI_Comm_test_inter(comm, &inter);
    if (inter) return -1;
    PMPI_Comm_rank(comm, &me); PMPI_Comm_size(comm, np);
    return me;
}
/* gc: the call's buffers for the guard (an expression filling gb_, see GUARD_COLL); D: the
   payload (WITH_DATA). A wrapper with a payload starts with GUARD itself. */
#define BLK(NAME, name, root, count, dt, call, gc) GUARD; BLKD(NAME, name, root, count, dt, call, NULL, gc)
#define BLKD(NAME, name, root, count, dt, call, D, gc) \
    GUARD_COLL(-1, #NAME, gc); \
    coll_rec(name, comm, root, count, dt, -1, 1, NULL); int rc = call; coll_rec(name, comm, root, count, dt, -1, 0, D); return rc;
#define NBL(NAME, name, root, count, dt, call, gc) \
    GUARD; int rc = call; int id_ = rc == MPI_SUCCESS ? req_add(req, 2, dt, 0, NULL) : -1; coll_rec(name, comm, root, count, dt, id_, 0, NULL); \
    if (id_ >= 0) GUARD_COLL(id_, #NAME, gc); \
    return rc;
/* the payload of a fixed-size collective: D is the cdata, built from me and np */
#define WITH_DATA(...) int np_ = 0, me = coll_me(comm, &np_); cdata d_ = __VA_ARGS__; const cdata *D = me >= 0 ? &d_ : NULL

int MPI_Barrier(MPI_Comm comm) { BLK(MPI_Barrier, "barrier", -1, 0, MPI_DATATYPE_NULL, PMPI_Barrier(comm), 0) }
int MPI_Bcast(void *b, int n, MPI_Datatype dt, int root, MPI_Comm comm) {
    GUARD; WITH_DATA({me == root ? b : NULL, n, dt, me != root ? b : NULL, n, dt});
    BLKD(MPI_Bcast, "bcast", root, n, dt, PMPI_Bcast(b, n, dt, root, comm), D, gc_bcast(b, n, dt, root, comm, &gb_)) }
int MPI_Reduce(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, int root, MPI_Comm comm) {
    GUARD; WITH_DATA({s, n, dt, me == root ? r : NULL, n, dt});
    BLKD(MPI_Reduce, "reduce", root, n, dt, PMPI_Reduce(s, r, n, dt, op, root, comm), D, gc_reduce(s, r, n, dt, root, 0, comm, &gb_)) }
int MPI_Allreduce(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, MPI_Comm comm) {
    GUARD; WITH_DATA({s, n, dt, r, n, dt});
    BLKD(MPI_Allreduce, "allreduce", -1, n, dt, PMPI_Allreduce(s, r, n, dt, op, comm), D, gc_reduce(s, r, n, dt, -1, 0, comm, &gb_)) }
int MPI_Gather(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, int root, MPI_Comm comm) {
    GUARD; WITH_DATA({s, sn, sdt, me == root ? r : NULL, rn * np_, rdt});
    BLKD(MPI_Gather, "gather", root, sn, sdt, PMPI_Gather(s, sn, sdt, r, rn, rdt, root, comm), D, gc_gather(s, sn, sdt, r, rn, NULL, NULL, rdt, root, comm, &gb_)) }
int MPI_Gatherv(const void *s, int sn, MPI_Datatype sdt, void *r, const int *rc_, const int *d, MPI_Datatype rdt, int root, MPI_Comm comm) { BLK(MPI_Gatherv, "gatherv", root, sn, sdt, PMPI_Gatherv(s, sn, sdt, r, rc_, d, rdt, root, comm), gc_gather(s, sn, sdt, r, 0, rc_, d, rdt, root, comm, &gb_)) }
int MPI_Scatter(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, int root, MPI_Comm comm) {
    GUARD; WITH_DATA({me == root ? s : NULL, sn * np_, sdt, r, rn, rdt});
    BLKD(MPI_Scatter, "scatter", root, rn, rdt, PMPI_Scatter(s, sn, sdt, r, rn, rdt, root, comm), D, gc_scatter(s, sn, NULL, NULL, sdt, r, rn, rdt, root, comm, &gb_)) }
int MPI_Scatterv(const void *s, const int *sc, const int *d, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, int root, MPI_Comm comm) { BLK(MPI_Scatterv, "scatterv", root, rn, rdt, PMPI_Scatterv(s, sc, d, sdt, r, rn, rdt, root, comm), gc_scatter(s, 0, sc, d, sdt, r, rn, rdt, root, comm, &gb_)) }
int MPI_Allgather(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, MPI_Comm comm) {
    GUARD; WITH_DATA({s, sn, sdt, r, rn * np_, rdt});
    BLKD(MPI_Allgather, "allgather", -1, sn, sdt, PMPI_Allgather(s, sn, sdt, r, rn, rdt, comm), D, gc_gather(s, sn, sdt, r, rn, NULL, NULL, rdt, -1, comm, &gb_)) }
int MPI_Allgatherv(const void *s, int sn, MPI_Datatype sdt, void *r, const int *rc_, const int *d, MPI_Datatype rdt, MPI_Comm comm) { BLK(MPI_Allgatherv, "allgatherv", -1, sn, sdt, PMPI_Allgatherv(s, sn, sdt, r, rc_, d, rdt, comm), gc_gather(s, sn, sdt, r, 0, rc_, d, rdt, -1, comm, &gb_)) }
int MPI_Alltoall(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, MPI_Comm comm) {
    GUARD; WITH_DATA({s, sn * np_, sdt, r, rn * np_, rdt});
    BLKD(MPI_Alltoall, "alltoall", -1, sn, sdt, PMPI_Alltoall(s, sn, sdt, r, rn, rdt, comm), D, gc_alltoall(s, sn, NULL, NULL, &sdt, r, rn, NULL, NULL, &rdt, 0, comm, &gb_)) }
int MPI_Alltoallv(const void *s, const int *sc, const int *sd, MPI_Datatype sdt, void *r, const int *rc_, const int *rd, MPI_Datatype rdt, MPI_Comm comm) { BLK(MPI_Alltoallv, "alltoallv", -1, 0, sdt, PMPI_Alltoallv(s, sc, sd, sdt, r, rc_, rd, rdt, comm), gc_alltoall(s, 0, sc, sd, &sdt, r, 0, rc_, rd, &rdt, 0, comm, &gb_)) }
int MPI_Alltoallw(const void *s, const int *sc, const int *sd, const MPI_Datatype *sdt, void *r, const int *rc_, const int *rd, const MPI_Datatype *rdt, MPI_Comm comm) { BLK(MPI_Alltoallw, "alltoallw", -1, 0, MPI_DATATYPE_NULL, PMPI_Alltoallw(s, sc, sd, sdt, r, rc_, rd, rdt, comm), gc_alltoall(s, 0, sc, sd, sdt, r, 0, rc_, rd, rdt, 1, comm, &gb_)) }
int MPI_Reduce_scatter(const void *s, void *r, const int *rc_, MPI_Datatype dt, MPI_Op op, MPI_Comm comm) { BLK(MPI_Reduce_scatter, "reduce_scatter", -1, 0, dt, PMPI_Reduce_scatter(s, r, rc_, dt, op, comm), gc_redscat(s, r, rc_, 0, dt, comm, &gb_)) }
int MPI_Reduce_scatter_block(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, MPI_Comm comm) { BLK(MPI_Reduce_scatter_block, "reduce_scatter_block", -1, n, dt, PMPI_Reduce_scatter_block(s, r, n, dt, op, comm), gc_redscat(s, r, NULL, n, dt, comm, &gb_)) }
int MPI_Scan(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, MPI_Comm comm) {
    GUARD; WITH_DATA({s, n, dt, r, n, dt});
    BLKD(MPI_Scan, "scan", -1, n, dt, PMPI_Scan(s, r, n, dt, op, comm), D, gc_reduce(s, r, n, dt, -1, 0, comm, &gb_)) }
int MPI_Exscan(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, MPI_Comm comm) {
    GUARD; WITH_DATA({s, n, dt, r, n, dt});
    BLKD(MPI_Exscan, "exscan", -1, n, dt, PMPI_Exscan(s, r, n, dt, op, comm), D, gc_reduce(s, r, n, dt, -1, 1, comm, &gb_)) }

int MPI_Ibarrier(MPI_Comm comm, MPI_Request *req) { NBL(MPI_Ibarrier, "ibarrier", -1, 0, MPI_DATATYPE_NULL, PMPI_Ibarrier(comm, req), 0) }
int MPI_Ibcast(void *b, int n, MPI_Datatype dt, int root, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Ibcast, "ibcast", root, n, dt, PMPI_Ibcast(b, n, dt, root, comm, req), gc_bcast(b, n, dt, root, comm, &gb_)) }
int MPI_Ireduce(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, int root, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Ireduce, "ireduce", root, n, dt, PMPI_Ireduce(s, r, n, dt, op, root, comm, req), gc_reduce(s, r, n, dt, root, 0, comm, &gb_)) }
int MPI_Iallreduce(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Iallreduce, "iallreduce", -1, n, dt, PMPI_Iallreduce(s, r, n, dt, op, comm, req), gc_reduce(s, r, n, dt, -1, 0, comm, &gb_)) }
int MPI_Igather(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, int root, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Igather, "igather", root, sn, sdt, PMPI_Igather(s, sn, sdt, r, rn, rdt, root, comm, req), gc_gather(s, sn, sdt, r, rn, NULL, NULL, rdt, root, comm, &gb_)) }
int MPI_Igatherv(const void *s, int sn, MPI_Datatype sdt, void *r, const int *rc_, const int *d, MPI_Datatype rdt, int root, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Igatherv, "igatherv", root, sn, sdt, PMPI_Igatherv(s, sn, sdt, r, rc_, d, rdt, root, comm, req), gc_gather(s, sn, sdt, r, 0, rc_, d, rdt, root, comm, &gb_)) }
int MPI_Iscatter(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, int root, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Iscatter, "iscatter", root, rn, rdt, PMPI_Iscatter(s, sn, sdt, r, rn, rdt, root, comm, req), gc_scatter(s, sn, NULL, NULL, sdt, r, rn, rdt, root, comm, &gb_)) }
int MPI_Iscatterv(const void *s, const int *sc, const int *d, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, int root, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Iscatterv, "iscatterv", root, rn, rdt, PMPI_Iscatterv(s, sc, d, sdt, r, rn, rdt, root, comm, req), gc_scatter(s, 0, sc, d, sdt, r, rn, rdt, root, comm, &gb_)) }
int MPI_Iallgather(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Iallgather, "iallgather", -1, sn, sdt, PMPI_Iallgather(s, sn, sdt, r, rn, rdt, comm, req), gc_gather(s, sn, sdt, r, rn, NULL, NULL, rdt, -1, comm, &gb_)) }
int MPI_Iallgatherv(const void *s, int sn, MPI_Datatype sdt, void *r, const int *rc_, const int *d, MPI_Datatype rdt, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Iallgatherv, "iallgatherv", -1, sn, sdt, PMPI_Iallgatherv(s, sn, sdt, r, rc_, d, rdt, comm, req), gc_gather(s, sn, sdt, r, 0, rc_, d, rdt, -1, comm, &gb_)) }
int MPI_Ialltoall(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Ialltoall, "ialltoall", -1, sn, sdt, PMPI_Ialltoall(s, sn, sdt, r, rn, rdt, comm, req), gc_alltoall(s, sn, NULL, NULL, &sdt, r, rn, NULL, NULL, &rdt, 0, comm, &gb_)) }
int MPI_Ialltoallv(const void *s, const int *sc, const int *sd, MPI_Datatype sdt, void *r, const int *rc_, const int *rd, MPI_Datatype rdt, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Ialltoallv, "ialltoallv", -1, 0, sdt, PMPI_Ialltoallv(s, sc, sd, sdt, r, rc_, rd, rdt, comm, req), gc_alltoall(s, 0, sc, sd, &sdt, r, 0, rc_, rd, &rdt, 0, comm, &gb_)) }
int MPI_Ialltoallw(const void *s, const int *sc, const int *sd, const MPI_Datatype *sdt, void *r, const int *rc_, const int *rd, const MPI_Datatype *rdt, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Ialltoallw, "ialltoallw", -1, 0, MPI_DATATYPE_NULL, PMPI_Ialltoallw(s, sc, sd, sdt, r, rc_, rd, rdt, comm, req), gc_alltoall(s, 0, sc, sd, sdt, r, 0, rc_, rd, rdt, 1, comm, &gb_)) }
int MPI_Ireduce_scatter(const void *s, void *r, const int *rc_, MPI_Datatype dt, MPI_Op op, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Ireduce_scatter, "ireduce_scatter", -1, 0, dt, PMPI_Ireduce_scatter(s, r, rc_, dt, op, comm, req), gc_redscat(s, r, rc_, 0, dt, comm, &gb_)) }
int MPI_Ireduce_scatter_block(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Ireduce_scatter_block, "ireduce_scatter_block", -1, n, dt, PMPI_Ireduce_scatter_block(s, r, n, dt, op, comm, req), gc_redscat(s, r, NULL, n, dt, comm, &gb_)) }
int MPI_Iscan(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Iscan, "iscan", -1, n, dt, PMPI_Iscan(s, r, n, dt, op, comm, req), gc_reduce(s, r, n, dt, -1, 0, comm, &gb_)) }
int MPI_Iexscan(const void *s, void *r, int n, MPI_Datatype dt, MPI_Op op, MPI_Comm comm, MPI_Request *req) { NBL(MPI_Iexscan, "iexscan", -1, n, dt, PMPI_Iexscan(s, r, n, dt, op, comm, req), gc_reduce(s, r, n, dt, -1, 1, comm, &gb_)) }

/* ---------------------------------------------------------- communicators */
#define REG(how, parent, n) do { if (rc == MPI_SUCCESS) comm_register(how, parent, *(n), -1); } while (0)
int MPI_Comm_dup(MPI_Comm c, MPI_Comm *n) { GUARD; int rc = PMPI_Comm_dup(c, n); REG("dup", c, n); return rc; }
int MPI_Comm_split(MPI_Comm c, int color, int key, MPI_Comm *n) { GUARD; int rc = PMPI_Comm_split(c, color, key, n); REG("split", c, n); return rc; }
int MPI_Comm_split_type(MPI_Comm c, int type, int key, MPI_Info info, MPI_Comm *n) { GUARD; int rc = PMPI_Comm_split_type(c, type, key, info, n); REG("split_type", c, n); return rc; }
int MPI_Comm_create(MPI_Comm c, MPI_Group g, MPI_Comm *n) { GUARD; int rc = PMPI_Comm_create(c, g, n); REG("create", c, n); return rc; }
int MPI_Comm_create_group(MPI_Comm c, MPI_Group g, int tag, MPI_Comm *n) { GUARD; int rc = PMPI_Comm_create_group(c, g, tag, n); REG("create_group", c, n); return rc; }
int MPI_Cart_create(MPI_Comm c, int nd, const int *dims, const int *periods, int reorder, MPI_Comm *n) { GUARD; int rc = PMPI_Cart_create(c, nd, dims, periods, reorder, n); REG("cart", c, n); return rc; }
int MPI_Cart_sub(MPI_Comm c, const int *remain, MPI_Comm *n) { GUARD; int rc = PMPI_Cart_sub(c, remain, n); REG("cart_sub", c, n); return rc; }
int MPI_Graph_create(MPI_Comm c, int nn, const int *idx, const int *edges, int reorder, MPI_Comm *n) { GUARD; int rc = PMPI_Graph_create(c, nn, idx, edges, reorder, n); REG("graph", c, n); return rc; }
int MPI_Dist_graph_create(MPI_Comm c, int n_, const int *sources, const int *degrees, const int *dests, const int *weights, MPI_Info info, int reorder, MPI_Comm *n) {
    GUARD; int rc = PMPI_Dist_graph_create(c, n_, sources, degrees, dests, weights, info, reorder, n); REG("dist_graph", c, n); return rc; }
int MPI_Dist_graph_create_adjacent(MPI_Comm c, int indeg, const int *sources, const int *sw, int outdeg, const int *dests, const int *dw, MPI_Info info, int reorder, MPI_Comm *n) {
    GUARD; int rc = PMPI_Dist_graph_create_adjacent(c, indeg, sources, sw, outdeg, dests, dw, info, reorder, n); REG("dist_graph_adjacent", c, n); return rc; }
int MPI_Intercomm_create(MPI_Comm local, int lleader, MPI_Comm peer, int rleader, int tag, MPI_Comm *n) {
    GUARD; int rc = PMPI_Intercomm_create(local, lleader, peer, rleader, tag, n); REG("intercomm", local, n); return rc; }
int MPI_Intercomm_merge(MPI_Comm inter, int high, MPI_Comm *n) { GUARD; int rc = PMPI_Intercomm_merge(inter, high, n); REG("merge", inter, n); return rc; }
int MPI_Comm_dup_with_info(MPI_Comm c, MPI_Info info, MPI_Comm *n) { GUARD; int rc = PMPI_Comm_dup_with_info(c, info, n); REG("dup", c, n); return rc; }

/* ------------------------------------------------------- outside the model
   Communication the analysis does not model: one-sided windows, persistent neighbourhood
   collectives, dynamic processes, generalised requests, MPI-IO and the MPI-4 calls below. Each call writes an
   "unmodelled" record, so that the loader knows the trace is not a complete record of the
   run's communication and the analysis reports observed findings only (the premise of
   theorem T1 in docs/model.md). */
static inline __attribute__((always_inline)) void unmodelled(const char *call) { REC(b, "unmodelled"); rb_printf(&b, ",\"call\":\"%s\"", call); rb_emit(&b); }
#define UNMODELLED(name, call) do { GUARD; unmodelled(name); return call; } while (0)
int MPI_Win_create(void *base, MPI_Aint size, int du, MPI_Info info, MPI_Comm comm, MPI_Win *win) { UNMODELLED("Win_create", PMPI_Win_create(base, size, du, info, comm, win)); }
int MPI_Win_allocate(MPI_Aint size, int du, MPI_Info info, MPI_Comm comm, void *base, MPI_Win *win) { UNMODELLED("Win_allocate", PMPI_Win_allocate(size, du, info, comm, base, win)); }
int MPI_Win_allocate_shared(MPI_Aint size, int du, MPI_Info info, MPI_Comm comm, void *base, MPI_Win *win) { UNMODELLED("Win_allocate_shared", PMPI_Win_allocate_shared(size, du, info, comm, base, win)); }
int MPI_Win_create_dynamic(MPI_Info info, MPI_Comm comm, MPI_Win *win) { UNMODELLED("Win_create_dynamic", PMPI_Win_create_dynamic(info, comm, win)); }
/* Neighbourhood collectives (MPI 4.1 section 8.6): a collective of the communicator whose
   process receives from its in-neighbours only, recorded as a collective with "srcs", the comm
   ranks of those sources (the analysis's shape 'in': each member waits for the issue of its
   sources). The sources are the topology's: a distributed graph's in-edges, a graph's
   neighbours, and a Cartesian grid's two neighbours per dimension (MPI_PROC_NULL left out). The
   persistent forms (MPI-4) stay unmodelled. */
static void nbr_srcs(rec_t *b, MPI_Comm comm) {
    int st = MPI_UNDEFINED, n = 0, *v = NULL;
    PMPI_Topo_test(comm, &st);
    if (st == MPI_DIST_GRAPH) {
        int in = 0, out = 0, w = 0;
        PMPI_Dist_graph_neighbors_count(comm, &in, &out, &w);
        v = malloc(sizeof(int) * (in + out + 1) * 2);
        int *dst = v + in + 1, *sw = dst + out + 1, *dw = sw + in;
        PMPI_Dist_graph_neighbors(comm, in, v, w ? sw : MPI_UNWEIGHTED, out, dst, w ? dw : MPI_UNWEIGHTED);
        n = in;
    } else if (st == MPI_GRAPH) {
        int me = 0;
        PMPI_Comm_rank(comm, &me);
        PMPI_Graph_neighbors_count(comm, me, &n);
        v = malloc(sizeof(int) * (n + 1));
        PMPI_Graph_neighbors(comm, me, n, v);
    } else if (st == MPI_CART) {
        int nd = 0;
        PMPI_Cartdim_get(comm, &nd);
        v = malloc(sizeof(int) * (2 * nd + 1));
        for (int d = 0; d < nd; d++) {
            int a, c;
            PMPI_Cart_shift(comm, d, 1, &a, &c);
            if (a != MPI_PROC_NULL) v[n++] = a;
            if (c != MPI_PROC_NULL) v[n++] = c;
        }
    } else {
        return;   /* no topology (the call fails): no srcs, and the analysis synchronises everyone */
    }
    rb_printf(b, ",\"srcs\":[");
    for (int i = 0; i < n; i++) rb_printf(b, i ? ",%d" : "%d", v[i]);
    rb_printf(b, "]");
    free(v);
}
static inline __attribute__((always_inline)) void nbr_rec(const char *name, MPI_Comm comm, int count, MPI_Datatype dt, int reqid, int begin) {
    REC(b, begin ? "begin" : "coll");
    if (begin) rb_printf(&b, ",\"call\":\"coll\"");
    rb_printf(&b, ",\"name\":\"%s\",\"comm\":%d,\"root\":-1", name, comm_id(comm)); rb_type(&b, count, dt);
    if (reqid >= 0) rb_printf(&b, ",\"req\":%d", reqid);
    if (!begin) nbr_srcs(&b, comm);
    rb_emit(&b);
}
#define NBR(name, count, dt, call) \
    GUARD; nbr_rec(name, comm, count, dt, -1, 1); int rc = call; nbr_rec(name, comm, count, dt, -1, 0); return rc;
#define INBR(name, count, dt, call) \
    GUARD; int rc = call; int id_ = rc == MPI_SUCCESS ? req_add(req, 2, dt, 0, NULL) : -1; nbr_rec(name, comm, count, dt, id_, 0); return rc;
int MPI_Neighbor_allgather(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, MPI_Comm comm) { NBR("neighbor_allgather", sn, sdt, PMPI_Neighbor_allgather(s, sn, sdt, r, rn, rdt, comm)) }
int MPI_Neighbor_allgatherv(const void *s, int sn, MPI_Datatype sdt, void *r, const int rc_[], const int d[], MPI_Datatype rdt, MPI_Comm comm) { NBR("neighbor_allgatherv", sn, sdt, PMPI_Neighbor_allgatherv(s, sn, sdt, r, rc_, d, rdt, comm)) }
int MPI_Neighbor_alltoall(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, MPI_Comm comm) { NBR("neighbor_alltoall", sn, sdt, PMPI_Neighbor_alltoall(s, sn, sdt, r, rn, rdt, comm)) }
int MPI_Neighbor_alltoallv(const void *s, const int sc[], const int sd[], MPI_Datatype sdt, void *r, const int rc_[], const int rd[], MPI_Datatype rdt, MPI_Comm comm) { NBR("neighbor_alltoallv", 0, sdt, PMPI_Neighbor_alltoallv(s, sc, sd, sdt, r, rc_, rd, rdt, comm)) }
int MPI_Neighbor_alltoallw(const void *s, const int sc[], const MPI_Aint sd[], const MPI_Datatype sdt[], void *r, const int rc_[], const MPI_Aint rd[], const MPI_Datatype rdt[], MPI_Comm comm) { NBR("neighbor_alltoallw", 0, MPI_DATATYPE_NULL, PMPI_Neighbor_alltoallw(s, sc, sd, sdt, r, rc_, rd, rdt, comm)) }
int MPI_Ineighbor_allgather(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, MPI_Comm comm, MPI_Request *req) { INBR("ineighbor_allgather", sn, sdt, PMPI_Ineighbor_allgather(s, sn, sdt, r, rn, rdt, comm, req)) }
int MPI_Ineighbor_allgatherv(const void *s, int sn, MPI_Datatype sdt, void *r, const int rc_[], const int d[], MPI_Datatype rdt, MPI_Comm comm, MPI_Request *req) { INBR("ineighbor_allgatherv", sn, sdt, PMPI_Ineighbor_allgatherv(s, sn, sdt, r, rc_, d, rdt, comm, req)) }
int MPI_Ineighbor_alltoall(const void *s, int sn, MPI_Datatype sdt, void *r, int rn, MPI_Datatype rdt, MPI_Comm comm, MPI_Request *req) { INBR("ineighbor_alltoall", sn, sdt, PMPI_Ineighbor_alltoall(s, sn, sdt, r, rn, rdt, comm, req)) }
int MPI_Ineighbor_alltoallv(const void *s, const int sc[], const int sd[], MPI_Datatype sdt, void *r, const int rc_[], const int rd[], MPI_Datatype rdt, MPI_Comm comm, MPI_Request *req) { INBR("ineighbor_alltoallv", 0, sdt, PMPI_Ineighbor_alltoallv(s, sc, sd, sdt, r, rc_, rd, rdt, comm, req)) }
int MPI_Ineighbor_alltoallw(const void *s, const int sc[], const MPI_Aint sd[], const MPI_Datatype sdt[], void *r, const int rc_[], const MPI_Aint rd[], const MPI_Datatype rdt[], MPI_Comm comm, MPI_Request *req) { INBR("ineighbor_alltoallw", 0, MPI_DATATYPE_NULL, PMPI_Ineighbor_alltoallw(s, sc, sd, sdt, r, rc_, rd, rdt, comm, req)) }
int MPI_Comm_spawn(const char *cmd, char *argv[], int maxprocs, MPI_Info info, int root, MPI_Comm comm, MPI_Comm *inter, int errs[]) { UNMODELLED("Comm_spawn", PMPI_Comm_spawn(cmd, argv, maxprocs, info, root, comm, inter, errs)); }
int MPI_Comm_spawn_multiple(int count, char *cmds[], char **argvs[], const int maxprocs[], const MPI_Info infos[], int root, MPI_Comm comm, MPI_Comm *inter, int errs[]) { UNMODELLED("Comm_spawn_multiple", PMPI_Comm_spawn_multiple(count, cmds, argvs, maxprocs, infos, root, comm, inter, errs)); }
int MPI_Comm_connect(const char *port, MPI_Info info, int root, MPI_Comm comm, MPI_Comm *n) { UNMODELLED("Comm_connect", PMPI_Comm_connect(port, info, root, comm, n)); }
int MPI_Comm_accept(const char *port, MPI_Info info, int root, MPI_Comm comm, MPI_Comm *n) { UNMODELLED("Comm_accept", PMPI_Comm_accept(port, info, root, comm, n)); }
int MPI_Comm_join(int fd, MPI_Comm *inter) { UNMODELLED("Comm_join", PMPI_Comm_join(fd, inter)); }
int MPI_Grequest_start(MPI_Grequest_query_function *q, MPI_Grequest_free_function *f, MPI_Grequest_cancel_function *c, void *extra, MPI_Request *req) { UNMODELLED("Grequest_start", PMPI_Grequest_start(q, f, c, extra, req)); }
/* MPI-IO: the collective calls (opening, closing, views, sizes, the _all, ordered and shared
   pointer accesses) synchronise in the implementations and through the file's shared state, and
   the library communicates underneath. Every use of a file starts with MPI_File_open, so a
   program that does any I/O through MPI is marked; the independent reads and writes are not. */
/* With STRETTO_MPIIO=coll the collective calls that every use of a file makes (open, close,
   views, sizes, sync, the blocking _all reads and writes) are collectives of the model instead:
   MPI_File_open writes a comm record "file_open" of a duplicate of its communicator, made for
   the purpose (the file's own context, as the library keeps one), and each later collective on
   the file a coll record on that duplicate, whose name the analysis does not know, so that it
   synchronises every member like a barrier (matching.coll_shape). An implementation may
   synchronise there, and the library's own messages travel on the file's context, which no
   receive of the program accepts. The other file calls stay unmodelled. */
static int g_mpiio = -1;
static int mpiio_coll(void) {
    if (g_mpiio < 0) { const char *e = getenv("STRETTO_MPIIO"); g_mpiio = e && strcmp(e, "coll") == 0; }
    return g_mpiio;
}
typedef struct { MPI_File f; MPI_Comm c; } fileent;
static fileent *g_files = NULL;
static int g_nfiles = 0, g_capfiles = 0;
static MPI_Comm file_comm(MPI_File f, int take) {
    MPI_Comm c = MPI_COMM_NULL;
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < g_nfiles; i++)
        if (g_files[i].f == f) { c = g_files[i].c; if (take) g_files[i] = g_files[--g_nfiles]; break; }
    pthread_mutex_unlock(&g_mu);
    return c;
}
static int comm_release(const char *how, MPI_Comm *c);
#define FILE_COLL(NAME, name, call) \
    if (!mpiio_coll()) { UNMODELLED(NAME, call); } \
    else { GUARD; MPI_Comm fc_ = file_comm(fh, 0); \
        if (fc_ == MPI_COMM_NULL) { unmodelled(NAME); return call; } \
        coll_rec(name, fc_, -1, 0, MPI_DATATYPE_NULL, -1, 1, NULL); int rc = call; \
        coll_rec(name, fc_, -1, 0, MPI_DATATYPE_NULL, -1, 0, NULL); return rc; }
int MPI_File_open(MPI_Comm comm, const char *name, int amode, MPI_Info info, MPI_File *fh) {
    if (!mpiio_coll()) { UNMODELLED("File_open", PMPI_File_open(comm, name, amode, info, fh)); }
    else {
        GUARD;
        int rc = PMPI_File_open(comm, name, amode, info, fh);
        MPI_Comm fc = MPI_COMM_NULL;
        if (rc != MPI_SUCCESS || PMPI_Comm_dup(comm, &fc) != MPI_SUCCESS) { unmodelled("File_open"); return rc; }
        comm_register("file_open", comm, fc, -1);
        pthread_mutex_lock(&g_mu);
        if (g_nfiles == g_capfiles) { g_capfiles = g_capfiles ? 2 * g_capfiles : 16; g_files = xrealloc(g_files, sizeof *g_files * g_capfiles); }
        g_files[g_nfiles++] = (fileent){*fh, fc};
        pthread_mutex_unlock(&g_mu);
        return rc;
    }
}
int MPI_File_close(MPI_File *fh) {
    if (!mpiio_coll()) { UNMODELLED("File_close", PMPI_File_close(fh)); }
    else {
        GUARD;
        MPI_Comm fc = file_comm(*fh, 1);
        if (fc == MPI_COMM_NULL) { unmodelled("File_close"); return PMPI_File_close(fh); }
        coll_rec("file_close", fc, -1, 0, MPI_DATATYPE_NULL, -1, 1, NULL);
        int rc = PMPI_File_close(fh);
        coll_rec("file_close", fc, -1, 0, MPI_DATATYPE_NULL, -1, 0, NULL);
        comm_release("free", &fc);
        PMPI_Comm_free(&fc);
        return rc;
    }
}
int MPI_File_set_view(MPI_File fh, MPI_Offset disp, MPI_Datatype etype, MPI_Datatype ftype, const char *rep, MPI_Info info) { FILE_COLL("File_set_view", "file_set_view", PMPI_File_set_view(fh, disp, etype, ftype, rep, info)) }
int MPI_File_set_size(MPI_File fh, MPI_Offset size) { FILE_COLL("File_set_size", "file_set_size", PMPI_File_set_size(fh, size)) }
int MPI_File_preallocate(MPI_File fh, MPI_Offset size) { FILE_COLL("File_preallocate", "file_preallocate", PMPI_File_preallocate(fh, size)) }
int MPI_File_set_atomicity(MPI_File fh, int flag) { FILE_COLL("File_set_atomicity", "file_set_atomicity", PMPI_File_set_atomicity(fh, flag)) }
int MPI_File_sync(MPI_File fh) { FILE_COLL("File_sync", "file_sync", PMPI_File_sync(fh)) }
int MPI_File_seek_shared(MPI_File fh, MPI_Offset off, int whence) { UNMODELLED("File_seek_shared", PMPI_File_seek_shared(fh, off, whence)); }
int MPI_File_read_all(MPI_File fh, void *buf, int n, MPI_Datatype dt, MPI_Status *st) { FILE_COLL("File_read_all", "file_read_all", PMPI_File_read_all(fh, buf, n, dt, st)) }
int MPI_File_write_all(MPI_File fh, const void *buf, int n, MPI_Datatype dt, MPI_Status *st) { FILE_COLL("File_write_all", "file_write_all", PMPI_File_write_all(fh, buf, n, dt, st)) }
int MPI_File_read_at_all(MPI_File fh, MPI_Offset off, void *buf, int n, MPI_Datatype dt, MPI_Status *st) { FILE_COLL("File_read_at_all", "file_read_at_all", PMPI_File_read_at_all(fh, off, buf, n, dt, st)) }
int MPI_File_write_at_all(MPI_File fh, MPI_Offset off, const void *buf, int n, MPI_Datatype dt, MPI_Status *st) { FILE_COLL("File_write_at_all", "file_write_at_all", PMPI_File_write_at_all(fh, off, buf, n, dt, st)) }
int MPI_File_iread_all(MPI_File fh, void *buf, int n, MPI_Datatype dt, MPI_Request *req) { UNMODELLED("File_iread_all", PMPI_File_iread_all(fh, buf, n, dt, req)); }
int MPI_File_iwrite_all(MPI_File fh, const void *buf, int n, MPI_Datatype dt, MPI_Request *req) { UNMODELLED("File_iwrite_all", PMPI_File_iwrite_all(fh, buf, n, dt, req)); }
int MPI_File_iread_at_all(MPI_File fh, MPI_Offset off, void *buf, int n, MPI_Datatype dt, MPI_Request *req) { UNMODELLED("File_iread_at_all", PMPI_File_iread_at_all(fh, off, buf, n, dt, req)); }
int MPI_File_iwrite_at_all(MPI_File fh, MPI_Offset off, const void *buf, int n, MPI_Datatype dt, MPI_Request *req) { UNMODELLED("File_iwrite_at_all", PMPI_File_iwrite_at_all(fh, off, buf, n, dt, req)); }
int MPI_File_read_all_begin(MPI_File fh, void *buf, int n, MPI_Datatype dt) { UNMODELLED("File_read_all_begin", PMPI_File_read_all_begin(fh, buf, n, dt)); }
int MPI_File_write_all_begin(MPI_File fh, const void *buf, int n, MPI_Datatype dt) { UNMODELLED("File_write_all_begin", PMPI_File_write_all_begin(fh, buf, n, dt)); }
int MPI_File_read_at_all_begin(MPI_File fh, MPI_Offset off, void *buf, int n, MPI_Datatype dt) { UNMODELLED("File_read_at_all_begin", PMPI_File_read_at_all_begin(fh, off, buf, n, dt)); }
int MPI_File_write_at_all_begin(MPI_File fh, MPI_Offset off, const void *buf, int n, MPI_Datatype dt) { UNMODELLED("File_write_at_all_begin", PMPI_File_write_at_all_begin(fh, off, buf, n, dt)); }
int MPI_File_read_ordered(MPI_File fh, void *buf, int n, MPI_Datatype dt, MPI_Status *st) { UNMODELLED("File_read_ordered", PMPI_File_read_ordered(fh, buf, n, dt, st)); }
int MPI_File_write_ordered(MPI_File fh, const void *buf, int n, MPI_Datatype dt, MPI_Status *st) { UNMODELLED("File_write_ordered", PMPI_File_write_ordered(fh, buf, n, dt, st)); }
int MPI_File_read_ordered_begin(MPI_File fh, void *buf, int n, MPI_Datatype dt) { UNMODELLED("File_read_ordered_begin", PMPI_File_read_ordered_begin(fh, buf, n, dt)); }
int MPI_File_write_ordered_begin(MPI_File fh, const void *buf, int n, MPI_Datatype dt) { UNMODELLED("File_write_ordered_begin", PMPI_File_write_ordered_begin(fh, buf, n, dt)); }
int MPI_File_read_shared(MPI_File fh, void *buf, int n, MPI_Datatype dt, MPI_Status *st) { UNMODELLED("File_read_shared", PMPI_File_read_shared(fh, buf, n, dt, st)); }
int MPI_File_write_shared(MPI_File fh, const void *buf, int n, MPI_Datatype dt, MPI_Status *st) { UNMODELLED("File_write_shared", PMPI_File_write_shared(fh, buf, n, dt, st)); }
/* One-sided communication and synchronisation drive the library's progress, which may
   complete a pending receive into a guarded buffer: no record, only the guard's bracket. */
#define BRACKET(call) do { GUARD; return call; } while (0)
int MPI_Put(const void *o, int on, MPI_Datatype odt, int t, MPI_Aint td, int tn, MPI_Datatype tdt, MPI_Win w) { BRACKET(PMPI_Put(o, on, odt, t, td, tn, tdt, w)); }
int MPI_Get(void *o, int on, MPI_Datatype odt, int t, MPI_Aint td, int tn, MPI_Datatype tdt, MPI_Win w) { BRACKET(PMPI_Get(o, on, odt, t, td, tn, tdt, w)); }
int MPI_Accumulate(const void *o, int on, MPI_Datatype odt, int t, MPI_Aint td, int tn, MPI_Datatype tdt, MPI_Op op, MPI_Win w) { BRACKET(PMPI_Accumulate(o, on, odt, t, td, tn, tdt, op, w)); }
int MPI_Get_accumulate(const void *o, int on, MPI_Datatype odt, void *r, int rn, MPI_Datatype rdt, int t, MPI_Aint td, int tn, MPI_Datatype tdt, MPI_Op op, MPI_Win w) { BRACKET(PMPI_Get_accumulate(o, on, odt, r, rn, rdt, t, td, tn, tdt, op, w)); }
int MPI_Fetch_and_op(const void *o, void *r, MPI_Datatype dt, int t, MPI_Aint td, MPI_Op op, MPI_Win w) { BRACKET(PMPI_Fetch_and_op(o, r, dt, t, td, op, w)); }
int MPI_Compare_and_swap(const void *o, const void *c, void *r, MPI_Datatype dt, int t, MPI_Aint td, MPI_Win w) { BRACKET(PMPI_Compare_and_swap(o, c, r, dt, t, td, w)); }
int MPI_Rput(const void *o, int on, MPI_Datatype odt, int t, MPI_Aint td, int tn, MPI_Datatype tdt, MPI_Win w, MPI_Request *q) { BRACKET(PMPI_Rput(o, on, odt, t, td, tn, tdt, w, q)); }
int MPI_Rget(void *o, int on, MPI_Datatype odt, int t, MPI_Aint td, int tn, MPI_Datatype tdt, MPI_Win w, MPI_Request *q) { BRACKET(PMPI_Rget(o, on, odt, t, td, tn, tdt, w, q)); }
int MPI_Raccumulate(const void *o, int on, MPI_Datatype odt, int t, MPI_Aint td, int tn, MPI_Datatype tdt, MPI_Op op, MPI_Win w, MPI_Request *q) { BRACKET(PMPI_Raccumulate(o, on, odt, t, td, tn, tdt, op, w, q)); }
int MPI_Rget_accumulate(const void *o, int on, MPI_Datatype odt, void *r, int rn, MPI_Datatype rdt, int t, MPI_Aint td, int tn, MPI_Datatype tdt, MPI_Op op, MPI_Win w, MPI_Request *q) { BRACKET(PMPI_Rget_accumulate(o, on, odt, r, rn, rdt, t, td, tn, tdt, op, w, q)); }
int MPI_Win_fence(int a, MPI_Win w) { BRACKET(PMPI_Win_fence(a, w)); }
int MPI_Win_lock(int lt, int r, int a, MPI_Win w) { BRACKET(PMPI_Win_lock(lt, r, a, w)); }
int MPI_Win_unlock(int r, MPI_Win w) { BRACKET(PMPI_Win_unlock(r, w)); }
int MPI_Win_lock_all(int a, MPI_Win w) { BRACKET(PMPI_Win_lock_all(a, w)); }
int MPI_Win_unlock_all(MPI_Win w) { BRACKET(PMPI_Win_unlock_all(w)); }
int MPI_Win_flush(int r, MPI_Win w) { BRACKET(PMPI_Win_flush(r, w)); }
int MPI_Win_flush_all(MPI_Win w) { BRACKET(PMPI_Win_flush_all(w)); }
int MPI_Win_flush_local(int r, MPI_Win w) { BRACKET(PMPI_Win_flush_local(r, w)); }
int MPI_Win_flush_local_all(MPI_Win w) { BRACKET(PMPI_Win_flush_local_all(w)); }
int MPI_Win_sync(MPI_Win w) { BRACKET(PMPI_Win_sync(w)); }
int MPI_Win_post(MPI_Group g, int a, MPI_Win w) { BRACKET(PMPI_Win_post(g, a, w)); }
int MPI_Win_start(MPI_Group g, int a, MPI_Win w) { BRACKET(PMPI_Win_start(g, a, w)); }
int MPI_Win_complete(MPI_Win w) { BRACKET(PMPI_Win_complete(w)); }
int MPI_Win_wait(MPI_Win w) { BRACKET(PMPI_Win_wait(w)); }
int MPI_Win_test(MPI_Win w, int *flag) { BRACKET(PMPI_Win_test(w, flag)); }
int MPI_Win_free(MPI_Win *w) { BRACKET(PMPI_Win_free(w)); }
#ifdef STRETTO_MPI4
int MPI_Isendrecv(const void *sb, int sn, MPI_Datatype sdt, int dst, int stag, void *rb, int rn, MPI_Datatype rdt, int src, int rtag, MPI_Comm comm, MPI_Request *req) { UNMODELLED("Isendrecv", PMPI_Isendrecv(sb, sn, sdt, dst, stag, rb, rn, rdt, src, rtag, comm, req)); }
int MPI_Isendrecv_replace(void *buf, int n, MPI_Datatype dt, int dst, int stag, int src, int rtag, MPI_Comm comm, MPI_Request *req) { UNMODELLED("Isendrecv_replace", PMPI_Isendrecv_replace(buf, n, dt, dst, stag, src, rtag, comm, req)); }
int MPI_Psend_init(const void *buf, int parts, MPI_Count n, MPI_Datatype dt, int dst, int tag, MPI_Comm comm, MPI_Info info, MPI_Request *req) {
    GUARD; unmodelled("Psend_init");
    int rc = PMPI_Psend_init(buf, parts, n, dt, dst, tag, comm, info, req);
    if (rc == MPI_SUCCESS && g_guard && dst != MPI_PROC_NULL) { req_add(req, 4, dt, 1, NULL); part_add(*req, buf, parts, n, dt, 0); }
    return rc;
}
int MPI_Precv_init(void *buf, int parts, MPI_Count n, MPI_Datatype dt, int src, int tag, MPI_Comm comm, MPI_Info info, MPI_Request *req) {
    GUARD; unmodelled("Precv_init");
    int rc = PMPI_Precv_init(buf, parts, n, dt, src, tag, comm, info, req);
    if (rc == MPI_SUCCESS && g_guard && src != MPI_PROC_NULL) { req_add(req, 4, dt, 1, NULL); part_add(*req, buf, parts, n, dt, 1); }
    return rc;
}
/* partitions [lo, hi) of a partitioned send (or those in list) become MPI's */
static void pready(int lo, int hi, const int *list, MPI_Request req, void *ra) {
    partent p; int id = req_id(req, NULL);
    if (!g_guard || id < 0 || !part_find(req, &p) || p.recv) return;
    for (int k = lo; k < hi; k++) {
        int i = list ? list[k] : k;
        if (i < 0 || i >= p.parts) continue;
        gbuf gb = part_buf(&p, i);
        guard_buffers(id, "MPI_Pready", &gb, 1, ra);
    }
}
int MPI_Pready(int i, MPI_Request req) { GUARD; int rc = PMPI_Pready(i, req); if (rc == MPI_SUCCESS) pready(i, i + 1, NULL, req, _g.ra); return rc; }
int MPI_Pready_range(int lo, int hi, MPI_Request req) { GUARD; int rc = PMPI_Pready_range(lo, hi, req); if (rc == MPI_SUCCESS) pready(lo, hi + 1, NULL, req, _g.ra); return rc; }
int MPI_Pready_list(int n, const int list[], MPI_Request req) { GUARD; int rc = PMPI_Pready_list(n, list, req); if (rc == MPI_SUCCESS) pready(0, n, list, req, _g.ra); return rc; }
int MPI_Parrived(MPI_Request req, int i, int *flag) {
    GUARD; partent p;
    int rc = PMPI_Parrived(req, i, flag);
    if (rc == MPI_SUCCESS && *flag && g_guard && part_find(req, &p) && p.recv && i >= 0 && i < p.parts)
        guard_release(req_id(req, NULL), (uintptr_t)part_buf(&p, i).buf);
    return rc;
}
int MPI_Comm_create_from_group(MPI_Group g, const char *stag, MPI_Info info, MPI_Errhandler eh, MPI_Comm *n) { UNMODELLED("Comm_create_from_group", PMPI_Comm_create_from_group(g, stag, info, eh, n)); }
int MPI_Intercomm_create_from_groups(MPI_Group lg, int ll, MPI_Group rg, int rl, const char *stag, MPI_Info info, MPI_Errhandler eh, MPI_Comm *n) {
    UNMODELLED("Intercomm_create_from_groups", PMPI_Intercomm_create_from_groups(lg, ll, rg, rl, stag, info, eh, n)); }
/* The sessions model: a program that never calls MPI_Init opens no trace (open_trace runs from
   MPI_Init), which the analysis reports as no rank file; one that calls both gets a record. */
int MPI_Session_init(MPI_Info info, MPI_Errhandler eh, MPI_Session *s) {
#ifndef STRETTO_PIN_ONLY
    if (!g_out) fprintf(stderr, "stretto tracer: MPI_Session_init: a process that uses MPI sessions without MPI_Init is not traced\n");
#endif
    UNMODELLED("Session_init", PMPI_Session_init(info, eh, s));
}
#endif
#ifdef STRETTO_LARGE_COUNT
int MPI_Send_c(const void *b, MPI_Count n, MPI_Datatype dt, int dst, int tag, MPI_Comm comm) { UNMODELLED("Send_c", PMPI_Send_c(b, n, dt, dst, tag, comm)); }
int MPI_Ssend_c(const void *b, MPI_Count n, MPI_Datatype dt, int dst, int tag, MPI_Comm comm) { UNMODELLED("Ssend_c", PMPI_Ssend_c(b, n, dt, dst, tag, comm)); }
int MPI_Bsend_c(const void *b, MPI_Count n, MPI_Datatype dt, int dst, int tag, MPI_Comm comm) { UNMODELLED("Bsend_c", PMPI_Bsend_c(b, n, dt, dst, tag, comm)); }
int MPI_Rsend_c(const void *b, MPI_Count n, MPI_Datatype dt, int dst, int tag, MPI_Comm comm) { UNMODELLED("Rsend_c", PMPI_Rsend_c(b, n, dt, dst, tag, comm)); }
int MPI_Isend_c(const void *b, MPI_Count n, MPI_Datatype dt, int dst, int tag, MPI_Comm comm, MPI_Request *req) { UNMODELLED("Isend_c", PMPI_Isend_c(b, n, dt, dst, tag, comm, req)); }
int MPI_Issend_c(const void *b, MPI_Count n, MPI_Datatype dt, int dst, int tag, MPI_Comm comm, MPI_Request *req) { UNMODELLED("Issend_c", PMPI_Issend_c(b, n, dt, dst, tag, comm, req)); }
int MPI_Ibsend_c(const void *b, MPI_Count n, MPI_Datatype dt, int dst, int tag, MPI_Comm comm, MPI_Request *req) { UNMODELLED("Ibsend_c", PMPI_Ibsend_c(b, n, dt, dst, tag, comm, req)); }
int MPI_Irsend_c(const void *b, MPI_Count n, MPI_Datatype dt, int dst, int tag, MPI_Comm comm, MPI_Request *req) { UNMODELLED("Irsend_c", PMPI_Irsend_c(b, n, dt, dst, tag, comm, req)); }
int MPI_Recv_c(void *b, MPI_Count n, MPI_Datatype dt, int src, int tag, MPI_Comm comm, MPI_Status *st) { UNMODELLED("Recv_c", PMPI_Recv_c(b, n, dt, src, tag, comm, st)); }
int MPI_Irecv_c(void *b, MPI_Count n, MPI_Datatype dt, int src, int tag, MPI_Comm comm, MPI_Request *req) { UNMODELLED("Irecv_c", PMPI_Irecv_c(b, n, dt, src, tag, comm, req)); }
int MPI_Sendrecv_c(const void *sb, MPI_Count sn, MPI_Datatype sdt, int dst, int stag, void *rb, MPI_Count rn, MPI_Datatype rdt, int src, int rtag, MPI_Comm comm, MPI_Status *st) { UNMODELLED("Sendrecv_c", PMPI_Sendrecv_c(sb, sn, sdt, dst, stag, rb, rn, rdt, src, rtag, comm, st)); }
/* The other large-count calls that communicate, generated from the prototypes of MPICH 4.2.0:
   collectives (blocking, nonblocking, persistent), neighbourhood collectives, persistent
   point-to-point, the receive of a probed message, Sendrecv_replace, Isendrecv, windows. */
int MPI_Allgather_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm) { UNMODELLED("Allgather_c", PMPI_Allgather_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm)); }
int MPI_Allgather_init_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Allgather_init_c", PMPI_Allgather_init_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm, info, request)); }
int MPI_Allgatherv_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint displs[], MPI_Datatype recvtype, MPI_Comm comm) { UNMODELLED("Allgatherv_c", PMPI_Allgatherv_c(sendbuf, sendcount, sendtype, recvbuf, recvcounts, displs, recvtype, comm)); }
int MPI_Allgatherv_init_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint displs[], MPI_Datatype recvtype, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Allgatherv_init_c", PMPI_Allgatherv_init_c(sendbuf, sendcount, sendtype, recvbuf, recvcounts, displs, recvtype, comm, info, request)); }
int MPI_Allreduce_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm) { UNMODELLED("Allreduce_c", PMPI_Allreduce_c(sendbuf, recvbuf, count, datatype, op, comm)); }
int MPI_Allreduce_init_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Allreduce_init_c", PMPI_Allreduce_init_c(sendbuf, recvbuf, count, datatype, op, comm, info, request)); }
int MPI_Alltoall_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm) { UNMODELLED("Alltoall_c", PMPI_Alltoall_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm)); }
int MPI_Alltoall_init_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Alltoall_init_c", PMPI_Alltoall_init_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm, info, request)); }
int MPI_Alltoallv_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], MPI_Datatype recvtype, MPI_Comm comm) { UNMODELLED("Alltoallv_c", PMPI_Alltoallv_c(sendbuf, sendcounts, sdispls, sendtype, recvbuf, recvcounts, rdispls, recvtype, comm)); }
int MPI_Alltoallv_init_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], MPI_Datatype recvtype, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Alltoallv_init_c", PMPI_Alltoallv_init_c(sendbuf, sendcounts, sdispls, sendtype, recvbuf, recvcounts, rdispls, recvtype, comm, info, request)); }
int MPI_Alltoallw_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], const MPI_Datatype sendtypes[], void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], const MPI_Datatype recvtypes[], MPI_Comm comm) { UNMODELLED("Alltoallw_c", PMPI_Alltoallw_c(sendbuf, sendcounts, sdispls, sendtypes, recvbuf, recvcounts, rdispls, recvtypes, comm)); }
int MPI_Alltoallw_init_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], const MPI_Datatype sendtypes[], void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], const MPI_Datatype recvtypes[], MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Alltoallw_init_c", PMPI_Alltoallw_init_c(sendbuf, sendcounts, sdispls, sendtypes, recvbuf, recvcounts, rdispls, recvtypes, comm, info, request)); }
int MPI_Bcast_c(void *buffer, MPI_Count count, MPI_Datatype datatype, int root, MPI_Comm comm) { UNMODELLED("Bcast_c", PMPI_Bcast_c(buffer, count, datatype, root, comm)); }
int MPI_Bcast_init_c(void *buffer, MPI_Count count, MPI_Datatype datatype, int root, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Bcast_init_c", PMPI_Bcast_init_c(buffer, count, datatype, root, comm, info, request)); }
int MPI_Exscan_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm) { UNMODELLED("Exscan_c", PMPI_Exscan_c(sendbuf, recvbuf, count, datatype, op, comm)); }
int MPI_Exscan_init_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Exscan_init_c", PMPI_Exscan_init_c(sendbuf, recvbuf, count, datatype, op, comm, info, request)); }
int MPI_Gather_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int root, MPI_Comm comm) { UNMODELLED("Gather_c", PMPI_Gather_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, root, comm)); }
int MPI_Gather_init_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int root, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Gather_init_c", PMPI_Gather_init_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, root, comm, info, request)); }
int MPI_Gatherv_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint displs[], MPI_Datatype recvtype, int root, MPI_Comm comm) { UNMODELLED("Gatherv_c", PMPI_Gatherv_c(sendbuf, sendcount, sendtype, recvbuf, recvcounts, displs, recvtype, root, comm)); }
int MPI_Gatherv_init_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint displs[], MPI_Datatype recvtype, int root, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Gatherv_init_c", PMPI_Gatherv_init_c(sendbuf, sendcount, sendtype, recvbuf, recvcounts, displs, recvtype, root, comm, info, request)); }
int MPI_Iallgather_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Iallgather_c", PMPI_Iallgather_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm, request)); }
int MPI_Iallgatherv_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint displs[], MPI_Datatype recvtype, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Iallgatherv_c", PMPI_Iallgatherv_c(sendbuf, sendcount, sendtype, recvbuf, recvcounts, displs, recvtype, comm, request)); }
int MPI_Iallreduce_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Iallreduce_c", PMPI_Iallreduce_c(sendbuf, recvbuf, count, datatype, op, comm, request)); }
int MPI_Ialltoall_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ialltoall_c", PMPI_Ialltoall_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm, request)); }
int MPI_Ialltoallv_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], MPI_Datatype recvtype, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ialltoallv_c", PMPI_Ialltoallv_c(sendbuf, sendcounts, sdispls, sendtype, recvbuf, recvcounts, rdispls, recvtype, comm, request)); }
int MPI_Ialltoallw_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], const MPI_Datatype sendtypes[], void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], const MPI_Datatype recvtypes[], MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ialltoallw_c", PMPI_Ialltoallw_c(sendbuf, sendcounts, sdispls, sendtypes, recvbuf, recvcounts, rdispls, recvtypes, comm, request)); }
int MPI_Ibcast_c(void *buffer, MPI_Count count, MPI_Datatype datatype, int root, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ibcast_c", PMPI_Ibcast_c(buffer, count, datatype, root, comm, request)); }
int MPI_Iexscan_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Iexscan_c", PMPI_Iexscan_c(sendbuf, recvbuf, count, datatype, op, comm, request)); }
int MPI_Igather_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int root, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Igather_c", PMPI_Igather_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, root, comm, request)); }
int MPI_Igatherv_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint displs[], MPI_Datatype recvtype, int root, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Igatherv_c", PMPI_Igatherv_c(sendbuf, sendcount, sendtype, recvbuf, recvcounts, displs, recvtype, root, comm, request)); }
int MPI_Ireduce_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, int root, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ireduce_c", PMPI_Ireduce_c(sendbuf, recvbuf, count, datatype, op, root, comm, request)); }
int MPI_Ireduce_scatter_c(const void *sendbuf, void *recvbuf, const MPI_Count recvcounts[], MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ireduce_scatter_c", PMPI_Ireduce_scatter_c(sendbuf, recvbuf, recvcounts, datatype, op, comm, request)); }
int MPI_Ireduce_scatter_block_c(const void *sendbuf, void *recvbuf, MPI_Count recvcount, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ireduce_scatter_block_c", PMPI_Ireduce_scatter_block_c(sendbuf, recvbuf, recvcount, datatype, op, comm, request)); }
int MPI_Iscan_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Iscan_c", PMPI_Iscan_c(sendbuf, recvbuf, count, datatype, op, comm, request)); }
int MPI_Iscatter_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int root, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Iscatter_c", PMPI_Iscatter_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, root, comm, request)); }
int MPI_Iscatterv_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint displs[], MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int root, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Iscatterv_c", PMPI_Iscatterv_c(sendbuf, sendcounts, displs, sendtype, recvbuf, recvcount, recvtype, root, comm, request)); }
int MPI_Ineighbor_allgather_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ineighbor_allgather_c", PMPI_Ineighbor_allgather_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm, request)); }
int MPI_Ineighbor_allgatherv_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint displs[], MPI_Datatype recvtype, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ineighbor_allgatherv_c", PMPI_Ineighbor_allgatherv_c(sendbuf, sendcount, sendtype, recvbuf, recvcounts, displs, recvtype, comm, request)); }
int MPI_Ineighbor_alltoall_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ineighbor_alltoall_c", PMPI_Ineighbor_alltoall_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm, request)); }
int MPI_Ineighbor_alltoallv_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], MPI_Datatype recvtype, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ineighbor_alltoallv_c", PMPI_Ineighbor_alltoallv_c(sendbuf, sendcounts, sdispls, sendtype, recvbuf, recvcounts, rdispls, recvtype, comm, request)); }
int MPI_Ineighbor_alltoallw_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], const MPI_Datatype sendtypes[], void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], const MPI_Datatype recvtypes[], MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ineighbor_alltoallw_c", PMPI_Ineighbor_alltoallw_c(sendbuf, sendcounts, sdispls, sendtypes, recvbuf, recvcounts, rdispls, recvtypes, comm, request)); }
int MPI_Neighbor_allgather_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm) { UNMODELLED("Neighbor_allgather_c", PMPI_Neighbor_allgather_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm)); }
int MPI_Neighbor_allgather_init_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Neighbor_allgather_init_c", PMPI_Neighbor_allgather_init_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm, info, request)); }
int MPI_Neighbor_allgatherv_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint displs[], MPI_Datatype recvtype, MPI_Comm comm) { UNMODELLED("Neighbor_allgatherv_c", PMPI_Neighbor_allgatherv_c(sendbuf, sendcount, sendtype, recvbuf, recvcounts, displs, recvtype, comm)); }
int MPI_Neighbor_allgatherv_init_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint displs[], MPI_Datatype recvtype, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Neighbor_allgatherv_init_c", PMPI_Neighbor_allgatherv_init_c(sendbuf, sendcount, sendtype, recvbuf, recvcounts, displs, recvtype, comm, info, request)); }
int MPI_Neighbor_alltoall_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm) { UNMODELLED("Neighbor_alltoall_c", PMPI_Neighbor_alltoall_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm)); }
int MPI_Neighbor_alltoall_init_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Neighbor_alltoall_init_c", PMPI_Neighbor_alltoall_init_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, comm, info, request)); }
int MPI_Neighbor_alltoallv_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], MPI_Datatype recvtype, MPI_Comm comm) { UNMODELLED("Neighbor_alltoallv_c", PMPI_Neighbor_alltoallv_c(sendbuf, sendcounts, sdispls, sendtype, recvbuf, recvcounts, rdispls, recvtype, comm)); }
int MPI_Neighbor_alltoallv_init_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], MPI_Datatype sendtype, void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], MPI_Datatype recvtype, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Neighbor_alltoallv_init_c", PMPI_Neighbor_alltoallv_init_c(sendbuf, sendcounts, sdispls, sendtype, recvbuf, recvcounts, rdispls, recvtype, comm, info, request)); }
int MPI_Neighbor_alltoallw_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], const MPI_Datatype sendtypes[], void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], const MPI_Datatype recvtypes[], MPI_Comm comm) { UNMODELLED("Neighbor_alltoallw_c", PMPI_Neighbor_alltoallw_c(sendbuf, sendcounts, sdispls, sendtypes, recvbuf, recvcounts, rdispls, recvtypes, comm)); }
int MPI_Neighbor_alltoallw_init_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint sdispls[], const MPI_Datatype sendtypes[], void *recvbuf, const MPI_Count recvcounts[], const MPI_Aint rdispls[], const MPI_Datatype recvtypes[], MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Neighbor_alltoallw_init_c", PMPI_Neighbor_alltoallw_init_c(sendbuf, sendcounts, sdispls, sendtypes, recvbuf, recvcounts, rdispls, recvtypes, comm, info, request)); }
int MPI_Reduce_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, int root, MPI_Comm comm) { UNMODELLED("Reduce_c", PMPI_Reduce_c(sendbuf, recvbuf, count, datatype, op, root, comm)); }
int MPI_Reduce_init_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, int root, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Reduce_init_c", PMPI_Reduce_init_c(sendbuf, recvbuf, count, datatype, op, root, comm, info, request)); }
int MPI_Reduce_scatter_c(const void *sendbuf, void *recvbuf, const MPI_Count recvcounts[], MPI_Datatype datatype, MPI_Op op, MPI_Comm comm) { UNMODELLED("Reduce_scatter_c", PMPI_Reduce_scatter_c(sendbuf, recvbuf, recvcounts, datatype, op, comm)); }
int MPI_Reduce_scatter_block_c(const void *sendbuf, void *recvbuf, MPI_Count recvcount, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm) { UNMODELLED("Reduce_scatter_block_c", PMPI_Reduce_scatter_block_c(sendbuf, recvbuf, recvcount, datatype, op, comm)); }
int MPI_Reduce_scatter_block_init_c(const void *sendbuf, void *recvbuf, MPI_Count recvcount, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Reduce_scatter_block_init_c", PMPI_Reduce_scatter_block_init_c(sendbuf, recvbuf, recvcount, datatype, op, comm, info, request)); }
int MPI_Reduce_scatter_init_c(const void *sendbuf, void *recvbuf, const MPI_Count recvcounts[], MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Reduce_scatter_init_c", PMPI_Reduce_scatter_init_c(sendbuf, recvbuf, recvcounts, datatype, op, comm, info, request)); }
int MPI_Scan_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm) { UNMODELLED("Scan_c", PMPI_Scan_c(sendbuf, recvbuf, count, datatype, op, comm)); }
int MPI_Scan_init_c(const void *sendbuf, void *recvbuf, MPI_Count count, MPI_Datatype datatype, MPI_Op op, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Scan_init_c", PMPI_Scan_init_c(sendbuf, recvbuf, count, datatype, op, comm, info, request)); }
int MPI_Scatter_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int root, MPI_Comm comm) { UNMODELLED("Scatter_c", PMPI_Scatter_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, root, comm)); }
int MPI_Scatter_init_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int root, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Scatter_init_c", PMPI_Scatter_init_c(sendbuf, sendcount, sendtype, recvbuf, recvcount, recvtype, root, comm, info, request)); }
int MPI_Scatterv_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint displs[], MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int root, MPI_Comm comm) { UNMODELLED("Scatterv_c", PMPI_Scatterv_c(sendbuf, sendcounts, displs, sendtype, recvbuf, recvcount, recvtype, root, comm)); }
int MPI_Scatterv_init_c(const void *sendbuf, const MPI_Count sendcounts[], const MPI_Aint displs[], MPI_Datatype sendtype, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int root, MPI_Comm comm, MPI_Info info, MPI_Request *request) { UNMODELLED("Scatterv_init_c", PMPI_Scatterv_init_c(sendbuf, sendcounts, displs, sendtype, recvbuf, recvcount, recvtype, root, comm, info, request)); }
int MPI_Bsend_init_c(const void *buf, MPI_Count count, MPI_Datatype datatype, int dest, int tag, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Bsend_init_c", PMPI_Bsend_init_c(buf, count, datatype, dest, tag, comm, request)); }
int MPI_Imrecv_c(void *buf, MPI_Count count, MPI_Datatype datatype, MPI_Message *message, MPI_Request *request) { UNMODELLED("Imrecv_c", PMPI_Imrecv_c(buf, count, datatype, message, request)); }
int MPI_Isendrecv_c(const void *sendbuf, MPI_Count sendcount, MPI_Datatype sendtype, int dest, int sendtag, void *recvbuf, MPI_Count recvcount, MPI_Datatype recvtype, int source, int recvtag, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Isendrecv_c", PMPI_Isendrecv_c(sendbuf, sendcount, sendtype, dest, sendtag, recvbuf, recvcount, recvtype, source, recvtag, comm, request)); }
int MPI_Isendrecv_replace_c(void *buf, MPI_Count count, MPI_Datatype datatype, int dest, int sendtag, int source, int recvtag, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Isendrecv_replace_c", PMPI_Isendrecv_replace_c(buf, count, datatype, dest, sendtag, source, recvtag, comm, request)); }
int MPI_Mrecv_c(void *buf, MPI_Count count, MPI_Datatype datatype, MPI_Message *message, MPI_Status *status) { UNMODELLED("Mrecv_c", PMPI_Mrecv_c(buf, count, datatype, message, status)); }
int MPI_Recv_init_c(void *buf, MPI_Count count, MPI_Datatype datatype, int source, int tag, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Recv_init_c", PMPI_Recv_init_c(buf, count, datatype, source, tag, comm, request)); }
int MPI_Rsend_init_c(const void *buf, MPI_Count count, MPI_Datatype datatype, int dest, int tag, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Rsend_init_c", PMPI_Rsend_init_c(buf, count, datatype, dest, tag, comm, request)); }
int MPI_Send_init_c(const void *buf, MPI_Count count, MPI_Datatype datatype, int dest, int tag, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Send_init_c", PMPI_Send_init_c(buf, count, datatype, dest, tag, comm, request)); }
int MPI_Sendrecv_replace_c(void *buf, MPI_Count count, MPI_Datatype datatype, int dest, int sendtag, int source, int recvtag, MPI_Comm comm, MPI_Status *status) { UNMODELLED("Sendrecv_replace_c", PMPI_Sendrecv_replace_c(buf, count, datatype, dest, sendtag, source, recvtag, comm, status)); }
int MPI_Ssend_init_c(const void *buf, MPI_Count count, MPI_Datatype datatype, int dest, int tag, MPI_Comm comm, MPI_Request *request) { UNMODELLED("Ssend_init_c", PMPI_Ssend_init_c(buf, count, datatype, dest, tag, comm, request)); }
int MPI_Win_allocate_c(MPI_Aint size, MPI_Aint disp_unit, MPI_Info info, MPI_Comm comm, void *baseptr, MPI_Win *win) { UNMODELLED("Win_allocate_c", PMPI_Win_allocate_c(size, disp_unit, info, comm, baseptr, win)); }
int MPI_Win_allocate_shared_c(MPI_Aint size, MPI_Aint disp_unit, MPI_Info info, MPI_Comm comm, void *baseptr, MPI_Win *win) { UNMODELLED("Win_allocate_shared_c", PMPI_Win_allocate_shared_c(size, disp_unit, info, comm, baseptr, win)); }
int MPI_Win_create_c(void *base, MPI_Aint size, MPI_Aint disp_unit, MPI_Info info, MPI_Comm comm, MPI_Win *win) { UNMODELLED("Win_create_c", PMPI_Win_create_c(base, size, disp_unit, info, comm, win)); }
#endif
/* MPI_Comm_idup: a nonblocking collective over the parent, recorded at the call as a comm
   record with id -1 and its request; the new communicator is valid once the request completes
   and is registered then (done_entry), under the name "idup", with the same request. */
typedef struct { MPI_Request req; MPI_Comm parent; MPI_Comm *out; } idupent;
static idupent *g_idups = NULL; static int g_nidups = 0, g_capidups = 0;
static int idup_start(MPI_Comm c, MPI_Comm *n, MPI_Request *req) {
    int id = req_add(req, 3, MPI_DATATYPE_NULL, 0, NULL);
    pthread_mutex_lock(&g_mu);
    if (g_nidups == g_capidups) { g_capidups = g_capidups ? g_capidups * 2 : 4; g_idups = xrealloc(g_idups, sizeof *g_idups * g_capidups); }
    g_idups[g_nidups++] = (idupent){*req, c, n};
    pthread_mutex_unlock(&g_mu);
    return id;
}
int MPI_Comm_idup(MPI_Comm c, MPI_Comm *n, MPI_Request *req) {
    GUARD;
    int rc = PMPI_Comm_idup(c, n, req);
    if (rc != MPI_SUCCESS) return rc;
    int id = idup_start(c, n, req);
    REC(b, "comm"); rb_printf(&b, ",\"name\":\"idup\",\"parent\":%d,\"id\":-1,\"req\":%d", comm_id(c), id); rb_emit(&b);
    return rc;
}
#ifdef STRETTO_MPI4
int MPI_Comm_idup_with_info(MPI_Comm c, MPI_Info info, MPI_Comm *n, MPI_Request *req) {
    GUARD;
    int rc = PMPI_Comm_idup_with_info(c, info, n, req);
    if (rc != MPI_SUCCESS) return rc;
    int id = idup_start(c, n, req);
    REC(b, "comm"); rb_printf(&b, ",\"name\":\"idup\",\"parent\":%d,\"id\":-1,\"req\":%d", comm_id(c), id); rb_emit(&b);
    return rc;
}
#endif
static void idup_complete(MPI_Request before, int req) {
    MPI_Comm parent, *out = NULL;
    pthread_mutex_lock(&g_mu);
    for (int i = 0; i < g_nidups; i++) if (g_idups[i].req == before) { parent = g_idups[i].parent; out = g_idups[i].out; g_idups[i] = g_idups[--g_nidups]; break; }
    pthread_mutex_unlock(&g_mu);
    if (out) comm_register("idup", parent, *out, req);
}
static int comm_release(const char *how, MPI_Comm *c) {
    int id = comm_id(*c);
    REC(b, "comm"); rb_printf(&b, ",\"name\":\"%s\",\"parent\":-1,\"id\":%d", how, id); rb_emit(&b);
    pthread_mutex_lock(&g_mu); comm_forget(*c); pthread_mutex_unlock(&g_mu);
    return id;
}
int MPI_Comm_free(MPI_Comm *c) { GUARD; comm_release("free", c); return PMPI_Comm_free(c); }
int MPI_Comm_disconnect(MPI_Comm *c) { GUARD; comm_release("free", c); return PMPI_Comm_disconnect(c); }

/* ------------------------------------------------------------- buffering */
int MPI_Buffer_attach(void *buf, int size) { GUARD; REC(b, "bufattach"); rb_printf(&b, ",\"size\":%d", size); rb_emit(&b); return PMPI_Buffer_attach(buf, size); }
int MPI_Buffer_detach(void *buf, int *size) { GUARD; int rc = PMPI_Buffer_detach(buf, size); REC(b, "bufdetach"); rb_emit(&b); return rc; }

#ifndef STRETTO_PIN_ONLY
/* ================================================================= threads
   Format version 3: the synchronisation between the threads of a process, as vector clocks
   (section "chains" at the top of the file). Wrapped: thread creation and join, mutexes,
   read-write locks, spin locks, condition variables (as the mutex they release and take
   again), barriers and semaphores of POSIX threads; and the OpenMP constructs of gcc's
   libgomp: parallel regions (an implicit task of thread j > 0 is a chain of its own), team
   barriers, critical sections, atomic and ordered regions, OpenMP locks, explicit tasks with
   their dependences, taskwaits and taskgroups (a task is a chain of its own), and the dynamic
   work-sharing calls whose order decides which thread runs which chunk (as a read-modify-write
   of the work share). Not seen: atomics, spin flags and anything else that does not call these
   functions (docs/threads.md, section 2.3). Ignored: calls made inside an MPI wrapper, from MPI
   and runtime libraries (by the object of the return address), and from threads those
   libraries start. STRETTO_THREADS=0 forwards every call untouched (chains are still named). */
#undef pthread_mutex_lock
#undef pthread_mutex_unlock
#define RA __builtin_return_address(0)
#define RESOLVE(p, sym) do { if (!(p)) { *(void **)&(p) = dlsym(RTLD_NEXT, sym); \
    if (!(p)) { fprintf(stderr, "stretto tracer: no %s to wrap\n", sym); abort(); } } } while (0)

static int (*r_mutex_lock)(pthread_mutex_t *);
static int (*r_mutex_unlock)(pthread_mutex_t *);
static int stretto_real_lock(pthread_mutex_t *m) { RESOLVE(r_mutex_lock, "pthread_mutex_lock"); return r_mutex_lock(m); }
static int stretto_real_unlock(pthread_mutex_t *m) { RESOLVE(r_mutex_unlock, "pthread_mutex_unlock"); return r_mutex_unlock(m); }
#define IL(m) stretto_real_lock(m)
#define IU(m) stretto_real_unlock(m)

static void *g_tself_base = NULL;     /* this library's load address */
__attribute__((constructor)) static void threads_init(void) {
    const char *e = getenv("STRETTO_THREADS");
    g_threads_on = !(e && strcmp(e, "0") == 0);
    e = getenv("STRETTO_ATOMICS");
    g_at_on = !(e && strcmp(e, "0") == 0);
    e = getenv("STRETTO_ATOMICS_VOLATILE");
    g_at_volatile = !(e && strcmp(e, "0") == 0);
    e = getenv("STRETTO_ATOMICS_MAX");
    if (e && atol(e) > 0) g_at_max = atol(e);
    e = getenv("STRETTO_OMP_CHAINS");
    g_omp_merge = e && strcmp(e, "thread") == 0;
    Dl_info d;
    if (dladdr((void *)threads_init, &d)) g_tself_base = d.dli_fbase;
}

static void vc_init(vclock *v);
static thr *thr_new(thr *up, const char *kind) {
    thr *c = calloc(1, sizeof *c);
    if (!c) { fprintf(stderr, "stretto tracer: out of memory\n"); abort(); }
    c->id = -1; c->parent = -1; c->up = up; c->kind = kind; c->refs = 1; c->at_relk = c->at_relrec = -1;
    if (up) __atomic_add_fetch(&up->refs, 1, __ATOMIC_ACQ_REL);
    vc_init(&c->vc); vc_init(&c->fin); memset(c->pend_s, 0xff, sizeof c->pend_s); memset(c->hpend_s, 0xff, sizeof c->hpend_s);
    return c;
}
/* The owner of a chain (an OpenMP implicit or explicit task) is done with it. A chain without
   records is freed once no chain it created can still look up its name and parent through it
   (chain_id_locked); a chain with records keeps its id and its memory. */
static void thr_put(thr *c) {
    while (c && __atomic_sub_fetch(&c->refs, 1, __ATOMIC_ACQ_REL) == 0 && c->id < 0) {
        thr *up = c->up;
        IL(&g_mu); if (g_poll_chain == c) g_poll_chain = NULL; IU(&g_mu);
        free(c);
        c = up;
    }
}

/* ---- clocks: components are pairs (seq, k), ordered by seq, then by k */
static inline int vc_n(void) { int n = __atomic_load_n(&g_nch, __ATOMIC_ACQUIRE); return n > MAXCH ? MAXCH : n; }
static void vc_init(vclock *v) {
    memset(v->s, 0xff, sizeof v->s); memset(v->k, 0, sizeof v->k); memset(v->hs, 0xff, sizeof v->hs); memset(v->hk, 0, sizeof v->hk);
}
static inline int vc_above(long s1, long k1, long s2, long k2) { return s1 > s2 || (s1 == s2 && k1 > k2); }
static inline void vc_join_full(vclock *dst, const vclock *src) {
    int n = vc_n();
    for (int i = 0; i < n; i++)
        if (vc_above(src->s[i], src->k[i], dst->s[i], dst->k[i])) { dst->s[i] = src->s[i]; dst->k[i] = src->k[i]; }
}
static inline void vc_join(vclock *dst, const vclock *src) {
    int n = vc_n();
    vc_join_full(dst, src);
    for (int i = 0; i < n; i++)
        if (vc_above(src->hs[i], src->hk[i], dst->hs[i], dst->hk[i])) { dst->hs[i] = src->hs[i]; dst->hk[i] = src->hk[i]; }
}
/* a pending "after" entry of chain c: component i's point (s, kc) precedes c's operation ka;
   per component the latest point is kept */
static inline void pend_add(thr *c, int i, long s, long kc, long ka) {
    if (s < 0 || i == c->id) return;
    if (vc_above(s, kc, c->pend_s[i], c->pend_kc[i])) { c->pend_s[i] = s; c->pend_kc[i] = kc; c->pend_ka[i] = ka; }
}
/* a hard entry that a later point of the same chain replaces before the record keeps its own
   ordinal: the operations of the gap before ka need only the earlier point (the full half keeps
   the latest only, as before) */
static inline void hpend_add(thr *c, int i, long s, long kc, long ka) {
    if (s < 0 || i == c->id) return;
    if (vc_above(s, kc, c->hpend_s[i], c->hpend_kc[i])) {
        if (c->hpend_s[i] >= 0 && c->hpend_ka[i] != ka) {
            if (c->nhx == HX_MAX) c->lkover = 1;
            else {
                if (c->nhx == c->caphx) { c->caphx = c->caphx ? 2 * c->caphx : 8; c->hx = xrealloc(c->hx, c->caphx * sizeof *c->hx); }
                c->hx[c->nhx++] = (lkev){i, c->hpend_s[i], c->hpend_kc[i], c->hpend_ka[i]};
            }
        }
        c->hpend_s[i] = s; c->hpend_kc[i] = kc; c->hpend_ka[i] = ka;
    }
}
/* chain c takes src at its operation with ordinal ka: every component src raises is pending */
static inline void vc_acquire_full(thr *c, const vclock *src, long ka) {
    int n = vc_n();
    for (int i = 0; i < n; i++)
        if (vc_above(src->s[i], src->k[i], c->vc.s[i], c->vc.k[i])) {
            c->vc.s[i] = src->s[i]; c->vc.k[i] = src->k[i];
            pend_add(c, i, src->s[i], src->k[i], ka);
        }
}
static inline void vc_acquire_hard(thr *c, const vclock *src, long ka) {
    int n = vc_n();
    for (int i = 0; i < n; i++)
        if (vc_above(src->hs[i], src->hk[i], c->vc.hs[i], c->vc.hk[i])) {
            c->vc.hs[i] = src->hs[i]; c->vc.hk[i] = src->hk[i];
            hpend_add(c, i, src->hs[i], src->hk[i], ka);
        }
}
static inline void vc_acquire(thr *c, const vclock *src, long ka) { vc_acquire_full(c, src, ka); vc_acquire_hard(c, src, ka); }
static void lk_flush_hard(thr *c);
/* a synchronisation operation of chain c begins: its ordinal (from 1); the chain's own
   component carries it from here on, so that a release made by the operation does. A
   critical section whose acquire waits for a record (sync_lock) has none before this
   operation: its edge stays in the hard half */
static inline long sync_op_k(thr *c, int lockop) {
    if (t_at_nvpend && !t_at_busy) at_vflush();    /* a volatile read before this operation acquires first */
    if (c->ndeferred) lk_flush_hard(c);
    if (lockop) c->lkseen = 1;
    else if (c->lkseen == 1 && c->id < 0) {
        /* the chain has no record yet, so its synchronisation points are in no clock: an edge from
           this one is not recorded, and one of its lock operations before it may order others */
        c->lkseen = 2;
        lk_push(c, -2, 0, 0, 0, NULL);
    }
    long k = ++c->k;
    if (c->id >= 0) c->vc.k[c->id] = c->vc.hk[c->id] = k;
    return k;
}
static inline long sync_op(thr *c) { return sync_op_k(c, 0); }
/* a chain starts from its creator's clock: every component precedes its start (ordinal 0) */
static void chain_start(thr *c, const vclock *from) {
    c->vc = *from;
    int n = vc_n();
    for (int i = 0; i < n; i++) { pend_add(c, i, from->s[i], from->k[i], 0); hpend_add(c, i, from->hs[i], from->hk[i], 0); }
}
/* The chain of the calling thread; a thread this library did not see start is the main thread
   ("0") or a thread some library started outside pthread_create's wrapper (not followed). Making
   the chain allocates, and an allocator hook can take a lock whose wrapper asks for the chain
   again (UCX's memory hooks take a read-write lock in sbrk and mmap; the inner call then waits
   for the arena lock the outer one holds): meanwhile the thread is a chain that is not followed. */
TTLS(int, t_making_chain);
static thr g_making = {.id = -1, .untracked = 1, .parent = -1, .refs = 1, .kind = "pthread", .name = "u"};
static thr *cur_chain(void) {
    if (t_cur) return t_cur;
    if (t_making_chain) return &g_making;
    static int nunknown = 0;
    t_making_chain = 1;
    thr *c = thr_new(NULL, "pthread");
    t_making_chain = 0;
    if ((long)gettid() == (long)getpid()) snprintf(c->name, sizeof c->name, "0");
    else { snprintf(c->name, sizeof c->name, "u%d", __atomic_fetch_add(&nunknown, 1, __ATOMIC_RELAXED)); c->untracked = 1; }
    t_self = t_cur = c;
    return c;
}

/* ---- callers from MPI and runtime libraries are not the program's synchronisation */
#define RA_SLOTS 4096
static struct { void *ra; int skip; } g_ratab[RA_SLOTS];
static pthread_mutex_t g_ramu = PTHREAD_MUTEX_INITIALIZER;
static int ra_classify(void *ra) {
    Dl_info d;
    if (!dladdr(ra, &d)) return 0;
    if (d.dli_fbase == g_tself_base) return 1;
    const char *p = d.dli_fname ? strrchr(d.dli_fname, '/') : NULL;
    p = p ? p + 1 : (d.dli_fname ? d.dli_fname : "");
    static const char *libs[] = {"libmpi", "libopen-", "libpmix", "libprrte", "libuc", "libevent", "libhwloc",
                                 "libfabric", "libpsm", "libgomp", "libomp", "ld-linux", "libc.so", "libgcc_s", NULL};
    for (int i = 0; libs[i]; i++) if (strncmp(p, libs[i], strlen(libs[i])) == 0) return 1;
    /* numerical libraries' own locks (OpenBLAS's buffer allocator) are followed as synchronisation
       but not replayed: their order is the library's business, and it differs between runs */
    static const char *numeric[] = {"libopenblas", "libblas", "liblapack", "libmkl", "libgfortran", NULL};
    for (int i = 0; numeric[i]; i++) if (strncmp(p, numeric[i], strlen(numeric[i])) == 0) return 2;
    return 0;
}
static int ra_skipped(void *ra) {
    size_t h = ((uintptr_t)ra >> 2) % RA_SLOTS;
    for (int k = 0; k < 64; k++) {
        size_t i = (h + k) % RA_SLOTS;
        void *r = __atomic_load_n(&g_ratab[i].ra, __ATOMIC_ACQUIRE);
        if (r == ra) return g_ratab[i].skip;
        if (!r) break;
    }
    int skip = ra_classify(ra);
    IL(&g_ramu);
    for (int k = 0; k < 64; k++) {
        size_t i = (h + k) % RA_SLOTS;
        if (g_ratab[i].ra == ra) break;
        if (g_ratab[i].ra) continue;
        g_ratab[i].skip = skip;
        __atomic_store_n(&g_ratab[i].ra, ra, __ATOMIC_RELEASE);
        break;
    }
    IU(&g_ramu);
    return skip;
}

/* ---- vector clocks of synchronisation objects, by address */
typedef struct sobj {
    const void *key; struct sobj *next; unsigned count, gen, arrived; vclock *bacc;
    /* a lock (sync_lock): its id, its critical sections so far, whether the last one contained a
       record of its chain and which chain held it, the holder's records and ordinal at the
       acquire, its lock event, and the clock its acquire has not taken into the hard half yet */
    long lid, ncs, hold_nrec, hold_ka; int last_rec, hold_ev; struct thr *last_holder; vclock *dv;
    long slid;                    /* its number in the sync log (acq_log), 0 until its first attempt there */
    int ndef, dead;               /* chains' deferred lists that hold it; destroyed (sobj_drop) while one did */
    vclock vc;
} sobj;
#define SOBJ_BUCKETS 8192
static sobj *g_sobj[SOBJ_BUCKETS];
static pthread_mutex_t g_symu = PTHREAD_MUTEX_INITIALIZER;
static sobj *sobj_get_locked(const void *key) {
    size_t h = ((uintptr_t)key >> 3) % SOBJ_BUCKETS;
    for (sobj *s = g_sobj[h]; s; s = s->next) if (s->key == key) return s;
    sobj *s = calloc(1, sizeof *s);
    if (!s) { fprintf(stderr, "stretto tracer: out of memory\n"); abort(); }
    s->key = key; vc_init(&s->vc);
    s->next = g_sobj[h]; g_sobj[h] = s;
    return s;
}
/* a lock is initialised or destroyed at key: the object there is a new one, which neither
   synchronises with the old one nor keeps its clock (8 KB). A program that makes a mutex per
   task or future (MADNESS) otherwise keeps one per address it ever used, and a traced run of
   MADNESS's test_world took more than 12 GB. An object still in a chain's deferred list
   (sync_lock) is unlinked and freed when the last list lets it go (sobj_unref_locked). */
static void sobj_free(sobj *s) { free(s->dv); free(s->bacc); free(s); }
static void sobj_unref_locked(sobj *s) { if (--s->ndef == 0 && s->dead) sobj_free(s); }
static void sobj_drop(const void *key) {
    IL(&g_symu);
    size_t h = ((uintptr_t)key >> 3) % SOBJ_BUCKETS;
    for (sobj **p = &g_sobj[h]; *p; p = &(*p)->next) {
        sobj *s = *p;
        if (s->key != key) continue;
        *p = s->next;
        if (s->ndef) s->dead = 1; else sobj_free(s);
        break;
    }
    IU(&g_symu);
}
static inline int tracking(void) { return g_threads_on && t_mpidepth == 0 && !cur_chain()->untracked; }
static inline int tracked_call(void *ra) { return tracking() && ra_skipped(ra) != 1; }
/* a lock attempt of the program that the sync log and the lock gates follow (section "lock order") */
static inline int gated_call(void *ra) { return tracking() && ra_skipped(ra) == 0; }
static void sync_acquire(const void *key) {
    thr *c = cur_chain(); long ka = sync_op(c);
    IL(&g_symu); vc_acquire(c, &sobj_get_locked(key)->vc, ka); IU(&g_symu);
}
static void sync_release(const void *key) {
    thr *c = cur_chain(); sync_op(c);
    IL(&g_symu); vc_join(&sobj_get_locked(key)->vc, &c->vc); IU(&g_symu);
}
static void sync_rmw(vclock *obj) {
    thr *c = cur_chain(); long ka = sync_op(c);
    IL(&g_symu); vc_acquire(c, obj, ka); vc_join(obj, &c->vc); IU(&g_symu);
}

/* ---- atomics (docs/threads.md, section 17). The program, or the library that synchronises
   its threads, is compiled with ThreadSanitizer's instrumentation and links libstretto-tsan.so
   (tsan_rt.c, which this file includes below for the entry points): every atomic operation is
   a call, and the tracer's definitions interpose the library's. An atomic location that a
   recorded release touched has a clock (atloc: per chain s, k, hs, hk, as a vclock's
   components), kept in a table of buckets by address with a spin lock per bucket, under which
   the operation and its clock update are done. A release adds a synchronisation point to its
   chain (sync_op), except right after another release with no record or other
   synchronisation between: those are one point. An acquire that raises no component is not
   recorded at all. Atomic edges are hard (both halves): an atomic is no critical section that
   L1+L may reorder. Locations are never freed; past STRETTO_ATOMICS_MAX of them (default 2^22)
   no new one gets a clock, and an overflow record ("atomics table") degrades the trace.
   STRETTO_ATOMICS=0 turns the recording off (the operations are still performed),
   STRETTO_ATOMICS_VOLATILE=0 that of volatile accesses, STRETTO_ATOMICS_STATS=1 prints counts
   to stderr at MPI_Finalize. */
typedef struct atloc {
    const volatile void *a; struct atloc *next;
    thr *who; long whok, whorec;  /* the chain whose clock this is, at its (k, nrec) then: a release with nothing new copies nothing */
    int n; long v[];              /* 4 per chain: s, k, hs, hk */
} atloc;
#define AT_BUCKETS (1u << 20)
static struct { int lk; atloc *head; } g_atb[AT_BUCKETS];
static long g_at_nloc = 0;
static int g_at_over = 0;
static long g_at_st[4];           /* recorded acquires, of them raising, releases, volatile reads (t_at_st of ended threads) */
static inline int at_on(void) { return g_at_on && !t_at_busy && tracking(); }
static inline unsigned at_hash(const volatile void *a) {
    return (unsigned)((((uintptr_t)a >> 3) * 0x9E3779B97F4A7C15ull) >> 44);
}
static inline unsigned at_lock0(const volatile void *a) {
    unsigned h = at_hash(a);
    t_at_busy = 1;
    for (int n = 0; __atomic_exchange_n(&g_atb[h].lk, 1, __ATOMIC_ACQUIRE); )
        while (__atomic_load_n(&g_atb[h].lk, __ATOMIC_RELAXED)) { if (++n % 256 == 0) sched_yield(); else __builtin_ia32_pause(); }
    return h;
}
static inline unsigned at_lock(const volatile void *a) {
    if (t_at_nvpend) at_vflush();     /* the volatile reads before this operation come first */
    return at_lock0(a);
}
static inline void at_unlock(unsigned h) { __atomic_store_n(&g_atb[h].lk, 0, __ATOMIC_RELEASE); t_at_busy = 0; }
static inline atloc **at_find(unsigned h, const volatile void *a) {
    atloc **p = &g_atb[h].head;
    while (*p && (*p)->a != a) p = &(*p)->next;
    return p;
}
static void at_acquire_locked(unsigned h, const volatile void *a) {
    atloc *e = *at_find(h, a);
    t_at_st[0]++;
    if (!e) return;
    thr *c = cur_chain();
    int n = e->n, m = vc_n(), i;
    if (n > m) n = m;
    const long *v = e->v;
    for (i = 0; i < n; i++, v += 4)
        if (vc_above(v[0], v[1], c->vc.s[i], c->vc.k[i]) || vc_above(v[2], v[3], c->vc.hs[i], c->vc.hk[i])) break;
    if (i == n) return;
    t_at_st[1]++;
    long ka = sync_op(c);
    for (; i < n; i++, v += 4) {
        if (vc_above(v[0], v[1], c->vc.s[i], c->vc.k[i])) { c->vc.s[i] = v[0]; c->vc.k[i] = v[1]; pend_add(c, i, v[0], v[1], ka); }
        if (vc_above(v[2], v[3], c->vc.hs[i], c->vc.hk[i])) { c->vc.hs[i] = v[2]; c->vc.hk[i] = v[3]; hpend_add(c, i, v[2], v[3], ka); }
    }
}
static void at_release_locked(unsigned h, const volatile void *a, int join) {
    thr *c = cur_chain();
    t_at_st[2]++;
    if (c->k != c->at_relk || c->nrec != c->at_relrec) { sync_op(c); c->at_relk = c->k; c->at_relrec = c->nrec; }
    int m = vc_n();
    atloc **p = at_find(h, a), *e = *p;
    if (e && e->who == c && e->whok == c->k && e->whorec == c->nrec) return;   /* already this clock */
    if (!e || e->n < m) {
        if (!e && __atomic_add_fetch(&g_at_nloc, 1, __ATOMIC_RELAXED) > g_at_max) {
            if (!__atomic_exchange_n(&g_at_over, 1, __ATOMIC_ACQ_REL)) {
                IL(&g_mu);
                if (g_out) fprintf(g_out, "{\"r\":%d,\"seq\":%ld,\"op\":\"overflow\",\"what\":\"atomics table\"}\n", g_rank, g_seq++);
                IU(&g_mu);
            }
            return;
        }
        int from = e ? e->n : 0;
        atloc *x = realloc(e, sizeof *x + 4 * (size_t)m * sizeof(long));
        if (!x) { fprintf(stderr, "stretto tracer: out of memory\n"); abort(); }
        for (int i = from; i < m; i++) { x->v[4 * i] = -1; x->v[4 * i + 1] = 0; x->v[4 * i + 2] = -1; x->v[4 * i + 3] = 0; }
        if (!e) { x->a = a; x->who = NULL; x->next = g_atb[h].head; g_atb[h].head = x; }
        else *p = x;
        x->n = m; e = x;
    }
    long *v = e->v;
    int mine = 1;                 /* the location's clock is now the chain's */
    if (!join)
        for (int i = 0; i < m; i++, v += 4) { v[0] = c->vc.s[i]; v[1] = c->vc.k[i]; v[2] = c->vc.hs[i]; v[3] = c->vc.hk[i]; }
    else
        for (int i = 0; i < m; i++, v += 4) {
            if (vc_above(c->vc.s[i], c->vc.k[i], v[0], v[1])) { v[0] = c->vc.s[i]; v[1] = c->vc.k[i]; }
            else if (v[0] != c->vc.s[i] || v[1] != c->vc.k[i]) mine = 0;
            if (vc_above(c->vc.hs[i], c->vc.hk[i], v[2], v[3])) { v[2] = c->vc.hs[i]; v[3] = c->vc.hk[i]; }
            else if (v[2] != c->vc.hs[i] || v[3] != c->vc.hk[i]) mine = 0;
        }
    e->who = mine ? c : NULL; e->whok = c->k; e->whorec = c->nrec;
}
/* volatile reads: their acquires wait for the thread's next recorded operation (at_lock), MPI
   record (rb_emit_kind) or other synchronisation (sync_op_k) */
static void at_vflush(void) {
    int n = t_at_nvpend;
    if (!n || t_at_busy) return;
    const volatile void *p[AT_VPEND];
    memcpy(p, t_at_vpend, n * sizeof *p);
    t_at_nvpend = 0;
    for (int i = 0; i < n; i++) { unsigned h = at_lock0(p[i]); at_acquire_locked(h, p[i]); at_unlock(h); }
}
static inline int at_fence_released(void) { return t_at_fence_rel; }
static inline void at_note_relaxed(const volatile void *a) {
    int n = t_at_nring;
    if (n && t_at_ring[(n - 1) % AT_RING] == a) return;
    t_at_ring[n % AT_RING] = a;
    t_at_nring = n + 1;
}
static void at_fence(int acq, int rel) {
    if (acq && t_at_nring) {
        int n = t_at_nring < AT_RING ? t_at_nring : AT_RING;
        const volatile void *p[AT_RING];
        memcpy(p, t_at_ring, sizeof p);
        t_at_nring = 0;
        for (int i = 0; i < n; i++) { unsigned h = at_lock(p[i]); at_acquire_locked(h, p[i]); at_unlock(h); }
    }
    if (rel) t_at_fence_rel = 1;      /* every later relaxed store or RMW of the thread releases */
}
static void at_volatile_read(const volatile void *a) {
    if (!g_at_volatile) return;
    t_at_st[3]++;
    if (t_at_nvpend) {
        if (t_at_vpend[t_at_nvpend - 1] == a) return;
        if (t_at_nvpend == AT_VPEND) at_vflush();
    }
    t_at_vpend[t_at_nvpend++] = a;
}
static void at_volatile_write(const volatile void *a) {
    if (!g_at_volatile) return;
    unsigned h = at_lock(a); at_release_locked(h, a, 0); at_unlock(h);
}
static void at_annotate(const volatile void *a, int release) {
    unsigned h = at_lock(a);
    if (release) at_release_locked(h, a, 1); else at_acquire_locked(h, a);
    at_unlock(h);
}
static void at_seen(void) { g_at_seen = 1; }
static void at_stats(void) {
    const char *e = getenv("STRETTO_ATOMICS_STATS");
    if (!e || strcmp(e, "1") != 0) return;
    for (int i = 0; i < 4; i++) __atomic_add_fetch(&g_at_st[i], t_at_st[i], __ATOMIC_RELAXED);
    fprintf(stderr, "stretto tracer: rank %d: atomics: instrumented %d, recording %d, locations %ld, acquires %ld (raising %ld), "
            "releases %ld, volatile reads %ld\n", g_rank, g_at_seen, g_at_on && g_threads_on, g_at_nloc, g_at_st[0], g_at_st[1],
            g_at_st[2], g_at_st[3]);
}
#include "tsan_rt.c"

/* ---- critical sections (docs/threads.md, section 13). A mutual-exclusion lock (a mutex, a
   spin lock, an OpenMP lock or critical construct) is an object of sync_lock and sync_unlock:
   numbered per process (lid, from 1), its critical sections numbered in the order they were
   entered (n, from 1). Every acquire and release is a lock event [lid, n, k, type] (k the
   chain's ordinal; type 0 an acquire, 1 an acquire whose edge from the previous critical
   section is not in the hard half, 2 a release), written as "locks" on the chain's next
   record, or at its end as a side record {"op":"locks"}. The edge from critical section n-1
   to n is left out of the hard half when both contain a record of their chain and the chains
   differ: the acquire keeps the lock's clock aside until the chain writes a record (then the
   edge stays out) or performs another synchronisation operation first (then it is taken in,
   type 0). The acquire after a condition-variable wait keeps its edge (hard): the wait
   returned because the previous critical section changed the state it waits for. */
static long g_nlock = 0;
#define LK_MAX 4096
static void lk_push(thr *c, long lid, long n, long k, long type, int *at) {
    if (c->nlk >= LK_MAX) {             /* a record would carry too many: the loader drops the lock order of the process */
        if (at) *at = -1;
        c->lk[LK_MAX - 1] = (lkev){-1, 0, 0, 0};
        return;
    }
    if (c->nlk == c->caplk) { c->caplk = c->caplk ? 2 * c->caplk : 8; c->lk = xrealloc(c->lk, c->caplk * sizeof *c->lk); }
    if (at) *at = c->nlk;
    c->lk[c->nlk++] = (lkev){lid, n, k, type};
}
/* the critical sections of c whose acquire waits contain this record: their edges stay out */
static void lk_resolve_soft(thr *c) {
    if (!c->ndeferred) return;
    IL(&g_symu);
    for (int i = 0; i < c->ndeferred; i++) {
        sobj *s = c->deferred[i];
        free(s->dv); s->dv = NULL;
        sobj_unref_locked(s);
    }
    IU(&g_symu);
    c->ndeferred = 0;
}
/* c synchronises before any record in them: their edges are taken into the hard half */
static void lk_flush_hard(thr *c) {
    IL(&g_symu);
    for (int i = 0; i < c->ndeferred; i++) {
        sobj *s = c->deferred[i];
        vc_acquire_hard(c, s->dv, s->hold_ka);
        free(s->dv); s->dv = NULL;
        if (s->hold_ev >= 0) c->lk[s->hold_ev].type = 0;
        sobj_unref_locked(s);
    }
    IU(&g_symu);
    c->ndeferred = 0;
}
static void sync_lock(const void *key, int hard) {
    thr *c = cur_chain(); long ka = sync_op_k(c, 1);
    IL(&g_symu);
    sobj *s = sobj_get_locked(key);
    if (!s->lid) s->lid = ++g_nlock;
    long n = ++s->ncs, lid = s->lid;
    int defer = !hard && s->last_rec && s->last_holder != c && c->ndeferred < HELD_MAX;
    vc_acquire_full(c, &s->vc, ka);
    if (defer && !(s->dv = malloc(sizeof(vclock)))) defer = 0;
    if (defer) *s->dv = s->vc;
    else vc_acquire_hard(c, &s->vc, ka);
    s->hold_nrec = c->nrec; s->hold_ka = ka;
    if (defer) {   /* the index lk_push below gives the event */
        s->hold_ev = c->nlk >= LK_MAX ? -1 : c->nlk;
        c->deferred[c->ndeferred++] = s; s->ndef++;
    }
    IU(&g_symu);
    lk_push(c, lid, n, ka, defer, NULL);
}
static void sync_unlock(const void *key) {
    thr *c = cur_chain(); long k = sync_op_k(c, 1);   /* a critical section without a record keeps its edge */
    IL(&g_symu);
    sobj *s = sobj_get_locked(key);
    if (!s->lid) s->lid = ++g_nlock;
    long n = s->ncs, lid = s->lid;
    s->last_rec = c->nrec > s->hold_nrec;
    s->last_holder = c;
    vc_join_full(&s->vc, &c->vc);
    memcpy(s->vc.hs, c->vc.hs, sizeof s->vc.hs); memcpy(s->vc.hk, c->vc.hk, sizeof s->vc.hk);   /* the last release only */
    IU(&g_symu);
    lk_push(c, lid, n, k, 2, NULL);
}
/* the chain ends: its lock events since its last record as a side record */
static void lk_end(thr *c) {
    if (c->ndeferred) lk_flush_hard(c);
    if (!c->nlk) return;
    IL(&g_mu);
    if (g_out && c->id >= 0) {
        flush_poll_locked();
        fprintf(g_out, "{\"r\":%d,\"seq\":%ld,", g_rank, g_seq++);
        if (c->id != 0) fprintf(g_out, "\"tid\":%d,", c->id);
        fputs("\"op\":\"locks\",\"locks\":[", g_out);
        for (int i = 0; i < c->nlk; i++)
            fprintf(g_out, "%s[%ld,%ld,%ld,%ld]", i ? "," : "", c->lk[i].lid, c->lk[i].n, c->lk[i].k, c->lk[i].type);
        fputs("]}\n", g_out);
        fflush(g_out);
    }
    c->nlk = 0;
    IU(&g_mu);
}

/* ---- lock order for replays (docs/threads.md, section 14). Every tracked attempt to take a
   lock (a mutex, read-write or spin lock, a semaphore's wait, the mutex a condition wait takes
   again, an OpenMP critical section, atomic region, lock or nest lock, a single construct) gets
   the next ordinal of its chain. With STRETTO_SYNC_ORDER=1 the rank's file sync-<r>.txt lists
   the attempts, each lock's in the order the lock was taken: "lock chain ordinal seq", seq the
   chain's last record before the attempt (-1: none), " f" after a try that failed, " t" after a
   condition wait that timed out, " l" for a thread that lost a single construct. The lock
   events of the trace (section "critical sections") cover mutual-exclusion locks only, which
   leaves out the nest locks of SLATE's tiles and the work a single construct hands out. A lock
   is numbered at its first attempt and again after pthread_*_init, *_destroy or
   omp_*_destroy at its address. In a replay the lock gates (STRETTO_PIN_LOCK, replay/pin.h)
   make an attempt wait for the trace's previous acquisition of its lock, fail where the trace's
   try failed, and block where it succeeded. */
static void acq_log(const void *key, thr *c, long n, const char *flag) {
    IL(&g_symu);
    FILE *f = __atomic_load_n(&g_sync, __ATOMIC_ACQUIRE);
    if (f) {
        sobj *s = sobj_get_locked(key);
        static long nlid = 0;
        if (!s->slid) s->slid = ++nlid;
        fprintf(f, "%ld %s %ld %ld%s\n", s->slid, c->name, n, c->id >= 0 ? c->vc.s[c->id] : -1L, flag);
    }
    IU(&g_symu);
}
/* before a tracked attempt: its ordinal, and in *what what the replay's gates say to do */
static inline long acq_begin(const void *key, int is_try, int *what) {
    long n = cur_chain()->nacq++;
    *what = g_lockgates ? stretto_pin_lock(n, key, is_try, 0) : STRETTO_LOCK_GO;
    return n;
}
static inline void acq_end(const void *key, long n, int ok) {
    if (__atomic_load_n(&g_sync, __ATOMIC_RELAXED)) acq_log(key, cur_chain(), n, ok ? "" : " f");
    if (g_lockgates) stretto_pin_locked(n, ok);
}
/* a condition wait took its mutex again (rc: the wait's result) */
static inline void acq_end_cond(const void *key, long n, int rc) {
    if (__atomic_load_n(&g_sync, __ATOMIC_RELAXED)) acq_log(key, cur_chain(), n, rc == ETIMEDOUT ? " t" : "");
    if (g_lockgates) stretto_pin_locked(n, 1);
}
/* a lock is initialised or destroyed at key: its next acquisition starts a new lock */
static void acq_renew(const void *key) { if (g_threads_on) sobj_drop(key); }
static void sync_log_close(void) {
    IL(&g_symu);
    FILE *f = g_sync, *ft = g_tasks;
    __atomic_store_n(&g_sync, NULL, __ATOMIC_RELEASE);
    __atomic_store_n(&g_tasks, NULL, __ATOMIC_RELEASE);
    if (f) fclose(f);
    if (ft) fclose(ft);
    IU(&g_symu);
}
static void sync_log_flush(void) { IL(&g_symu); if (g_sync) fflush(g_sync); if (g_tasks) fflush(g_tasks); IU(&g_symu); }
/* A task started (task_tramp): with STRETTO_SYNC_ORDER=1 the rank's file tasks-<r>.txt lists
   the task chains in the order they started, which a replay gives libgomp as priorities
   (STRETTO_PIN_TASKS, docs/threads.md section 19). */
static void task_start_log(const thr *c) {
    if (!__atomic_load_n(&g_tasks, __ATOMIC_RELAXED)) return;
    IL(&g_symu);
    if (g_tasks) fprintf(g_tasks, "%s\n", c->name);
    IU(&g_symu);
}

/* ---- POSIX threads */
#define TSLOTS 4096
static struct { pthread_t t; thr *c; int used; } g_ttab[TSLOTS];
static void thread_put(pthread_t t, thr *c) {
    IL(&g_symu);
    for (int i = 0; i < TSLOTS; i++) if (!g_ttab[i].used) { g_ttab[i].t = t; g_ttab[i].c = c; g_ttab[i].used = 1; break; }
    IU(&g_symu);
}
static thr *thread_take(pthread_t t) {
    thr *c = NULL;
    IL(&g_symu);
    for (int i = 0; i < TSLOTS; i++) if (g_ttab[i].used && pthread_equal(g_ttab[i].t, t)) { c = g_ttab[i].c; g_ttab[i].used = 0; break; }
    IU(&g_symu);
    return c;
}
static void at_stats_fold(void) {
    for (int i = 0; i < 4; i++) { __atomic_add_fetch(&g_at_st[i], t_at_st[i], __ATOMIC_RELAXED); t_at_st[i] = 0; }
}
static void thread_end(thr *c) {       /* the thread's end is a release, which a join takes */
    if (!c) return;
    at_vflush();
    at_stats_fold();
    if (g_threads_on && !c->untracked) { sync_op(c); lk_end(c); }
    c->fin = c->vc;
    __atomic_store_n(&c->done, 1, __ATOMIC_RELEASE);
}
typedef struct { void *(*start)(void *); void *arg; thr *child; } boot_t;
static void *thread_boot(void *p) {
    boot_t b = *(boot_t *)p;
    free(p);
    t_self = t_cur = b.child;
    void *ret = b.start(b.arg);
    thread_end(b.child);
    return ret;
}
static int (*r_create)(pthread_t *, const pthread_attr_t *, void *(*)(void *), void *);
int pthread_create(pthread_t *t, const pthread_attr_t *a, void *(*start)(void *), void *arg) {
    RESOLVE(r_create, "pthread_create");
    thr *p = cur_chain();
    thr *c = thr_new(p, "pthread");
    c->untracked = p->untracked || t_mpidepth > 0 || ra_skipped(RA) == 1;
    if (!c->untracked) {
        snprintf(c->name, sizeof c->name, "%.120s.%d", p->name, p->ncreated++);
        if (g_threads_on) { sync_op(p); chain_start(c, &p->vc); }   /* the creation is a release of the creator */
    } else snprintf(c->name, sizeof c->name, "u");
    boot_t *b = malloc(sizeof *b);
    if (!b) { free(c); return EAGAIN; }
    b->start = start; b->arg = arg; b->child = c;
    int rc = r_create(t, a, thread_boot, b);
    if (rc) { free(b); thr_put(c); return rc; }
    thread_put(*t, c);
    return 0;
}
static int (*r_join)(pthread_t, void **);
int pthread_join(pthread_t t, void **ret) {
    RESOLVE(r_join, "pthread_join");
    int rc = r_join(t, ret);
    if (rc == 0) {
        thr *c = thread_take(t);
        if (c && !c->untracked && __atomic_load_n(&c->done, __ATOMIC_ACQUIRE) && tracking()) {
            thr *j = cur_chain(); long ka = sync_op(j); vc_acquire(j, &c->fin, ka);
        }
    }
    return rc;
}
static void (*r_exit)(void *);
void pthread_exit(void *ret) {
    RESOLVE(r_exit, "pthread_exit");
    thread_end(t_self);
    r_exit(ret);
    __builtin_unreachable();
}

/* An acquisition the program asked to wait for: the lock gates first (acq_begin), then the
   call, then the clock (F: sync_acquire, or sync_lock_soft for mutual exclusion, whose critical
   sections are lock events) and the sync log (acq_end). A try or a timed wait that failed is no
   acquisition; in a replay it fails where the trace's failed (FAIL, the call's error) and takes
   the blocking form where the trace's succeeded, since the gate has already waited for the
   acquisition before it. */
static inline void sync_lock_soft(const void *key) { sync_lock(key, 0); }
#define ACQ_AFTER(o, rc, F) if (t && (rc) == 0) F((const void *)(o)); if (g) acq_end((const void *)(o), n, (rc) == 0);
#define WRAP_ACQ(name, T, F) \
static int (*r_##name)(T *); \
int name(T *o) { RESOLVE(r_##name, #name); int t = tracked_call(RA), g = gated_call(RA), w = 0; long n = g ? acq_begin((const void *)o, 0, &w) : -1; \
    int rc = r_##name(o); ACQ_AFTER(o, rc, F) return rc; }
#define WRAP_TRY(name, T, BLOCKING, FAIL, F) \
static int (*r_##name)(T *); static int (*rb_##name)(T *); \
int name(T *o) { RESOLVE(r_##name, #name); int t = tracked_call(RA), g = gated_call(RA), w = 0; long n = g ? acq_begin((const void *)o, 1, &w) : -1, rc; \
    if (w == STRETTO_LOCK_FAIL) rc = (FAIL); \
    else if (w == STRETTO_LOCK_BLOCK) { RESOLVE(rb_##name, BLOCKING); rc = rb_##name(o); } \
    else rc = r_##name(o); \
    ACQ_AFTER(o, rc, F) return rc; }
#define WRAP_REL(name, T, F) \
static int (*r_##name)(T *); \
int name(T *o) { RESOLVE(r_##name, #name); if (tracked_call(RA)) F((const void *)o); return r_##name(o); }
#define WRAP_TACQ(name, T, BLOCKING, FAIL, F) \
static int (*r_##name)(T *, const struct timespec *); static int (*rb_##name)(T *); \
int name(T *o, const struct timespec *ts) { RESOLVE(r_##name, #name); int t = tracked_call(RA), g = gated_call(RA), w = 0; long n = g ? acq_begin((const void *)o, 1, &w) : -1, rc; \
    if (w == STRETTO_LOCK_FAIL) rc = (FAIL); \
    else if (w == STRETTO_LOCK_BLOCK) { RESOLVE(rb_##name, BLOCKING); rc = rb_##name(o); } \
    else rc = r_##name(o, ts); \
    ACQ_AFTER(o, rc, F) return rc; }

/* mutual exclusion (critical sections, sync_lock); read-write locks and semaphores are not */
int pthread_mutex_lock(pthread_mutex_t *m) {
    int t = tracked_call(RA), g = gated_call(RA), w = 0; long n = g ? acq_begin(m, 0, &w) : -1;
    int rc = stretto_real_lock(m); ACQ_AFTER(m, rc, sync_lock_soft) return rc;
}
int pthread_mutex_unlock(pthread_mutex_t *m) { if (tracked_call(RA)) sync_unlock(m); return stretto_real_unlock(m); }
WRAP_TRY(pthread_mutex_trylock, pthread_mutex_t, "pthread_mutex_lock", EBUSY, sync_lock_soft)
WRAP_TACQ(pthread_mutex_timedlock, pthread_mutex_t, "pthread_mutex_lock", ETIMEDOUT, sync_lock_soft)
WRAP_ACQ(pthread_rwlock_rdlock, pthread_rwlock_t, sync_acquire)
WRAP_ACQ(pthread_rwlock_wrlock, pthread_rwlock_t, sync_acquire)
WRAP_TRY(pthread_rwlock_tryrdlock, pthread_rwlock_t, "pthread_rwlock_rdlock", EBUSY, sync_acquire)
WRAP_TRY(pthread_rwlock_trywrlock, pthread_rwlock_t, "pthread_rwlock_wrlock", EBUSY, sync_acquire)
WRAP_TACQ(pthread_rwlock_timedrdlock, pthread_rwlock_t, "pthread_rwlock_rdlock", ETIMEDOUT, sync_acquire)
WRAP_TACQ(pthread_rwlock_timedwrlock, pthread_rwlock_t, "pthread_rwlock_wrlock", ETIMEDOUT, sync_acquire)
WRAP_REL(pthread_rwlock_unlock, pthread_rwlock_t, sync_release)
WRAP_ACQ(pthread_spin_lock, pthread_spinlock_t, sync_lock_soft)
WRAP_TRY(pthread_spin_trylock, pthread_spinlock_t, "pthread_spin_lock", EBUSY, sync_lock_soft)
WRAP_REL(pthread_spin_unlock, pthread_spinlock_t, sync_unlock)
WRAP_ACQ(sem_wait, sem_t, sync_acquire)
WRAP_TRY(sem_trywait, sem_t, "sem_wait", (errno = EAGAIN, -1), sync_acquire)
WRAP_TACQ(sem_timedwait, sem_t, "sem_wait", (errno = ETIMEDOUT, -1), sync_acquire)
WRAP_REL(sem_post, sem_t, sync_release)
/* a lock initialised or destroyed: the sync log numbers the next one at its address anew */
#define WRAP_RENEW1(name, T) \
static int (*r_##name)(T *); \
int name(T *o) { RESOLVE(r_##name, #name); acq_renew((const void *)o); return r_##name(o); }
#define WRAP_RENEW2(name, T, A) \
static int (*r_##name)(T *, A); \
int name(T *o, A a) { RESOLVE(r_##name, #name); acq_renew((const void *)o); return r_##name(o, a); }
WRAP_RENEW2(pthread_mutex_init, pthread_mutex_t, const pthread_mutexattr_t *)
WRAP_RENEW1(pthread_mutex_destroy, pthread_mutex_t)
WRAP_RENEW2(pthread_rwlock_init, pthread_rwlock_t, const pthread_rwlockattr_t *)
WRAP_RENEW1(pthread_rwlock_destroy, pthread_rwlock_t)
WRAP_RENEW2(pthread_spin_init, pthread_spinlock_t, int)
WRAP_RENEW1(pthread_spin_destroy, pthread_spinlock_t)
WRAP_RENEW1(sem_destroy, sem_t)
static int (*r_sem_init)(sem_t *, int, unsigned);
int sem_init(sem_t *o, int pshared, unsigned v) { RESOLVE(r_sem_init, "sem_init"); acq_renew(o); return r_sem_init(o, pshared, v); }

/* A condition wait releases its mutex and takes it again: an acquisition, whose sync log entry
   says " t" when the wait timed out. In a replay whose gates make the trace's acquisition
   before this one another chain's, the wait returns once that acquisition has happened and not
   before, whether a signal came or not (a spurious wakeup, as POSIX allows; the program then
   reads what it read in the trace), with the trace's result; it waits in short slices, since a
   signal may wake another waiter than in the trace. Otherwise it waits as the program asked,
   and on waking asks again: a wait the gates do not list may have begun before its lock's first
   listed acquisition named the lock, and must not take the mutex before the listed ones. */
static int (*r_cond_wait)(pthread_cond_t *, pthread_mutex_t *);
static int (*r_cond_timedwait)(pthread_cond_t *, pthread_mutex_t *, const struct timespec *);
/* wait in slices until attempt n's turn (w the gates' first answer); the trace's result in *rc */
static void cond_turn(pthread_cond_t *c, pthread_mutex_t *m, long n, int w, int *rc) {
    while (w == STRETTO_LOCK_NOTYET) {
        struct timespec until;
        clock_gettime(CLOCK_MONOTONIC, &until);
        until.tv_nsec += 2000000L;
        if (until.tv_nsec >= 1000000000L) { until.tv_sec++; until.tv_nsec -= 1000000000L; }
        pthread_cond_clockwait(c, m, CLOCK_MONOTONIC, &until);
        w = stretto_pin_lock(n, m, 0, 1);
        if (w != STRETTO_LOCK_NOTYET) *rc = w == STRETTO_LOCK_TIMEDOUT ? ETIMEDOUT : 0;
    }
}
int pthread_cond_wait(pthread_cond_t *c, pthread_mutex_t *m) {
    RESOLVE(r_cond_wait, "pthread_cond_wait");
    int t = tracked_call(RA), g = gated_call(RA) && g_lockgates, rc = 0;
    long n = -1;
    if (t) sync_unlock(m);
    if (gated_call(RA)) n = cur_chain()->nacq++;
    int w = g ? stretto_pin_lock(n, m, 0, 1) : STRETTO_LOCK_GO;
    if (w == STRETTO_LOCK_NOTYET) cond_turn(c, m, n, w, &rc);
    else {
        rc = r_cond_wait(c, m);
        if (g) cond_turn(c, m, n, stretto_pin_lock(n, m, 0, 1), &rc);
    }
    if (t) sync_lock(m, 1);
    if (gated_call(RA)) acq_end_cond(m, n, rc);
    return rc;
}
int pthread_cond_timedwait(pthread_cond_t *c, pthread_mutex_t *m, const struct timespec *ts) {
    RESOLVE(r_cond_timedwait, "pthread_cond_timedwait");
    int t = tracked_call(RA), g = gated_call(RA) && g_lockgates, rc = 0;
    long n = -1;
    if (t) sync_unlock(m);
    if (gated_call(RA)) n = cur_chain()->nacq++;
    int w = g ? stretto_pin_lock(n, m, 0, 1) : STRETTO_LOCK_GO;
    if (w == STRETTO_LOCK_NOTYET) cond_turn(c, m, n, w, &rc);
    else {
        rc = r_cond_timedwait(c, m, ts);
        if (g) cond_turn(c, m, n, stretto_pin_lock(n, m, 0, 1), &rc);
    }
    if (t) sync_lock(m, 1);
    if (gated_call(RA)) acq_end_cond(m, n, rc);
    return rc;
}

/* A barrier: every arrival of one generation precedes every departure from it. Two
   accumulators, since the next generation's arrivals begin while late threads still leave.
   A thread's wait is one operation: its arrival and its departure have the same ordinal. */
static unsigned bar_arrive(vclock *bacc, unsigned *gen, unsigned *arrived, unsigned count, thr *c) {
    unsigned g = *gen;
    vc_join(&bacc[g & 1], &c->vc);
    if (count && ++*arrived >= count) { (*gen)++; *arrived = 0; vc_init(&bacc[(g + 1) & 1]); }
    return g;
}
static int (*r_barrier_init)(pthread_barrier_t *, const pthread_barrierattr_t *, unsigned);
int pthread_barrier_init(pthread_barrier_t *b, const pthread_barrierattr_t *a, unsigned count) {
    RESOLVE(r_barrier_init, "pthread_barrier_init");
    int rc = r_barrier_init(b, a, count);
    if (rc == 0) {
        IL(&g_symu);
        sobj *s = sobj_get_locked(b);
        s->count = count; s->gen = 0; s->arrived = 0;
        IU(&g_symu);
    }
    return rc;
}
static int (*r_barrier_wait)(pthread_barrier_t *);
int pthread_barrier_wait(pthread_barrier_t *b) {
    RESOLVE(r_barrier_wait, "pthread_barrier_wait");
    if (!tracked_call(RA)) return r_barrier_wait(b);
    thr *c = cur_chain();
    long k = sync_op(c);
    IL(&g_symu);
    sobj *s = sobj_get_locked(b);
    if (!s->bacc) { s->bacc = malloc(2 * sizeof(vclock)); vc_init(&s->bacc[0]); vc_init(&s->bacc[1]); }
    unsigned g = bar_arrive(s->bacc, &s->gen, &s->arrived, s->count, c);
    IU(&g_symu);
    int rc = r_barrier_wait(b);
    IL(&g_symu);
    vc_acquire(c, &s->bacc[g & 1], k);
    IU(&g_symu);
    return rc;
}

/* ---- OpenMP (gcc's libgomp ABI) */
typedef struct region {
    void (*fn)(void *); void *data;
    thr *master;
    int pidx, nws0;
    unsigned bgen, barrived;
    vclock snap, acc, ordvc;
    vclock bacc[2];
    vclock tacc[2];               /* the ends of the explicit tasks of a barrier generation, which its departures take */
    vclock *ws[64];               /* the clocks of the region's dynamic work shares, by index */
} region;
TTLS(region *, t_region);         /* the innermost parallel region of this thread */
TTLS(int, t_wsidx);               /* this thread's work-sharing constructs so far in t_region */

/* OpenMP explicit tasks (state; the wrappers follow the team barriers below). A task is a
   chain of its own, named c~k: the k-th task that chain c created (from 0). */
#define TDEP_BUCKETS 64
typedef struct tclock { int refs; vclock vc; } tclock;            /* a task's end, for the siblings that depend on it */
typedef struct tdepent { tclock *t; int cls; } tdepent;             /* cls: 1 in, 2 inoutset */
typedef struct tdep { const void *addr; struct tdep *next; tclock *out; tdepent *in; int nin, capin; } tdep;
typedef struct tgroup { int refs; struct tgroup *up; vclock acc; } tgroup;
typedef struct tnode {            /* a task, implicit or explicit, as the parent of explicit tasks */
    int refs;                     /* its owner and its children */
    vclock cacc;                  /* the ends of its children: what its taskwait takes */
    tdep *deps[TDEP_BUCKETS];     /* its children's dependences, by address: the latest out-type one and the in-type ones since */
    tclock *all;                  /* its latest child with depend(omp_all_memory) */
    tgroup *tg;                   /* its innermost open taskgroup */
} tnode;
typedef struct task {
    thr *c;
    tnode *parent, *node;         /* the creating task's node; its own, once it creates a task or opens a taskgroup */
    tgroup *tg;                   /* the innermost taskgroup open at its creation */
    region *R;
    unsigned phase;               /* the barrier generation of R that completes it */
    tclock *end, **pred;          /* its end; the ends of the siblings its dependences name */
    int npred;
    void (*fn)(void *); void (*cpyfn)(void *, void *);
    long off;                     /* where the program's task data begins in the block libgomp copies */
} task;
TTLS(task *, t_task);             /* the explicit task this thread runs, NULL in an implicit task */
TTLS(tnode *, t_node);            /* the node of the task this thread runs, NULL until it is needed */
TTLS(task *, t_spawn);            /* the task this thread's GOMP_task is creating: run inside the call, it is undeferred */
TTLS(int, t_spawn_ran);           /* it was */
static void tnode_put_locked(tnode *n);
static int (*p_thread_num)(void), (*p_num_threads)(void);
static void omp_resolve(void) {
    if (!p_thread_num) *(void **)&p_thread_num = dlsym(RTLD_DEFAULT, "omp_get_thread_num");
    if (!p_num_threads) *(void **)&p_num_threads = dlsym(RTLD_DEFAULT, "omp_get_num_threads");
}
static region *region_new(void (*fn)(void *), void *data, int nws0) {
    region *R = calloc(1, sizeof *R);
    if (!R) { fprintf(stderr, "stretto tracer: out of memory\n"); abort(); }
    omp_resolve();
    R->fn = fn; R->data = data; R->nws0 = nws0;
    R->master = cur_chain();
    R->pidx = R->master->nregions++;
    if (g_threads_on && !R->master->untracked) sync_op(R->master);    /* the fork: a release of the master */
    R->snap = R->master->vc;
    vc_init(&R->acc); vc_init(&R->ordvc); vc_init(&R->bacc[0]); vc_init(&R->bacc[1]);
    vc_init(&R->tacc[0]); vc_init(&R->tacc[1]);
    return R;
}
static void region_end(region *R) {   /* the join of the region: an acquire of the master */
    if (g_threads_on && !R->master->untracked) {
        long ka = sync_op(R->master);
        vc_acquire(R->master, &R->acc, ka);
        vc_acquire(R->master, &R->tacc[0], ka); vc_acquire(R->master, &R->tacc[1], ka);   /* the closing barrier completes every task */
    }
    for (int i = 0; i < 64; i++) free(R->ws[i]);
    free(R);
}
/* the chain of thread j > 0 in region R: a new one, or with STRETTO_OMP_CHAINS=thread the
   one thread j had in the master's earlier regions (*again), which the master's table keeps.
   The master enters its regions one at a time, and thread j alone touches its slot. */
static thr *omp_chain(region *R, int j, int *again) {
    thr *m = R->master, *c = NULL;
    if (g_omp_merge) {
        IL(&g_symu);
        if (j >= m->nkids) {
            int n = j + 8;
            m->kids = xrealloc(m->kids, n * sizeof *m->kids);
            memset(m->kids + m->nkids, 0, (n - m->nkids) * sizeof *m->kids);
            m->nkids = n;
        }
        c = m->kids[j];
        IU(&g_symu);
        if (c) { __atomic_add_fetch(&c->refs, 1, __ATOMIC_ACQ_REL); *again = 1; return c; }
    }
    c = thr_new(m, "omp");
    c->untracked = m->untracked;
    if (g_omp_merge) {
        snprintf(c->name, sizeof c->name, "%.120s/t.%d", m->name, j);
        __atomic_add_fetch(&c->refs, 1, __ATOMIC_ACQ_REL);    /* the master's table */
        IL(&g_symu); m->kids[j] = c; IU(&g_symu);
    } else snprintf(c->name, sizeof c->name, "%.120s/%d.%d", m->name, R->pidx, j);
    return c;
}
static void omp_tramp(void *a) {
    region *R = a;
    int j = p_thread_num ? p_thread_num() : 0;
    thr *saved = t_cur; region *saved_r = t_region; int saved_ws = t_wsidx;
    task *saved_t = t_task; tnode *saved_n = t_node;
    t_region = R; t_wsidx = R->nws0; t_task = NULL; t_node = NULL;    /* an implicit task of R */
    if (j == 0) R->fn(R->data);
    else {
        int again = 0;
        thr *c = omp_chain(R, j, &again);
        if (g_threads_on) {
            if (again) { long ka = sync_op(c); vc_acquire(c, &R->snap, ka); }   /* the fork, after the chain's end in an earlier region */
            else chain_start(c, &R->snap);
        }
        t_cur = c;
        R->fn(R->data);
        if (g_threads_on) { sync_op(c); IL(&g_symu); vc_join(&R->acc, &c->vc); IU(&g_symu); lk_end(c); }   /* the task's end: a release */
        t_cur = saved;
        thr_put(c);            /* freed if it has no records, once the tasks it created are */
    }
    if (t_node) { IL(&g_symu); tnode_put_locked(t_node); IU(&g_symu); }
    t_region = saved_r; t_wsidx = saved_ws; t_task = saved_t; t_node = saved_n;
}
static vclock *ws_clock(region *R, int idx) {
    vclock **slot = &R->ws[idx & 63];
    IL(&g_symu);
    if (!*slot) { *slot = malloc(sizeof(vclock)); vc_init(*slot); }
    IU(&g_symu);
    return *slot;
}
static inline int omp_tracking(void) { return tracking() && t_region; }
static void ws_rmw(int start) {
    if (!omp_tracking()) return;
    if (start) t_wsidx++;
    sync_rmw(ws_clock(t_region, t_wsidx));
}
static unsigned team_arrive(long *k) {
    region *R = t_region;
    unsigned n = p_num_threads ? (unsigned)p_num_threads() : 1;
    thr *c = cur_chain();
    *k = sync_op(c);
    IL(&g_symu);
    unsigned g = bar_arrive(R->bacc, &R->bgen, &R->barrived, n, c);
    if (R->bgen != g) vc_init(&R->tacc[(g + 1) & 1]);    /* every thread has left generation g - 1 */
    IU(&g_symu);
    return g;
}
static void team_depart(unsigned g, long k) {   /* a team barrier also completes the generation's explicit tasks */
    IL(&g_symu); vc_acquire(cur_chain(), &t_region->bacc[g & 1], k); vc_acquire(cur_chain(), &t_region->tacc[g & 1], k); IU(&g_symu);
}

/* ---- OpenMP explicit tasks (GOMP_task, taskwait, taskgroups, dependences). A task's start
   takes its creator's clock at the creation (a release of the creator) and the ends of the
   sibling tasks its dependences name; its end is a release, which its parent's next taskwait,
   the innermost taskgroup open at its creation and the team barrier that completes it take
   (a task belongs to the barrier generation of its creation; a task created by a task, to its
   creator's), and so does its creator's return from GOMP_task when libgomp ran it inside the
   call (undeferred: if(0), a final task's child, or libgomp's bound on queued tasks). The wrapper hands libgomp a trampoline and a copy of the task's data behind a
   pointer to its state, through the program's copy function if it has one. Dependences are
   kept per parent and address as libgomp's gomp_task_handle_depend (gcc 14) orders them: an
   in or inoutset dependence follows the latest earlier out, inout or mutexinoutset one of the
   address and the earlier dependences of the other in-type since it; an out-type one follows
   all of these; omp_all_memory follows every earlier sibling with dependences and precedes
   every later one. They are kept whether or not the sibling has completed when the task is
   created (libgomp then does not wait, but the program's order is the same). Not followed: the
   tasks of taskloop, which libgomp creates inside, and detached tasks, whose end
   omp_fulfill_event decides; an MPI call in the first or after the creation of the second
   writes a task record (the loader degrades the trace, threads-tasks). */
#define TASK_FLAG_DEPEND (1 << 3)     /* include/gomp-constants.h, gcc 14 */
#define TASK_FLAG_PRIORITY (1 << 4)
#define TASK_FLAG_DETACH (1 << 13)
#define DEPEND_IN 1
#define DEPEND_INOUTSET 5
static void *xcalloc(size_t n) {
    void *p = calloc(1, n);
    if (!p) { fprintf(stderr, "stretto tracer: out of memory\n"); abort(); }
    return p;
}
static tclock *tclock_new(void) { tclock *t = xcalloc(sizeof *t); t->refs = 1; vc_init(&t->vc); return t; }
static void tclock_put_locked(tclock *t) { if (t && --t->refs == 0) free(t); }
static void tdeps_clear_locked(tnode *n) {
    for (int b = 0; b < TDEP_BUCKETS; b++) {
        for (tdep *d = n->deps[b], *nx; d; d = nx) {
            nx = d->next;
            tclock_put_locked(d->out);
            for (int i = 0; i < d->nin; i++) tclock_put_locked(d->in[i].t);
            free(d->in); free(d);
        }
        n->deps[b] = NULL;
    }
}
static void tnode_put_locked(tnode *n) {
    if (n && --n->refs == 0) { tdeps_clear_locked(n); tclock_put_locked(n->all); free(n); }
}
static void tgroup_put_locked(tgroup *g) { if (g && --g->refs == 0) free(g); }
/* the node of the running task: an implicit task's is released when its trampoline ends, an
   explicit task's when it ends; a thread's outside parallel regions is kept */
static tnode *cur_node(void) {
    if (!t_node) {
        t_node = xcalloc(sizeof *t_node); t_node->refs = 1; vc_init(&t_node->cacc);
        if (t_task) t_task->node = t_node;
    }
    return t_node;
}
typedef struct { tclock **v; int n, cap; } tpreds;
static void preds_add(tpreds *p, tclock *t) {
    if (!t) return;
    if (p->n == p->cap) { p->cap = p->cap ? 2 * p->cap : 8; p->v = xrealloc(p->v, sizeof *p->v * p->cap); }
    p->v[p->n++] = t; t->refs++;
}
static tdep *tdep_get_locked(tnode *n, const void *addr) {
    size_t h = ((uintptr_t)addr >> 3) % TDEP_BUCKETS;
    for (tdep *d = n->deps[h]; d; d = d->next) if (d->addr == addr) return d;
    tdep *d = xcalloc(sizeof *d);
    d->addr = addr; d->next = n->deps[h]; n->deps[h] = d;
    return d;
}
/* one dependence (cls 0 out-type, 1 in, 2 inoutset) of a new task with end clock end, or of a
   taskwait with depend clauses (end NULL: nothing is registered) */
static void dep_one_locked(tnode *n, const void *addr, int cls, tclock *end, tpreds *p) {
    tdep *d = tdep_get_locked(n, addr);
    preds_add(p, d->out);
    for (int i = 0; i < d->nin; i++) if (cls == 0 || d->in[i].cls != cls) preds_add(p, d->in[i].t);
    if (!end) return;
    if (cls == 0) {
        for (int i = 0; i < d->nin; i++) tclock_put_locked(d->in[i].t);
        d->nin = 0;
        tclock_put_locked(d->out); d->out = end; end->refs++;
    } else {
        if (d->nin == d->capin) { d->capin = d->capin ? 2 * d->capin : 4; d->in = xrealloc(d->in, sizeof *d->in * d->capin); }
        d->in[d->nin++] = (tdepent){end, cls}; end->refs++;
    }
}
/* libgomp's depend array: depend[0] != 0: depend[0] addresses from depend[2], the first
   depend[1] of them out or inout, the rest in; depend[0] == 0: depend[1] entries from
   depend[5], depend[2] out or inout, then depend[3] mutexinoutset, depend[4] in, then
   omp_depend_t objects ({address, type}). A null out-type address is omp_all_memory. */
static void deps_locked(tnode *n, void **depend, tclock *end, tpreds *p) {
    size_t total, nout, nin, first;
    if ((uintptr_t)depend[0]) { total = (uintptr_t)depend[0]; nout = (uintptr_t)depend[1]; nin = total - nout; first = 2; }
    else { total = (uintptr_t)depend[1]; nout = (uintptr_t)depend[2] + (uintptr_t)depend[3]; nin = (uintptr_t)depend[4]; first = 5; }
    int all = 0;
    for (size_t i = 0; i < total && !all; i++) {
        void **o = i >= nout + nin ? (void **)depend[first + i] : NULL;
        int cls = o ? ((uintptr_t)o[1] == DEPEND_IN ? 1 : (uintptr_t)o[1] == DEPEND_INOUTSET ? 2 : 0) : i < nout ? 0 : 1;
        all = cls == 0 && (o ? o[0] : depend[first + i]) == NULL;
    }
    preds_add(p, n->all);
    if (all) {
        for (int b = 0; b < TDEP_BUCKETS; b++)
            for (tdep *d = n->deps[b]; d; d = d->next) { preds_add(p, d->out); for (int i = 0; i < d->nin; i++) preds_add(p, d->in[i].t); }
        if (end) { tdeps_clear_locked(n); tclock_put_locked(n->all); n->all = end; end->refs++; }
        return;
    }
    for (size_t i = 0; i < total; i++) {
        void **o = i >= nout + nin ? (void **)depend[first + i] : NULL;
        int cls = o ? ((uintptr_t)o[1] == DEPEND_IN ? 1 : (uintptr_t)o[1] == DEPEND_INOUTSET ? 2 : 0) : i < nout ? 0 : 1;
        dep_one_locked(n, o ? o[0] : depend[first + i], cls, end, p);
    }
}
static void task_end(task *T) {
    thr *c = T->c;
    sync_op(c); lk_end(c);
    IL(&g_symu);
    T->end->vc = c->vc;
    vc_join(&T->parent->cacc, &c->vc);
    if (T->tg) vc_join(&T->tg->acc, &c->vc);
    if (T->R) vc_join(&T->R->tacc[T->phase & 1], &c->vc);
    tclock_put_locked(T->end); tnode_put_locked(T->parent); tnode_put_locked(T->node); tgroup_put_locked(T->tg);
    IU(&g_symu);
    thr_put(c);
    free(T);
}
static void task_tramp(void *a) {
    task *T = *(task **)a;
    thr *saved = t_cur; task *saved_t = t_task, *saved_s = t_spawn; tnode *saved_n = t_node; region *saved_r = t_region;
    int undeferred = t_spawn == T;
    t_cur = T->c; t_task = T; t_node = NULL; t_region = T->R; t_spawn = NULL;
    task_start_log(T->c);
    IL(&g_symu);
    for (int i = 0; i < T->npred; i++) { vc_acquire(T->c, &T->pred[i]->vc, 0); tclock_put_locked(T->pred[i]); }   /* ordinal 0: its start */
    IU(&g_symu);
    free(T->pred); T->pred = NULL; T->npred = 0;
    T->fn((char *)a + T->off);
    task_end(T);
    t_cur = saved; t_task = saved_t; t_node = saved_n; t_region = saved_r; t_spawn = saved_s;
    if (undeferred) t_spawn_ran = 1;
}
static void task_cpy(void *dst, void *src) {
    task *T = *(task **)src;
    *(task **)dst = T;
    T->cpyfn((char *)dst + T->off, (char *)src + T->off);
}
static void (*r_GOMP_task)(void (*)(void *), void *, void (*)(void *, void *), long, long, _Bool, unsigned, void **, int, void *);
void GOMP_task(void (*fn)(void *), void *data, void (*cpyfn)(void *, void *), long size, long align, _Bool ifc,
               unsigned flags, void **depend, int prio, void *detach) {
    RESOLVE(r_GOMP_task, "GOMP_task");
    thr *p = cur_chain();
    if (!g_threads_on || t_mpidepth > 0 || p->untracked || (flags & TASK_FLAG_DETACH)) {
        if (g_threads_on && (flags & TASK_FLAG_DETACH)) g_task_unfollowed = 1;
        r_GOMP_task(fn, data, cpyfn, size, align, ifc, flags, depend, prio, detach);
        return;
    }
    task *T = xcalloc(sizeof *T);
    T->c = thr_new(p, "task");
    snprintf(T->c->name, sizeof T->c->name, "%.120s~%d", p->name, p->ntasks++);
    sync_op(p); chain_start(T->c, &p->vc);          /* the creation: a release of the creator */
    tnode *n = cur_node();
    T->end = tclock_new(); T->R = t_region; T->fn = fn; T->cpyfn = cpyfn;
    tpreds pr = {NULL, 0, 0};
    IL(&g_symu);
    T->parent = n; n->refs++;
    T->tg = n->tg; if (T->tg) T->tg->refs++;
    T->phase = t_task ? t_task->phase : T->R ? T->R->bgen : 0;
    if ((flags & TASK_FLAG_DEPEND) && depend) deps_locked(n, depend, T->end, &pr);
    IU(&g_symu);
    T->pred = pr.v; T->npred = pr.n;
    if (align < 1) align = 1;
    long a = align > (long)sizeof(task *) ? align : (long)sizeof(task *);
    T->off = ((long)sizeof(task *) + align - 1) / align * align;
    char *raw = malloc(T->off + size + a);
    if (!raw) { fprintf(stderr, "stretto tracer: out of memory\n"); abort(); }
    char *blk = (char *)(((uintptr_t)raw + a - 1) / a * a);
    *(task **)blk = T;
    if (size > 0) memcpy(blk + T->off, data, size);
    tclock *end = T->end;
    IL(&g_symu); end->refs++; IU(&g_symu);
    task *saved_s = t_spawn; int saved_ran = t_spawn_ran;
    t_spawn = T; t_spawn_ran = 0;
    /* a replay starts the ready tasks in the trace's start order (STRETTO_PIN_TASKS); only the
       tasks of implicit tasks: libgomp 14.2 crashes in GOMP_taskwait when the children of an
       explicit task have different priorities (docs/threads.md, section 19) */
    int tp = t_task ? -1 : stretto_pin_task_priority(T->c->name);
    if (tp >= 0) { flags |= TASK_FLAG_PRIORITY; prio = tp; }
    r_GOMP_task(task_tramp, blk, cpyfn ? task_cpy : NULL, T->off + size, a, ifc, flags, depend, prio, detach);
    int ran = t_spawn_ran;
    t_spawn = saved_s; t_spawn_ran = saved_ran;
    free(raw);
    IL(&g_symu);
    if (ran) { long ka = sync_op(p); vc_acquire(p, &end->vc, ka); }   /* undeferred: the creator resumes after its end */
    tclock_put_locked(end);
    IU(&g_symu);
}
static void (*r_GOMP_taskwait)(void);
void GOMP_taskwait(void) {
    RESOLVE(r_GOMP_taskwait, "GOMP_taskwait");
    r_GOMP_taskwait();
    if (tracking() && t_node) { thr *c = cur_chain(); long ka = sync_op(c); IL(&g_symu); vc_acquire(c, &t_node->cacc, ka); IU(&g_symu); }
}
static void (*r_GOMP_taskwait_depend)(void **);
void GOMP_taskwait_depend(void **depend) {
    RESOLVE(r_GOMP_taskwait_depend, "GOMP_taskwait_depend");
    r_GOMP_taskwait_depend(depend);
    if (tracking() && t_node && depend) {
        thr *c = cur_chain(); long ka = sync_op(c);
        tpreds pr = {NULL, 0, 0};
        IL(&g_symu);
        deps_locked(t_node, depend, NULL, &pr);
        for (int i = 0; i < pr.n; i++) { vc_acquire(c, &pr.v[i]->vc, ka); tclock_put_locked(pr.v[i]); }
        IU(&g_symu);
        free(pr.v);
    }
}
static void (*r_GOMP_taskgroup_start)(void);
void GOMP_taskgroup_start(void) {
    RESOLVE(r_GOMP_taskgroup_start, "GOMP_taskgroup_start");
    r_GOMP_taskgroup_start();
    if (g_threads_on && !cur_chain()->untracked) {
        tnode *n = cur_node();
        tgroup *g = xcalloc(sizeof *g); g->refs = 1; vc_init(&g->acc);
        IL(&g_symu); g->up = n->tg; n->tg = g; IU(&g_symu);
    }
}
static void (*r_GOMP_taskgroup_end)(void);
void GOMP_taskgroup_end(void) {
    RESOLVE(r_GOMP_taskgroup_end, "GOMP_taskgroup_end");
    r_GOMP_taskgroup_end();
    if (g_threads_on && !cur_chain()->untracked && t_node && t_node->tg) {
        thr *c = cur_chain(); long ka = sync_op(c);
        IL(&g_symu);
        tgroup *g = t_node->tg;
        vc_acquire(c, &g->acc, ka);
        t_node->tg = g->up; g->up = NULL;
        tgroup_put_locked(g);
        IU(&g_symu);
    }
}

#define PAR_WRAP(name, NWS, PARAMS, ARGS) \
static void (*r_##name) PARAMS; \
void name PARAMS { RESOLVE(r_##name, #name); region *R = region_new(fn, data, NWS); void (*fn_)(void *) = omp_tramp; void *data_ = R; \
    { void (*fn)(void *) = fn_; void *data = data_; r_##name ARGS; } region_end(R); }
PAR_WRAP(GOMP_parallel, 0, (void (*fn)(void *), void *data, unsigned n, unsigned flags), (fn, data, n, flags))
PAR_WRAP(GOMP_parallel_sections, 1, (void (*fn)(void *), void *data, unsigned n, unsigned count, unsigned flags), (fn, data, n, count, flags))
PAR_WRAP(GOMP_parallel_loop_static, 1, (void (*fn)(void *), void *data, unsigned n, long s, long e, long i, long ch, unsigned flags), (fn, data, n, s, e, i, ch, flags))
PAR_WRAP(GOMP_parallel_loop_dynamic, 1, (void (*fn)(void *), void *data, unsigned n, long s, long e, long i, long ch, unsigned flags), (fn, data, n, s, e, i, ch, flags))
PAR_WRAP(GOMP_parallel_loop_guided, 1, (void (*fn)(void *), void *data, unsigned n, long s, long e, long i, long ch, unsigned flags), (fn, data, n, s, e, i, ch, flags))
PAR_WRAP(GOMP_parallel_loop_nonmonotonic_dynamic, 1, (void (*fn)(void *), void *data, unsigned n, long s, long e, long i, long ch, unsigned flags), (fn, data, n, s, e, i, ch, flags))
PAR_WRAP(GOMP_parallel_loop_nonmonotonic_guided, 1, (void (*fn)(void *), void *data, unsigned n, long s, long e, long i, long ch, unsigned flags), (fn, data, n, s, e, i, ch, flags))
PAR_WRAP(GOMP_parallel_loop_runtime, 1, (void (*fn)(void *), void *data, unsigned n, long s, long e, long i, unsigned flags), (fn, data, n, s, e, i, flags))
PAR_WRAP(GOMP_parallel_loop_nonmonotonic_runtime, 1, (void (*fn)(void *), void *data, unsigned n, long s, long e, long i, unsigned flags), (fn, data, n, s, e, i, flags))
PAR_WRAP(GOMP_parallel_loop_maybe_nonmonotonic_runtime, 1, (void (*fn)(void *), void *data, unsigned n, long s, long e, long i, unsigned flags), (fn, data, n, s, e, i, flags))
static unsigned (*r_GOMP_parallel_reductions)(void (*)(void *), void *, unsigned, unsigned);
unsigned GOMP_parallel_reductions(void (*fn)(void *), void *data, unsigned n, unsigned flags) {
    RESOLVE(r_GOMP_parallel_reductions, "GOMP_parallel_reductions");
    region *R = region_new(fn, data, 0);
    unsigned v = r_GOMP_parallel_reductions(omp_tramp, R, n, flags);
    region_end(R);
    return v;
}

#define BAR_WRAP(name, RT, RET) \
static RT (*r_##name)(void); \
RT name(void) { RESOLVE(r_##name, #name); if (!omp_tracking()) return r_##name(); \
    long k_; unsigned g = team_arrive(&k_); RT v RET r_##name(); team_depart(g, k_); return v; }
/* void and bool forms: the void ones keep a dummy */
static void (*r_GOMP_barrier)(void);
void GOMP_barrier(void) { RESOLVE(r_GOMP_barrier, "GOMP_barrier"); if (!omp_tracking()) { r_GOMP_barrier(); return; } long k_; unsigned g = team_arrive(&k_); r_GOMP_barrier(); team_depart(g, k_); }
static void (*r_GOMP_loop_end)(void);
void GOMP_loop_end(void) { RESOLVE(r_GOMP_loop_end, "GOMP_loop_end"); if (!omp_tracking()) { r_GOMP_loop_end(); return; } long k_; unsigned g = team_arrive(&k_); r_GOMP_loop_end(); team_depart(g, k_); }
static void (*r_GOMP_sections_end)(void);
void GOMP_sections_end(void) { RESOLVE(r_GOMP_sections_end, "GOMP_sections_end"); if (!omp_tracking()) { r_GOMP_sections_end(); return; } long k_; unsigned g = team_arrive(&k_); r_GOMP_sections_end(); team_depart(g, k_); }
BAR_WRAP(GOMP_barrier_cancel, _Bool, =)
BAR_WRAP(GOMP_loop_end_cancel, _Bool, =)
BAR_WRAP(GOMP_sections_end_cancel, _Bool, =)

static int g_crit_key, g_atomic_key;
/* critical sections, atomic regions and OpenMP locks are acquisitions as the POSIX locks are
   (acq_begin, acq_end, section "lock order"); SYNC follows the program's synchronisation */
#define LOCK_WRAP0(name, KEY, ACQ, SYNC) \
static void (*r_##name)(void); \
void name(void) { RESOLVE(r_##name, #name); \
    if (ACQ) { int t = tracking(), w = 0; long n = t ? acq_begin(KEY, 0, &w) : -1; r_##name(); if (t) { SYNC; acq_end(KEY, n, 1); } } \
    else { if (tracking()) SYNC; r_##name(); } }
LOCK_WRAP0(GOMP_critical_start, &g_crit_key, 1, sync_lock(&g_crit_key, 0))
LOCK_WRAP0(GOMP_critical_end, &g_crit_key, 0, sync_unlock(&g_crit_key))
LOCK_WRAP0(GOMP_atomic_start, &g_atomic_key, 1, sync_acquire(&g_atomic_key))
LOCK_WRAP0(GOMP_atomic_end, &g_atomic_key, 0, sync_release(&g_atomic_key))
static void (*r_GOMP_critical_name_start)(void **);
void GOMP_critical_name_start(void **p) {
    RESOLVE(r_GOMP_critical_name_start, "GOMP_critical_name_start");
    int t = tracking(), w = 0; long n = t ? acq_begin(p, 0, &w) : -1;
    r_GOMP_critical_name_start(p);
    if (t) { sync_lock(p, 0); acq_end(p, n, 1); }
}
static void (*r_GOMP_critical_name_end)(void **);
void GOMP_critical_name_end(void **p) { RESOLVE(r_GOMP_critical_name_end, "GOMP_critical_name_end"); if (tracking()) sync_unlock(p); r_GOMP_critical_name_end(p); }
static void (*r_GOMP_ordered_start)(void);
void GOMP_ordered_start(void) { RESOLVE(r_GOMP_ordered_start, "GOMP_ordered_start"); r_GOMP_ordered_start(); if (omp_tracking()) { thr *c = cur_chain(); long ka = sync_op(c); IL(&g_symu); vc_acquire(c, &t_region->ordvc, ka); IU(&g_symu); } }
static void (*r_GOMP_ordered_end)(void);
void GOMP_ordered_end(void) { RESOLVE(r_GOMP_ordered_end, "GOMP_ordered_end"); if (omp_tracking()) { thr *c = cur_chain(); sync_op(c); IL(&g_symu); vc_join(&t_region->ordvc, &c->vc); IU(&g_symu); } r_GOMP_ordered_end(); }

/* OpenMP locks, by the lock's address (omp_lock_t and omp_nest_lock_t, OMP_3.0) */
#define OLOCK(name, ACQ, SYNC) \
static void (*r_##name)(void *); \
void name(void *l) { RESOLVE(r_##name, #name); \
    if (ACQ) { int t = tracking(), w = 0; long n = t ? acq_begin(l, 0, &w) : -1; r_##name(l); if (t) { SYNC; acq_end(l, n, 1); } } \
    else { if (tracking()) SYNC; r_##name(l); } }
OLOCK(omp_set_lock, 1, sync_lock(l, 0))
OLOCK(omp_unset_lock, 0, sync_unlock(l))
OLOCK(omp_set_nest_lock, 1, sync_lock(l, 1))
OLOCK(omp_unset_nest_lock, 0, sync_unlock(l))
/* a test that succeeded in the trace takes the lock in a replay (omp_set_*: the nesting count of
   a nest lock is then 1, since the trace's acquisition before it was another chain's) */
#define OTEST(name, SET, HARD) \
static int (*r_##name)(void *); static void (*rs_##name)(void *); \
int name(void *l) { RESOLVE(r_##name, #name); int t = tracking(), w = 0; long n = t ? acq_begin(l, 1, &w) : -1, v; \
    if (w == STRETTO_LOCK_FAIL) v = 0; \
    else if (w == STRETTO_LOCK_BLOCK) { RESOLVE(rs_##name, SET); rs_##name(l); v = 1; } \
    else v = r_##name(l); \
    if (t) { if (v) sync_lock(l, HARD); acq_end(l, n, v != 0); } return v; }
OTEST(omp_test_lock, "omp_set_lock", 0)
OTEST(omp_test_nest_lock, "omp_set_nest_lock", 1)
#define ORENEW(name) \
static void (*r_##name)(void *); \
void name(void *l) { RESOLVE(r_##name, #name); acq_renew(l); r_##name(l); }
ORENEW(omp_init_lock)
ORENEW(omp_destroy_lock)
ORENEW(omp_init_nest_lock)
ORENEW(omp_destroy_nest_lock)

/* Dynamic work sharing: which thread gets which chunk, section or single is decided by the order
   of these calls, kept as a read-modify-write of the work share's clock (after the call: an
   approximation of their order that only adds edges). */
/* A single construct is won by the thread that calls first: an acquisition of the work share,
   whose sync log entry says " l" for a thread that lost (the replay's lock gates let the
   trace's winner call first, so that the tasks it creates are named after the same chain). */
static _Bool (*r_GOMP_single_start)(void);
_Bool GOMP_single_start(void) {
    RESOLVE(r_GOMP_single_start, "GOMP_single_start");
    int t = omp_tracking(), w = 0;
    const void *key = t ? ws_clock(t_region, t_wsidx + 1) : NULL;
    long n = t ? acq_begin(key, 0, &w) : -1;
    _Bool v = r_GOMP_single_start();
    ws_rmw(1);
    if (t) {
        if (__atomic_load_n(&g_sync, __ATOMIC_RELAXED)) acq_log(key, cur_chain(), n, v ? "" : " l");
        if (g_lockgates) stretto_pin_locked(n, 1);
    }
    return v;
}
static unsigned (*r_GOMP_sections_start)(unsigned);
unsigned GOMP_sections_start(unsigned n) { RESOLVE(r_GOMP_sections_start, "GOMP_sections_start"); unsigned v = r_GOMP_sections_start(n); ws_rmw(1); return v; }
static unsigned (*r_GOMP_sections2_start)(unsigned, uintptr_t *, void **);
unsigned GOMP_sections2_start(unsigned n, uintptr_t *red, void **mem) { RESOLVE(r_GOMP_sections2_start, "GOMP_sections2_start"); unsigned v = r_GOMP_sections2_start(n, red, mem); ws_rmw(1); return v; }
static unsigned (*r_GOMP_sections_next)(void);
unsigned GOMP_sections_next(void) { RESOLVE(r_GOMP_sections_next, "GOMP_sections_next"); unsigned v = r_GOMP_sections_next(); ws_rmw(0); return v; }
#define LOOP_START_CH(name) \
static _Bool (*r_##name)(long, long, long, long, long *, long *); \
_Bool name(long s, long e, long i, long ch, long *is, long *ie) { RESOLVE(r_##name, #name); _Bool v = r_##name(s, e, i, ch, is, ie); ws_rmw(1); return v; }
#define LOOP_START_RT(name) \
static _Bool (*r_##name)(long, long, long, long *, long *); \
_Bool name(long s, long e, long i, long *is, long *ie) { RESOLVE(r_##name, #name); _Bool v = r_##name(s, e, i, is, ie); ws_rmw(1); return v; }
#define LOOP_NEXT(name) \
static _Bool (*r_##name)(long *, long *); \
_Bool name(long *is, long *ie) { RESOLVE(r_##name, #name); _Bool v = r_##name(is, ie); ws_rmw(0); return v; }
LOOP_START_CH(GOMP_loop_dynamic_start)
LOOP_START_CH(GOMP_loop_guided_start)
LOOP_START_CH(GOMP_loop_nonmonotonic_dynamic_start)
LOOP_START_CH(GOMP_loop_nonmonotonic_guided_start)
LOOP_START_RT(GOMP_loop_runtime_start)
LOOP_START_RT(GOMP_loop_nonmonotonic_runtime_start)
LOOP_START_RT(GOMP_loop_maybe_nonmonotonic_runtime_start)
LOOP_NEXT(GOMP_loop_dynamic_next)
LOOP_NEXT(GOMP_loop_guided_next)
LOOP_NEXT(GOMP_loop_runtime_next)
LOOP_NEXT(GOMP_loop_nonmonotonic_dynamic_next)
LOOP_NEXT(GOMP_loop_nonmonotonic_guided_next)
LOOP_NEXT(GOMP_loop_nonmonotonic_runtime_next)
LOOP_NEXT(GOMP_loop_maybe_nonmonotonic_runtime_next)
static _Bool (*r_GOMP_loop_start)(long, long, long, long, long, long *, long *, uintptr_t *, void **);
_Bool GOMP_loop_start(long s, long e, long i, long sched, long ch, long *is, long *ie, uintptr_t *red, void **mem) {
    RESOLVE(r_GOMP_loop_start, "GOMP_loop_start");
    _Bool v = r_GOMP_loop_start(s, e, i, sched, ch, is, ie, red, mem); ws_rmw(1); return v;
}
#endif /* STRETTO_PIN_ONLY */
