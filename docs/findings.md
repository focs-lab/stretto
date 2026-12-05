# Findings

One ledger of everything the bug hunts found: real bugs, latent bugs, sites shown safe, and
defects of the tool itself. Each entry says where its evidence lives. Measured numbers of the
cases that are experiments of this repository are in [results.md](results.md) (generated).
Updated with every finding.

## Real bugs, predicted from clean runs and confirmed by forced replay

| Bug | Class, consequence | How found | Evidence | Upstream |
|---|---|---|---|---|
| HYPRE 2.10.1 ParaSails, two exchanges share tag 222 | probe takes another exchange's request; hang | documented (fixed in 2.11.0) | E5c, `experiments/hypre` | fixed |
| NPB MG 2.4.1, message of another grid level | wildcard receive; wrong numbers | documented (fixed in 3.2.1) | E5d, `experiments/npbmg` | fixed |
| deal.II 9.3.0-rc1, probe takes the next call's message | probe; wrong values | documented | E5e, `experiments/dealii` | fixed |
| deal.II NBX, issue 8929 (pre-fix 2c1b27fb) | failed `Iprobe` of call k could see call k+1's message; wrong answers | documented; reached by flag flips | E5g, E5i, `experiments/dealii8929` | fixed (f9ea3396) |
| Cabana, before PR 835 | hang | documented | E5g, `experiments/cabana` | fixed |
| stempy 3.3.5 | deserialisation exception | documented | E5g, `experiments/stempy` | fixed |
| MFEM 3.3.2, group rows | abort (truncation) or wrong groups | documented | E5g, `experiments/mfem332` | fixed |
| LAMMPS, before March 2017 | deadlock without eager buffering | documented | E5g, `experiments/lammps` | fixed |
| deal.II 9.3.0 `FETools::extrapolate`, every `Isend` of a round from one buffer | buffer guard: writes to pending send buffers (40-248 B), predicted to change messages below their size; with the eager limit forced below, 10 of 10 runs of the shipped test fail its check, 0 of 10 at it and 0 with the fix | documented (PR 13206), latent at default eager limits | `experiments/dealii13206` | fixed (b3b2b97) |
| **HYPRE 3.2.0 ParaSails, all pattern levels share tag 221** | probe takes the next level's request; hang | new, Oct 2026 | E5f, `experiments/hypre3` | report drafted |
| **SuperLU_DIST 9.3.1, 3D solve, barrier commented out (79644321)** | L-solve takes a U-solve message on reducible matrices; hang or wrong x | new, Oct 2026 | E5h, `experiments/superlu3d` | report drafted |
| **Quantum ESPRESSO develop `elph_prt`, tags independent of spin** | ionode's receives take the other spin's data (LSDA, npool >= 3); wrong printed table | new, Oct 2026 | E5h, `experiments/qeelph` | report drafted |
| **Zoltan (Trilinos 6c620af) `Zoltan_Comm_Exchange_Sizes`, RCB/RIB binary exchanges: blocking sends before receives** | the observed run deadlocks without buffering (4-byte sizes, reductions up to 72 B); with Open MPI's eager limit forced to 0 payload bytes 30 of 30 runs of six suite inputs hang, 0 of 70 with the fix | new, Dec 2026, blind scan (observed `2-buffering` in 258 of 293 calls), latent at default eager limits | `experiments/zoltan` | report drafted |
| **LAMMPS develop 298d749 `RCB::compute` (rcb.cpp:519-524, :577-580, and `compute_old`): each rank's blocking `MPI_Send` of its count to its partner before its receive** | the observed run deadlocks without buffering (4-byte counts); with Open MPI's eager limit forced to 0 payload bytes 25 of 25 runs of five shipped examples (`balance`, `grid`) hang, every rank in `MPI_Send` at :519; 0 of 25 with the fix, output unchanged | new, Dec 2026, blind scan (observed `2-buffering` in every traced RCB run), latent at default eager limits; same class as LAMMPS's own 2017 `Irregular` fix | `experiments/lammps-suite` | report drafted |
| **StarPU e736b00 (and master 105c052) StarPU-MPI `_starpu_mpi_mpi_handle_request_termination` (starpu_mpi_mpi.c:952): the communication thread waits (`MPI_Wait`) for a send's envelope once its data completed** | when the MPI buffers the data but not the 32-byte envelope, the communication threads wait for each other's envelopes and every rank hangs; with Open MPI's eager limit at 16 or 24 payload bytes 20 of 20 runs of the shipped `early_request` hang (all four ranks in that `MPI_Wait`), 0 of 40 with the fix, 0 at 0 bytes and at the defaults | new, Dec 2026, observed `2-buffering` of the 2 Nov blind scan, wrongly called a false alarm then, kept by the poll fix of 3 Dec; latent at default eager limits | `experiments/starpu`, `experiments/poll-recheck` | report drafted |
| **SPARTA dc8edf9 (master) `Irregular::create_procs`, `create_data_uniform(_grouped)`, `create_data_variable`, `augment_data_uniform` (irregular.cpp:174, 330, 502, 664, 754), and `RCB::compute` (rcb.cpp:492-497, 555-558): blocking `MPI_Send` of counts before the receives** | the observed run deadlocks without buffering (4-byte counts), at start-up (`Grid::acquire_ghosts`); with Open MPI's eager limit forced to 0 payload bytes 15 of 15 runs of five shipped examples hang, every rank in `MPI_Send` at irregular.cpp:330; 0 of 15 with the fix, output unchanged | new, Dec 2026, blind scan (observed `2-buffering` in 27 of 29 runs); the code LAMMPS fixed in 2017, never ported; latent at default eager limits | `experiments/sparta` | report drafted |
| **SPPARKS fb933dd (master) `Irregular::create_data` (irregular.cpp:186/197), used by `dump_modify ... sort`: blocking `MPI_Send` of counts before `MPI_Recv(ANY_SOURCE)`** | the observed run deadlocks without buffering (4-byte counts) at the first sorted dump; with Open MPI's eager limit forced to 0 payload bytes 15 of 15 runs of three shipped examples with a sorted dump hang, every rank in `MPI_Send` at irregular.cpp:186; 9 of 9 pass without the sort; 0 of 15 hang with the fix, output unchanged | new, Dec 2026, targeted after SPARTA (not blind: same code by `grep`); latent at default eager limits | `experiments/sparta` | report drafted |
| **LIGGGHTS-PUBLIC 3d5c00f (master) `Irregular::create_data` (irregular.cpp:599/610), used by `dump_modify ... sort`, and `create_atom` (:378/389): the same** | as SPPARKS: 15 of 15 runs of three tutorials with a sorted dump hang at 0 eager bytes (`SortBuffer::sort`), 9 of 9 pass without the sort, 0 of 15 with the fix, output unchanged | new, Dec 2026, targeted after SPARTA (not blind); `create_atom` not reached by any traced run | `experiments/sparta` | report drafted |
| **Zoltan2 (Trilinos develop 6459926) `Zoltan2_Directory_Comm::exchange_sizes` (Zoltan2_Directory_Comm.cpp:1602): blocking `Teuchos::send` of sizes before the receives, Zoltan's `Comm_Exchange_Sizes` ported** | the observed run deadlocks without buffering (4-byte sizes) when a `Zoltan2_Directory` with variable-size data is updated (graph and part-weight metrics, task mapping); with Open MPI's eager limit forced to 0 payload bytes 12 of 12 runs of four tests hang, every rank in `MPI_Send` at :1602, and three more after Zoltan's own exchange is fixed; 0 of 24 with both fixes, Zoltan2's ctest 142 of 142 | new, Dec 2026, blind scan (observed `2-buffering` in 7 of 243 launches); latent at default eager limits | `experiments/trilinos` | report drafted |
| PETSc 3.26, `-pc_hypre_parasails_nlevels` ignored without `_thresh` | option handling (not a race); found while reproducing HYPRE 3.2.0 | by reading | none needed (deterministic) | report drafted |

The four drafted reports were reproduced on 29 Oct 2026 from their text alone, on the then
current heads and without this tool. QE shows in plain runs (23 and 30 of 40 wrong tables, with
MPICH and with Open MPI). SuperLU_DIST and HYPRE show only with a demonstration patch that
delays one message (20 of 20 hang in every setting, 0 of 20 with the fix). Plain runs of both
never failed on one node (0 of 80 and 0 of 160).

## Latent bugs: real, but reached only by a driver over the public API

No shipped caller reaches them, so they count apart from the bugs above. Drivers, fixes, scripts
and compact result tables: [experiments/latent](../experiments/latent/README.md).

| Bug | Evidence (driver written for the hunt; `experiments/latent`) | Why no shipped caller hits it |
|---|---|---|
| OpenFOAM ESI develop 68a81857c, `Pstream::exchange(Map)`: NBX with a constant default tag; two calls in a row mix their messages | 39 of 39 clean traces predict it; 434 of 434 replays print wrong data, 429 of them with a correct control; plain and delayed stress 1 of 320; `nbx.tuning=1` removes it; 100 calls a run, 4 ranks: 12 of 20 plain runs wrong, then abort, 0 of 20 with `nbx.tuning=1` or with it the default (30 Oct) | the only in-tree caller (Test-parallel-chunks, with `nbx.min=2`) checks nothing; snappyHexMesh tutorials traced with `pbufs.tuning=1` have no cross-call alternative. The 2024 issue 3238 was the same class at call sites; report drafted 30 Oct, not sent |
| libsc 6928417 `sc_notify_payload_nbx`: fixed tag, nothing orders calls | 22 of 22 clean traces predict it; 372 of 372 replays wrong; plain stress 22-24 of 40 wrong; 100 calls a run: 20 of 20 plain runs wrong, 0 of 20 with a barrier (30 Oct) | NBX is opt-in; the default type PEX is safe; report (one for the three libsc rows) drafted 30 Oct, not sent |
| libsc `sc_notify_recursive_nary`: per-level tags reused by the next call | 20 of 20 clean traces; 80 of 80 replays wrong, then abort or SEGV; 100 calls a run: 19 of 20 plain runs wrong, 0 of 20 with a barrier | opt-in; p4est callers put a collective between calls; report drafted 30 Oct, not sent |
| libsc `sc_notify_payloadv_nbx`: sends tag NBXV, probes tag NBX | deterministic hang, 20 of 20 (not a race; found by reading); 0 of 20 with the right tag | opt-in, `sorted=0` only; report drafted 30 Oct, not sent |
| Swift/T ADLB 4b3882d `xlb_poll`: `Iprobe(ANY, ANY)` can take SYNC_SUB, which has no handler | 20 of 20 clean traces; 40 of 40 replays abort the server; stress 0 of 290 | STC-compiled Swift uses short subscripts; only the C API or hand-written Tcl rules reach it |

## Sites shown safe

| Site | Why safe | How shown |
|---|---|---|
| hypre 3.2.0 `hypre_LocateAssumedPartition` (MGR) | `MPI_Scan` then `Bcast` from the last rank order consecutive calls | traced: 31 alternatives, all within one call |
| dune-common `IndicesSyncer::sync` | two `MPI_Allreduce` (dune-istl matrixhierarchy.hh) separate the syncs | traced `pamgtest`: 460 alternatives, 0 across syncs, 30 replays correct |
| PETSc 3.26 own wildcard sites | - | 480 replays benign |
| MFEM 4.10 | - | 160 replays: 150 benign, 10 inconclusive (ex15p hex) |
| deal.II 9.8.0 | - | 8 419 alternatives, all within one exchange; 120 replays benign |
| openfpm_vcluster, code_saturne, KaHIP | GPU-only clash; NBX never selected; not an NBX between calls | reading |
| MFEM master d259866 `ParFiniteElementSpace::OrderPropagation` (pfespace.cpp:3704-3751): a real race, benign | the barrier orders the Isends, not their delivery, so the `Iprobe(ANY)` drain can miss an order message, which the second drain drops; the fixpoint loop (fespace.cpp:3249) resends it | shipped miniapp `phpref -dim 2 -n 100`, np 4: ~900 flag-flip alternatives per trace; 46 of 46 replays and 10 of 10 at np 8 (3D) correct; the race also occurred unforced in 2 controls |
| GA bd1149f ComEx `mpi-pt` progress thread, `MPI_Recv(ANY_SOURCE)` of request headers (comex.c:2445) and the put handler's named data receive (:2564) | each handler receives the rest of a request from its sender by name, replies go on another communicator, a fence is acknowledged after the sender's earlier requests; requests of different ranks are unordered in GA's model | blind scan: steals in every test with remote traffic; read after the pre-registration; 74 of 74 forced replays pass like their controls |
| GA bd1149f `threadsafec`, the main threads' reply receives (comex.c:4027, 4102, 3937) | GA's own mutex holds each request with its preposted reply receive, so replies from a node arrive in the order of the receives | no candidate at L1; at L1+L 12 800 candidates in 12 traces, all rejected (`targeted.csv`) |
| Smilei 61aa917 patch exchanges of fields and particles (`Patch::initExchange`, `initSumField`, `exchNbrOfParticles`, Patch.cpp; OpenMP threads post and complete them) | every tag is the sender patch's Hilbert index, a direction digit and a field digit in decimal (`buildtag`, Patch.h:485-502), distinct among the exchanges in flight between two ranks (fields sharing a digit go one after another); receives name source and tag; the phases are separated by the barriers of their `omp for` loops | blind scan: 408 complete traces of 82 benchmarks (Open MPI) and 54 (MPICH), 4 ranks of 2 threads: no alternative at L1, no wildcard or probe |
| Athena++ 053bc73 boundary and AMR exchanges and the FFT remap (`remap_3d.cpp:109`, `MPI_Waitany`) | tags pack the destination block's local id with the buffer and physics (`CreateBvalsMPITag`) or the child offsets (`CreateAMRMPITag`), distinct among messages in flight; every remap receive has its own buffer and output offset, so the `Waitany` order is free; the `MPI_Iprobe(ANY, ANY)` calls only push progress | blind scan, 2 threads per rank: no finding but 408 `waitany-order` per 4-rank `fft` trace; read after the pre-registration |
| MADNESS 64eaf80 active-message server, 128 preposted `Irecv(ANY_SOURCE, 1023)` (`RmiTask::post_recv_buf`, worldrmi.cc:203), posted by the main thread and reposted by the server thread | ordered messages carry a per-destination counter stamped under the RMI mutex around the send, and the server runs them in counter order per source whatever the buffer (`process_some`, worldrmi.cc:60-180); unordered ones promise no order; fences count messages | blind scan, 4 ranks, atomics recorded: steals in every 4-rank trace with traffic (2-65 per trace; 253 206 candidates in 30 traces cut short, 1 274 of a sample of 3 000 accepted); read after the pre-registration; forced replays inconclusive (the pool's lock order is the schedule's) |
| StarPU e736b00 StarPU-MPI's envelope receive, `Irecv(ANY_SOURCE, envelope tag)` (`_starpu_mpi_comm_post_recv`, starpu_mpi_comm.c:157), with and without workers posting sends | each envelope is answered by a data receive that names its source, posted before the next envelope is taken (early data included, starpu_mpi_mpi.c:1300-1310); a sender posts envelope and data under one mutex whichever thread sends | blind scan, 86 tests, 4 ranks, three modes: steals in 14 tests (1-347 per trace); read after the pre-registration; forced replays inconclusive (startup lock order) |
| DOLFINx a7b1840 NBX and PCX consensus (`compute_graph_edges_nbx`, `_pcx`, MPI.cpp:103-290): wildcard listeners and receives of in-edges | the result is the set of senders, whatever their order (documented as unordered); a listener whose cancel fails is recorded as an in-edge of its call (MPI.cpp:271-287) | hunt of 1 Dec: 104 analysed traces of the unit tests and three demos, 12 306 alternatives, all within one exchange; 30 of 30 forced replays pass like their controls; read after the pre-registration |
| AMReX 1dfb2b7 particle handshake (`doHandShakeReduceScatter`, AMReX_ParticleCommunication.cpp:378), `SpMatrix` wildcard probes (`prepare_comm_mv`, `startComm_tr`, AMReX_SpMatrix.H:2263, :1517), `VisMF::Read`'s scheduler (AMReX_VisMF.cpp:2046-2053) | counts and requests taken from any source are stored by source; every call takes a fresh tag (`ParallelDescriptor::SeqNum`) | blind scan of 1 Dec, 159 tests, 2 and 4 ranks of 2 threads, 954 runs: 75 804 probe and 17 586 receive alternatives, all within one exchange; 33 of 33 forced replays finish like their controls; read after the pre-registration |
| Zoltan (Trilinos 6c620af) `Zoltan_Comm_Invert_Map` (comm_invert_map.c:142), wildcard `Irecv` of message lengths | lengths are stored with their status's source; the receives are posted before the sends, and collectives open every call | blind scan of 1 Dec, 289 calls, 233 823 alternatives, all within one exchange in the 125 traces kept; read after the pre-registration |
| MUMPS 5.9.2 solve dispatcher, `Iprobe(ANY_SOURCE, ANY_TAG)` then receive by status (dsol_bwd_aux.F:1043, dsol_fwd_aux.F:1095); `GatherSol` and `ScatterRhsI` receives from any source (dsol_c.F:1474, :2210, :2239) | each message is dispatched on its tag and names its node and rows; `TERMBWD` is counted per sender and FIFO keeps a sender's nodes ahead of it; the scatter answers the status's source | blind scan of 3 Dec, 54 runs, MPICH: 2 014 alternatives and flips, 166 across tags, all of one phase; 20 of 40 forced replays finish with the control's solution, 19 misapply their probe pins (inconclusive); read after the pre-registration |
| KaHIP 2b60f22 ParHIP ghost-node exchange (`receive_messages_of_neighbors`, parallel_graph_access.h:1037), contraction and projection exchanges (parallel_contraction.cpp:121, parallel_projection.cpp:128, :168), evolutionary exchanger (exchanger.cpp:252, :292) | a tag per round or per exchange; messages applied by global id or stored by source; the exchanger has a communicator of its own (`MPI_Comm_dup`, kaHIP_interface_mpi.cpp:67) | blind scan of 3 Dec, 86 runs: 548 670 alternatives, all between the same two collectives; 24 of 24 forced replays of `parhip` keep the control's edge cut; read after the pre-registration |
| hypre 5249ac9 `hypre_DataExchangeList` contact probe (exchange_data.c:324, :413) and `hypre_LocateAssumedPartition` (par_csr_assumed_part.c:259) | contacts received and answered by source; a call ends with the root's termination sweep; consecutive calls take different `rnum`s (tags 1000k), or contact only the root, which leaves first | blind scan of 3 Dec, 862 runs of the regression suite: 772 690 findings, all within one call in the 811 kept traces (`dex_calls.py`); read after the pre-registration |
| SuperLU_DIST cbe6fa1 2D solve, `MPI_Recv(ANY_SOURCE, ANY_TAG)` loops of the L- and U-solve (pdgstrs.c:2328, :3021 and the s, z copies) | counted, dispatched on the tag, placed by the block number each message carries; an `MPI_Barrier` between the phases (:2533) | blind scan of 3 Dec, 147 tests: 371 945 alternatives in 17 runs, none across phases; 30 of 30 forced replays finish like their controls; read after the pre-registration |
| SLATE 878439b `ttmqr` (internal_ttmqr.cc:155-189): a freed tile `Isend`, then an `Irecv` into the same tile | the two are not ordered (the program cannot know when a freed send ends), but the peer sends the tile back only after receiving it, so the first transfer ends before the second starts at every eager threshold | `geqrf` tester traced with buffer ranges (`STRETTO_BUFS=1`, 2x2, 4 threads): 84 such pairs, all harmless (docs/model.md section 7) |

The 26 Oct screen of 70 codes, and the 29 Oct screen of ~85 more (deal.II master, PETSc main,
MOOSE, runtimes, climate, CFD, MD and electronic-structure codes), with their safe lists: kept
with the hunt notes, outside this repository.

## Defects and limits of the tool found by the hunts

- Failed polls were out of reach (NBX races sit at an `Iprobe` that returned no message): flag
  flips since 27 Oct 2026. Flips were not forced in replays and were named by a timing-dependent
  segment: fixed 28 Oct (d582a71, 14b6221).
- A trace whose receives are cancelled at shutdown and never completed (ADLB) is reported
  degraded and predicts nothing; the hunt stripped the trailing cancel records. Fixed 29 Oct:
  the tracer records the cancel's outcome at a free and at `MPI_Finalize`, and a receive whose
  cancel succeeded is modelled, posted until its cancel (docs/model.md, cancellation). Swift/T
  traces, unfiltered: 8 of 8 complete, 20 syncsub alternatives each, 8 of 8 replays abort the
  server, their controls correct.
- A flag flip cannot be pinned when one rank has two wildcard-probe sites with different tags
  under one call-site identity: the pin library counts the rank's wildcard probes together, the
  two tags interleave differently in the replay, and the pin lands on the other probe (VTK 9.7
  `vtkPLagrangianParticleTracker`, tags 622 and 624: 40 of 40 replays misapplied). Fixed 29 Oct:
  a probe pin names its envelope's ordinal, a flip pin counts its envelope's probes.
- `horizon_pins` returned no pins for unflips and test flips, so the hunts replayed them with a
  pin of their own. Fixed 29 Oct (`replay_sample.py --flips` samples them too).
- Analysis time: a SuperLU_DIST ABglobal trace of 7 403 events took 1 072 s, 95% of it in the
  generic check of 431 steals at nonblocking receives at each of 57 breakpoints. Fixed 29 Oct:
  such profiles share their closures and graph searches between thresholds
  (`feasible.check_profile`); 24 s, the same report in 3 033 comparisons (NPB MG at 32 processes,
  under load, 2 203 s to 823 s).
- Alternatives that need two changed matches are not predicted (HDF5 ph5diff 1.8.9). Assessed 29
  Oct, not pursued: the ph5diff hang needs a flip and then a probe on the same rank beyond its
  horizon, which no two-change search over the trace's calls can express, and no other known
  case needs two changes.
- Treating every collective as a barrier changes no finding (0 of 115 MBI, 0 of 396 MBB): the
  minimal synchronisation of collectives is not an advantage on these corpora.
- Several threads (milestone A, [threads.md](threads.md) §9): the L1 check did not finish on
  the 1 024-iteration MPICH `mt_*` traces (`mt_isendirecv`, 24 702 records, over 50 min): a
  quadratic enumeration and 2 * 10^7 orientation edges per graph, for 32 700 alternatives. Fixed
  for receive alternatives 29 Oct (§10: 286 s, 159 s and 55 s for the three receive tests); the
  probe tests' 16 400 probe alternatives per trace still go to the generic check at 45 s each,
  so those four traces do not finish. Open. The tracer's issue lock hides
  a crash: untraced, `mt_probe` and `mt_iprobe` abort in their racy phase (MPI_ERR_COUNT, 3 of 3
  runs), traced never; the report names the race, not the crash. The tracer can crash in
  `PMPI_Comm_group` on a freed communicator (CorrBench `task_comm_free`, 1 of 2 runs; older than
  the thread work). Open.
- Replays of several threads (milestone C, [threads.md](threads.md) §11): chain pins name a
  receive by its thread's ordinal, which a pool of worker threads does not keep from run to run
  (HDF5 Subfiling: every replay and control diverged). Fixed 30 Oct (milestone E, §14): the
  tracer records the lock order (`STRETTO_SYNC_ORDER=1`) and the replay gates it, so a chain's
  ordinals name the trace's work; on idioms 44 and 45 (a worker pool, tasks taking roles under
  a lock) 10 of 10 replays confirmed against 0 of 10 without lock gates, whose replays
  included 3 wrong refutations. Alternatives across HDF5's pools of two files (an atomic flag
  orders them; over-predictions) closed 1 Nov by recording atomics (§17). SLATE replays that
  needed more threads than the trace's team (P-T7; on 31 Oct teams of 8 and of 16 still starved in
  8 of 28 SLATE replays, §16): since 2 Nov (§19) a gate that stays closed while nothing on its rank
  moves gives way, tasks start in the trace's order, and the control follows the run beyond the
  horizon; at the trace's 4 threads 0 of 14 replays starve (13 of 14 before), 14 of 14 controls
  come out right (9 of 14 without the part beyond the horizon), and 7 of 14 replays are confirmed
  (0 before). Still open: the tasks of tasks get no priority (libgomp 14.2 crashes in
  `GOMP_taskwait` when an explicit task's children have different priorities), so gates still
  give way there, and a replay whose gate gave way may synchronise otherwise than its trace.
  Gating every concurrent pair instead of the reordered ones timed out on the same pools; fixed
  30 Oct. The reduced orientation edges shared one cache between receive and send views and ended
  the analysis of a Uintah trace; fixed 30 Oct (84 multithreaded reports unchanged).
  Records of chains other than a rank's first had no call site (`Trace.site_of` looked the
  process's site ids up under the chain), so `stretto sites` and the report's grouping missed
  worker threads' records; found on Uintah's ARCHES traces, fixed 30 Oct.
- Replay harness on the races of milestone F (30-31 Oct, [threads.md](threads.md) §16): a
  handed-off receive was judged by its posting chain's cut (fixed, `test_confirm.Handoffs`);
  the tracer posted a `Sendrecv`'s send and receive under one hold of its issue lock, so no
  replay could swap two threads' `Sendrecv`s (PaRSEC; fixed: a gate that holds the receive back
  splits them, idiom 47); a replay that aborted on a misapplied pin hung at a lock gate inside
  Open MPI's abort and read as a gate timeout (DLA-Future; fixed).
- Replay harness, 2 Nov ([threads.md](threads.md) §19): a lock taken before a send that the
  horizon issues without completing it lay outside the horizon, so idiom 22's mutex was not gated
  (fixed); a gate that gave way inside a predicted lock-order deadlock released a chain the
  deadlock keeps waiting (24 of the 27 `ThreadLevel_serialized` replays that finished; fixed: a
  replay of a predicted hang keeps its gates); L1+L findings could not be replayed at all (built:
  the schedule's lock order, 71 of 108 replays confirmed); replays of an instrumented program are
  judged diverged by the order of its atomics (PaRSEC: 60 of 60 replays and controls; open, no
  cheap remedy).
- MPI inside OpenMP tasks (SLATE, 30 Oct): every trace with messages was degraded
  `threads-tasks`, and with it the observed thread classes were skipped, so the traces of runs
  in which SLATE's tag race happened reported nothing; `experiments/slate/overlap.py` located the
  race without happens-before. Fixed 30 Oct (milestone D, [threads.md](threads.md) §12): explicit
  tasks are chains ordered by creation, dependences, taskwait, taskgroup and team barriers
  (libgomp's entry points: its runtime has no OMPT), and the race is an L1 concurrent swap or
  steal; still degraded: `taskloop` and detached tasks, and requests completed by another task
  (`threads-handoff`, 8 of SLATE's 39 tester routines in the run with lock events, 9 before;
  some of them may be the handle-reuse defect below). A premise is added (P-T7): the tasks an
  alternative keeps in progress at once must fit the team's threads. The tracer aborted traced
  SLATE `gelqf` and `geqrf` runs (17 and 11 of 20) with `MPI_ERR_TYPE` in its own
  `MPI_Get_count`: SLATE frees a pending receive's datatype (allowed), the library releases it
  when the receive completes, and the tracer then asked about the freed handle (confirmed with a
  diagnostic build). Fixed 30 Oct: the count comes from the type's size at the posting; 20 of 20
  traced runs each pass (idiom 33). SLATE's task threads appeared as untracked chains named `u`;
  fixed with the task chains. Replays of task alternatives diverged (SLATE's tasks take locks
  whose order varies; a gated task holds its thread); with the lock order replayed and a team of
  8 (§14) 15 of 18 replays took their pins. Open: the observed matching of wrong traced 2x2 runs
  is judged infeasible (`2-buffering`, observed; 4 of 13 in the remeasurement of 30 Oct, 1 of 5
  before), not diagnosed. Open, found in that remeasurement: the tracer misnames a request whose
  handle MPI freed in one thread's wait and gave to another thread's new request before the
  first wrapper dropped it (`req_find_locked` returns the oldest entry of the handle); the trace
  is then degraded `threads-handoff` (2 of 35 SLATE cell traces, 1 of 5 diagnostic runs;
  experiments/slate/README.md).
- Lock order (milestone A, [threads.md](threads.md) §9): an alternative that needs two critical
  sections of one lock in the other order was never predicted (CorrBench `deadlock_probe`,
  `two_collectives_8`, `_9`). Fixed 30 Oct (level L1+L, §13, under premise P-T8); checked against
  a new exhaustive explorer of threaded programs with locks (E6 for threads: 6 000 random programs,
  no unsound claim). Found on the way: L1 of several threads accepted a receive taking a message
  while an earlier one of its channel waited for a receive beyond its thread's cut (1 random
  program of 3 000); fixed, which narrows 22 findings of three MPICH `mt_*` traces to B = 0. The
  tracer hung every OpenMP idiom in `MPI_Init_thread` under MPICH once its chain structure grew:
  UCX's memory hooks take a lock whose wrapper allocated the chain again inside the allocation;
  fixed. Main's analysis reads the new `locks` side records as calls (spurious
  `2-thread-finalize`): traces with lock events need this analysis.
- Task runtimes other than OpenMP (30 Oct, DLA-Future on pika, PaRSEC): not followed. pika runs
  tasks as user-level threads on worker pthreads (a chain is a worker, not a task), synchronises
  them by atomics and spinlocks, and its MPI polling completes requests on whichever worker polls,
  so every DLA-Future trace is degraded `threads-handoff` and its observed `2-thread-collective`
  (an `Ibarrier` against a `Comm_free`, 7 and 13 per trace) and `2-thread-wait` (2) are false
  alarms of unrecorded synchronisation (P-T2). PaRSEC traces are degraded `threads-cancel` (its
  communication engine cancels its persistent wildcard receives at finalisation). Neither tool
  path predicted the two tag races below; scans of same-envelope operations pending on two threads
  located them (`experiments/dlaf/pending_pairs.py`, `experiments/slate/overlap.py`). Closed 30
  Oct (milestone F, [threads.md](threads.md) §15): a request completed by another thread is
  modelled (premises P-T9, P-T10), and so is a receive cancelled by another thread (P-T11); both
  races are predicted at L1 (below). The false alarms of pika's unrecorded synchronisation
  stayed until pika was compiled for the tracer's atomics (1 Nov, next entry).
- Synchronisation through atomics (1 Nov, [threads.md](threads.md) §17): spin flags, atomic
  counters and pika's lock-free queues were invisible (P-T1, P-T2, P-T10 failed). The tracer now
  records the atomics, fences and volatile accesses of code compiled with clang's
  ThreadSanitizer instrumentation and linked against a stub runtime of its own
  (`tracer/tsan_rt.c`), as clocks per location, so the edges reach `after` like a mutex's; an
  annotation API (`tracer/stretto_sync.h`) covers the rest. On the real cases
  ([experiments/atomics](../experiments/atomics/README.md)): HDF5 Subfiling's cross-pool
  alternatives 56 of 60 to 0 of 5 (the 5 left are the real race); DLA-Future's observed
  `2-thread-collective` and `2-thread-wait` 0 in all 50 traces (up to 15 and 6 unrecorded); Uintah
  ARCHES with its scheduler instrumented: concurrent collective pairs 12 per trace to 0 (its two
  `2-thread-wait`s stay: a lock-free pool that claims requests with relaxed atomics, which order
  nothing). The confirmed races stay: DLA-Future 15 of 15 plain traces, PaRSEC 10 of 10, SLATE
  (not instrumented) 10 of 10 re-traced, 0 on the patched and control traces. `waitany-order`
  warnings stay (Testsome completion order, which no synchronisation decides).
- Request handles reused across threads (30 Oct, SLATE): the tracer credited one thread's
  completion with another thread's request when the library shared a handle between them (a
  send completed at once) or freed one inside a thread's wait and handed it to another thread's
  next request; traces were degraded `threads-handoff` (idiom 46: 40 of 40 runs). Fixed: entries
  remember their thread and are claimed before the completion call ([threads.md](threads.md)
  §15.1).
- Observed `2-buffering` on threads (30 Oct, SLATE 4 of 13 wide traces; PaRSEC 6 of 10 once its
  cancels are modelled, milestone F): the reduced orientation edges cached physical order by
  operation key, which a send and a receive of one thread share, and oriented sends against the
  run; the observed matching then looked infeasible and few alternatives were judged. Fixed
  ([threads.md](threads.md) §15.2).
- Buffer-guard findings said nothing of their consequence (30 Oct): a write to a pending send
  buffer is harmless while the library copies the message in the call. The report now gives each
  3-local finding the thresholds at which data changes (docs/model.md section 7), confirmed by
  runs with the eager limit forced just below and at the message
  (`experiments/results/guard/thresholds.csv`). Two premises found false there: MPICH over UCX
  read a pending 40-byte synchronous send's buffer after the call with its rendezvous threshold
  above the message (so synchronous sends are never taken as copied), and Open MPI's TCP
  transport read an eager 4 000-byte message, the first to its peer, after the call (the
  confirmations use shared memory).

- An observed `2-buffering` on a cycle through a wildcard receive is not a deadlock of the
  program (1 Nov, GA's progress thread, [experiments/ga](../experiments/ga/README.md)): the
  class says the observed matching is infeasible below B, and with `ANY_SOURCE` on the cycle a
  rendezvous run takes another message first. 3 of 36 traces of GA's `testc`, `ga-mpi` and
  `mtest` reported it (below 400 bytes, and 9 608 with MPICH); 0 of 60 plain runs at 0
  buffered bytes hung. Not changed (the class is scored on the corpora); a report could demote
  it to a warning when a wildcard receive on the cycle has another candidate.
- Two analysis costs on GA's traces (1 Nov): a signature of one basic type was flattened copy by
  copy (2 MB `MPI_CHAR` receives: 280 s to 16 s on a 2 700-record trace once merged at once,
  5fec36b), and the check for two threads waiting on one request compared every pair of a
  rank's waits (4 600 per rank in `threadsafec`, over an hour; grouped by request, 6a36b6f).
  Both give the same reports. Still beyond reach: traces above 60 MB, and `threadsafec`'s 20 000
  candidates per trace at the progress thread's receive for the generic check.
- A code that enters an OpenMP parallel region per time step overflowed the tracer's 256-chain
  table at once (each region's thread j > 0 was a chain), and a program that writes through
  MPI-IO (parallel HDF5) got observed findings only (1 Nov, Smilei,
  [experiments/smilei](../experiments/smilei/README.md)). Two tracer settings, off by default:
  `STRETTO_OMP_CHAINS=thread` (one chain per OpenMP thread across a chain's regions, 57cad0c)
  and `STRETTO_MPIIO=coll` (MPI-IO's collective calls as barrier-shaped collectives on a
  duplicate of the file's communicator, 85fe6cd); [threads.md](threads.md) section 18.
- A receive still pending when a hung run is stopped, with the one pending send of its envelope,
  is reported as an L1 `1f` alternative: the receive's own message, which MPI matches as soon as
  both are posted, but neither completion is in the trace (2 Nov, Smilei: 31 per trace in 12 of
  12 hung traces, all of this kind; GA's S2 had the same shape). Not changed; a report could
  drop a pair when the send is the only pending one the receive accepts.
- Analysis memory is about 15 times the trace (a 634 MB Smilei trace: 9.2 GB, 9 min), which
  bounded the Smilei scan to traces of at most 400 MB: 85 of its 173 benchmarks.
- MADNESS (2 Nov, [experiments/madness](../experiments/madness/README.md)): the tracer kept a
  lock's 8 KiB clock for every address ever used for a lock, and a traced `test_world` (a mutex
  per future and task) was killed by a 12 GB cap; a lock's clock now ends with the lock
  (04d9f71, [threads.md](threads.md) section 20). Three analysis costs on its traces (the
  double-wait check, completion-order queries by graph search, rule 6's recursion, which
  crashed Python) are fixed with the same reports, and `--no-order` counts the
  completion-order candidates instead of judging them (418 459 in one 217 MB trace; a14ee43).
  Still beyond reach: 4-rank traces with up to 21 000 steals each at the server's wildcard
  receives (judged by sample), and traces above 600 MB.
- Two observed false alarms on MADNESS: a `2-buffering` whose cycle runs through the server's
  wildcard receives (GA's shape; 40 of 40 untraced runs pass at 0 eager bytes), and a
  `2-thread-wait` under MPICH that is two distinct send requests completed at creation, which
  MPICH gives one builtin handle (`0x6c000001`): the tracer names requests by handle value. Not
  fixed (a fix would treat MPICH's builtin request handles as completed at their call). The
  first again in PETSc main (4 Dec, `MatGetRowMaxAbs_MPISBAIJ`, mat ex75 `-prob 1`): blocking
  sends up the ranks and receives from any source; the observed matching needs 120 or 200
  bytes of buffering, another matching does not, and 10 of 10 untraced runs pass at 0 bytes
  ([experiments/petsc-suite](../experiments/petsc-suite/README.md)). **Fixed 4 Dec 2026**
  (`report.deadlock_thresholds`, docs/model.md section 4): when the cycle at B=0 runs through a
  wildcard receive, each threshold below the bound keeps the claim only if no one-step
  alternative at a wildcard receive on its cycle is feasible there; freed thresholds become a
  note. Re-traced, the two ex75 runs that took rank 0's message first (`-bs 2`, `-bs 3`) now
  have the note and no finding (report_diff: 6 of 36 comparisons differ, exactly those two
  runs); GA's archived traces of its three tests with O2 (18): only MPICH's `mtest` differs (the
  claim below 9 608 bytes becomes a note), and the two Open MPI traces keep theirs, a cycle
  through four wildcard receives of the progress threads that no one-step alternative breaks at
  B=0 (a false alarm the fix leaves: a pair of changes would be needed); 610 other traces (the regression set and the
  targeted SPPARKS runs): 0 of 1830 differ, head-to-head exchanges keep the claim. MADNESS's
  traces were deleted and are not re-checked. Limits: one changed receive, the cycle the
  checker returns.
- An observed `2-buffering` whose cycle runs through successful `MPI_Test`s of a polling
  progress loop is a false alarm: without buffering the test returns false and the thread
  serves other requests (StarPU-MPI, 2 Nov: 61 of the 79 traces with the class, one cycle
  checked record by record; the other 18 are `large_set`'s, a real bug; 60 of 60 untraced runs of those tests
  pass at 0 eager bytes). Again in MUMPS 5.9.2 (3 Dec): 21 of 54
  traces, every wait node of every cycle a successful test of the buffer module's
  request-freeing (76 of 76); 60 of 60 untraced runs pass at 0 eager bytes
  ([experiments/mumps](../experiments/mumps/README.md)). And in SuperLU_DIST master (3 Dec): 96
  of 147 tests, every wait node of the 85 kept cycles a successful test after a tree's forward
  (599 of 599); 35 of 35 untraced runs pass at 0 eager bytes
  ([experiments/superlu-suite](../experiments/superlu-suite/README.md)). **Fixed 3 Dec 2026**
  (5a3b040): the guaranteed edges leave out the match into a completion at a successful poll,
  as they leave out a probe's report; such a cycle gives a note, not a deadlock claim
  (docs/model.md section 4). Re-traced and re-analysed with main's analysis and the fixed one:
  MUMPS 22 to 0 of 54 runs, SuperLU_DIST 96 to 0 of 96, StarPU 32 to 20 of 63 (the 9 of
  `large_set` and 11 through a blocking `MPI_Wait` stay), LAMMPS's real RCB cycles 6 to 6; every
  other finding equal; `report_diff.py` on 603 corpus, idiom and golden traces: 0 of 1 809
  comparisons differ ([experiments/poll-recheck](../experiments/poll-recheck/README.md)). Of the
  StarPU findings that stay, `early_request`'s were wrongly called false alarms on 2 Nov: a real
  bug ([experiments/starpu](../experiments/starpu/README.md), correction of 4 Dec).
- Found by writing the proofs of the thread theorems (6 Nov, [threads.md](threads.md) section
  21). (1) L1 of several threads accepted a steal that no execution has: the orientation of a
  judged pair (r, s) against a concurrent receive x that accepts s was left out whenever x's
  message precedes s on the channel, also where r does not accept that message, so nothing
  ordered x's match before r's although x was posted first (an any-tag receive against a
  tag-1 receive; an exhaustive search of the single-path program's executions finds r taking
  only the other two messages). Fixed: the orientation is drawn there by the run's order of
  postings (`threads.sender_orders`, test `test_an_any_tag_receive_posted_first_keeps_its_message`).
  (2) Monotonicity in B (T2-T) is false with several chains: a receive of another chain can
  take the released message, and whether an earlier message's receive is in the horizon
  depends on B, so a profile can be feasible at 0, infeasible at 1 and feasible from 64 on; the
  profiler's bisection then claimed B = 1 (3 of about 4 100 steals at blocking receives of
  8 000 random programs, 107 non-monotone). Fixed: every breakpoint of a trace with several
  chains is judged (`report._profiles_generic`, tests `C_Monotone`). (3) A lock-order deadlock
  through a wait for another chain's point holds only where that wait cannot return otherwise
  (premise S9): true for lock acquires, joins and barriers, not for a semaphore another post
  satisfies or a polled flag, which `locks.lock_deadlocks` does not tell apart. Not changed.
  None of the committed thread results was rerun with fixes (1) and (2).
- Across nodes (26 Nov, two-node Slurm emulation, [cluster.md](cluster.md)): the tracer made
  only the last directory of `STRETTO_TRACE_DIR`, and a pin file of a long horizon was read by
  every rank from its own node: both fixed. The image's MPICH hangs in `MPI_Init` across nodes
  under `srun --mpi=pmix` (it runs under Open MPI's `mpirun`); open. Under MPICH a truncation
  replay ends with exit status 14 and "Message truncated", which `classify_rc` does not read
  as `MPI_ERR_TRUNCATE`, so idiom 05's replays are not confirmed under MPICH, on one node as
  on two; not changed.
- On two and four nodes of a cluster (28-29 Nov, up to 256 ranks, E11b): no new defect of a
  verdict; all 109 sampled replays matched their pins and finished. NPB MG's bug showed in 1 of 5
  plain runs on four nodes, and 9 of 10 replays confirmed it. Defects of the harness: the series
  kept the first traced run even when it died as MPI started (13 of 245 runs did, all at 128 or
  256 ranks), and a failed copy of the traces off the nodes ended an application's traced runs;
  both fixed (`job.py`, tests `ClusterJob`). NPB MG's analysis is quadratic, alternatives times
  trace (12 470 s at 64 ranks, over 6 h at 128); 01be866 cuts it 2 to 2.5-fold. On 1 Dec a
  profile's closure is continued over its thresholds, graphs the observed run's clocks show
  acyclic are not built, and an alternative's indexes are read off the observed matching:
  on focs 36, 176 and 958 s become 4.3, 12.5 and 45 s at 16, 32 and 64 processes, with the
  same reports (`experiments/RUNBOOK.md`). On the cluster's nodes 12 470 s, 15 491 s and over
  36 h at 64, 128 and 256 ranks become 141 s, 844 s and 5 908 s (13.7 GB), the same findings at
  64 and 128, and 10 of 10 sampled replays at 128 and at 256 match their pins, their controls
  finishing (jobs 1239676-1239679). Still one closure per alternative over the part of the trace
  it cuts, so the growth stays superlinear; open.
- Neighbourhood collectives were unmodelled calls (1 Dec, DOLFINx): every trace of a program that
  uses them came out `degraded: unmodelled` and predicted nothing (57 of 57 DOLFINx traces).
  Fixed in db32b41: recorded with the sources of the communicator's topology, shape 'in' (a
  member waits for its in-neighbours' issue); the persistent forms stay unmodelled.
- A receive whose cancel succeeded is withdrawn in every alternative (since 29 Oct), so a steal
  in which its cancel would fail is never a candidate (1 Dec, DOLFINx's NBX listener, the lead
  of 29 Oct): the hunt asked the traces with the run's happens-before instead
  (`experiments/dolfinx/cancel_race.py`). Even as candidates, such steals would be rejected
  wherever a communicator constructor separates the calls, which the analysis takes as a
  barrier (the sound direction). Open.
- The single-path explorer took over 13 minutes on 1 500-record Zoltan traces and over 10 on some
  4-rank AMReX traces (1 Dec); those scans ran with `--no-sp`. Open.
- The tracer and the analysis were costly on large runs (systems audit, 5 Dec): a `malloc`, the
  global lock and an `fflush` (`write(2)`) per record, and an analysis in one Python process whose
  loader held every line as its own JSON dictionary (about 1.45 kB a line). Fixed, a declared
  addition ([experiments/perf](../experiments/perf/README.md)): the tracer copies its records into
  a shared mapping of the file (13e09a6), which still keeps every record of a run killed by any
  signal; `--workers N` judges the alternatives, probes, completion orders and contained
  deadlocks in N forked processes with the same report (2a8858a); the loader parses a rank's
  lines with one `json.loads` and folds each rank at once (303b3d9). On a-p13 (OSU, 8-byte
  ping-pong) a call costs 1.21 us instead of 1.86 at 2 processes and 1.98 instead of 2.83 at 4;
  the rest is building the record (not profiled). Neither tracer slows NPB's kernels at 2 and 4
  processes outside the host's noise; E4's 5-7x of small kernels was NPB's timer, which prints
  hundredths of a second. The loader's peak halves (LU A at 16: 4.4 to 2.0 GB; LU A at 64's whole
  analysis 23.1 to 11.7 GB). Four workers take NPB MG 2.4.1 at 64 from 84 to 46 s (eight no
  better), AMG at 64 from 1 120 to 940 s at 2.5 times the memory, and nothing off LU, which has
  no wildcard. Reports unchanged: `report_diff.py` against 45402de on the 603 corpus, idiom
  and golden traces, 1 809 comparisons with one worker and 1 809 with four, and 600 on synthetic
  traces, none differing. Open:
  the rest of a record's cost, the serial part of the analysis (candidate
  enumeration, the observed run's graphs and clocks; all of NPB LU's, which has no wildcard), and
  the loaded trace's objects (a columnar layout was not tried).

## Multithreaded benchmarks (L1, and L1+L since 30 Oct)

MPICH fb003aa `test/mpi/threads/pt2pt` `mt_*` (16 iterations): every finding is in the racy
phase (one communicator and tag), none in the two control phases. MPI-CorrBench a05644b OpenMP
ordering: 8 of 23 erroneous programs found (4 deadlocks observed, 2 concurrent collectives,
request reuse, Probe-then-Recv as 1f); 2 need lock reordering (built 30 Oct, below); task
programs were degraded; 0 of 15 correct programs get an error class. With tasks followed (30 Oct,
[threads.md](threads.md) §12): 5 more found (`two_collectives_3` to `_7`), `_8` needs lock
reordering, `nondeterministic_deadlock` overflows the tracer's 256-chain table; 2 programs
labelled correct now get an error class, and both are erroneous as built (concurrent barriers;
4 broadcasts on one rank against 2). With lock reordering (level L1+L, 30 Oct,
[threads.md](threads.md) §13; all 38 retraced): 16 of 23 found, the 3 new ones at L1+L
(`dependant/deadlock_probe` 2-lock-order, `two_collectives_8` and `_9` 2-thread-collective); 3 of
15 correct programs get an error class, the new one `correct/dependant/deadlock_probe`
(2-lock-order: the Mprobe fix keeps the mutex held across the probe, and its source expects the
deadlock under the other thread order); the 7 `mt_*` reports are unchanged. Forced by replay
(2 Nov, [threads.md](threads.md) §19.2, `experiments/mustvc/lock-replays.csv`): the replay enters
the critical sections in the analysis's order; `two_collectives_8`, `_9`, idiom 43 and MUST-vc's
`two_collectives_4` 48 of 48 replays take the reordering, idioms 22 and 27 8 of 8 show their
consequence, `deadlock_probe`'s deadlock hangs 6 of 8 replays (3 confirmed: one copy's controls
hung on its probe race), `ThreadLevel_serialized` 12 of 40.

At 1 024 iterations (milestone B, [threads.md](threads.md) §10) the same holds for the three
receive tests: 5, 39 and 49 L1 1f findings, all on the racy phase's threads.

Thread idioms 15, 16, 17 and 20 (Open MPI): each L1 alternative at a receive forced by chain pins
and order gates, twice, with the predicted consequence (wrong header, truncation, hang, wrong order)
and a control that finishes without it ([threads.md](threads.md) §11, `test_replay_e2e.Threads`).

HDF5 Subfiling VFD 9975eaeb2, the wrong-worker race fixed by ffc254983 (the unique data tag that
27bb358 later squashed into develop): 5 of 5 clean traces of `t_subfiling_vfd` (4 ranks) predict at
L1 that two worker threads of the I/O concentrator take each other's write data (4-6 per trace,
1a truncations in an earlier run); 0 of 5 traces of the fix. Untraced, 20 of 20 runs passed. Replayed
30 Oct with chain pins and order gates ([threads.md](threads.md) §11): 0 of 40 replays of 20
alternatives took their pinned messages, every control diverged in its threads' synchronisation (the
concentrator's worker pool hands requests to other workers in each run). Replayed again in the
trace's lock order (§14, 13 new traces per version, the analysis of 5fdd932): 58 of 65
alternatives put a worker of one file's pool on another file's data, over-predictions of an atomic
flag the tracer does not see (0 of 32 replays took their pins; 32 of 32 controls clean); of the 7
within one pool, those of a run that passed (a 1264-byte write into a 96-byte receive) were
realised in 4 of 6 replays, the truncation in the replay's trace, with 6 of 6 controls
reproducing the run: confirmed with the truncation as the outcome (HDF5 returns the error and goes
on, so the run itself finishes); those of a run that crashed could not be replayed (15 of 15
timed out). Evidence:
[experiments/subfiling](../experiments/subfiling/README.md) (`replay.csv`, `results-e.csv`,
`replay-e.csv`, `replay-same.csv`). With HDF5 compiled for the tracer's atomics (1 Nov, §17,
`results-atomics.csv`): 5 alternatives in 2 of 13 `pre` traces, all within one pool, against 60
(56 across pools) for the gcc build in the same session; 0 in 13 `fix` traces.

**Uintah 493d2b5 (master on 30 Oct) + hypre 2.33.0, Unified scheduler** (`sus -nthreads`,
Examples/solvertest1, 8 patches), a real bug, observed: every trace shows the `MPI_Allreduce` of
`ApplicationCommon::reduceSystemVars` (`reduceMPI(..., -1)`, ApplicationCommon.cc:499, so
`MPI_COMM_WORLD`) and hypre's (`hypre_StructGridAssemble`, the communicator of
HypreSolver.cc's `pg->getComm()`) called concurrently by two threads (`2-thread-collective`).
The scheduler starts the `usesMPI` task once the other tasks of its phase have been taken, not
finished (UnifiedScheduler.cc:746, 709). Abort stacks put `MPI_ERR_TRUNCATE` in hypre's call,
and the garbage delT 1.23516e-321 is hypre's int 250 read as a double. Untraced, 4 ranks, 40
runs each: Open MPI 14 and 0 pass with 2 and 4 threads, MPICH 7 and 0; with hypre on a
duplicated communicator (a 32-line patch) 40 of 40 in every setting, in both MPIs. The 2021 fix
of the same conflict (fefdd7d) was reverted in Jan 2022; no issue mentions it. L1 predicts no
receive alternative and probe alternatives between hypre messages only. Uintah's nightly
threaded tests (ARCHES `multibox_rmcrt_coal_{1L,2L,DO}_threaded`, 2 ranks, 8 threads) do not
hit it: 180 of 180 runs pass, plain and fixed alike (60 of 60 at 4 ranks, 3 time steps),
since there delT needs the velocities the pressure solve produces, which orders the two
reductions on each rank. Their traces (plain and fixed) show no other conflicting collective:
every observed pair is a worker's delT reduction against the main thread's statistics after
`execute()`, ordered by a spin flag the tracer did not record (with the scheduler compiled for
the tracer's atomics, 1 Nov, 0 such pairs: [threads.md](threads.md) §17). Report drafted, not sent.
Evidence:
[experiments/uintah](../experiments/uintah/README.md) (`series.csv`, `nightly.csv`).

**SLATE 878439b (master on 30 Oct; the code is that of releases 2024.05.31 to 2025.05.28),
`getrf` with `MethodLU::CALU` on a wide matrix**, a real bug, found by reading the tag ranges of
unordered tasks: the pivot-to-the-left task swaps rows of column j with tag `2 A_mt + j`
(getrf_tntpiv.cc:347), the trailing updates of column j with `j + A_mt` (lines 250, 294, 320),
so for n > m left column j and right column j + A_mt share a tag, and their task dependences
(lines 289-291, 342-344) leave them concurrent. Untraced, 4 ranks of 4 threads, 1000x2000, nb
100, residual `||PA - LU||` 0.33 to 6.5 instead of 6e-17: 2x2 grid 40 of 40 wrong, 4x1 28 of 40
(Open MPI), 20 of 20 and 20 of 20 (MPICH); with the left tags started at `A_mt + A_nt` (one
line) 0 wrong in every cell; square, one thread, 900x2000 on 2x2 (q does not divide A_mt) 0
wrong. Traced, also `MPI_ERR_TRUNCATE` (3 of 19 runs). Until 30 Oct Stretto degraded every
SLATE trace (`threads-tasks`), and same-envelope `permuteRows` exchanges pending on two threads
at once (16 to 33 per plain trace, 0 per patched one) located it. Since the tracer follows tasks
(milestone D), Stretto predicts it at L1 from clean traces. Remeasured 30 Oct with lock events,
level L1+L and the L1 fix (main 5fdd932): 16 of 18 plain wide traces (13 on 2x2, 5 on 4x1)
report 1 to 85 concurrent swaps and steals, all at receives of the collision's tags 20-27, all
in `permuteRows` but one at the colliding tile broadcast's receive (1a in 5 traces, the
80 000-byte tile into a 36 000-byte row receive); the other two are degraded (an aborted run,
`reconstruction`; a tracer handle-reuse defect, `threads-handoff`); none at L1+L; 0 findings in
10 patched and 15 control traces (square, partial pivoting, 900x2000) and in the 39-routine
sweep. No traced run of the remeasurement had a right factor (16 wrong, 2 aborted); before it,
17 of 18 plain traces had findings (4 to 105), 10 of them from runs whose factor came out right
(37 to 90 each), so the prediction from runs without the error rests on the earlier traces.
Remeasured again with milestone F's fixes on 16 processors (30 Oct, `traced-cells-16.csv`): all
42 plain wide traces (15 on 2x2, 27 on 4x1) are analysed completely and report 15 to 109
concurrent swaps and steals at `permuteRows` receives (1a in 7), none degraded, none with an
observed 2-buffering; 7 of these runs had a right factor (1 on 2x2, 6 on 4x1) and each of their
traces predicts the race (36 to 108 alternatives); 0 findings in 25 patched and control traces.
Replayed in the trace's lock order with 8 threads (§14): 15 of 18 replays of six 1f alternatives
took their pins, with a control reproducing the run in 11, but the traced runs of that session
all had the race already, so no consequence tells them apart; two 1a alternatives stopped at a
gate (6 of 6, not diagnosed). Forced replays of right-factor runs (31 Oct, [threads.md](threads.md)
§16): of 5 right 4x1 traces, 16 of 20 1f replays took every pin and gave a wrong factor, 3 of
them beside a right control (confirmed); the other controls went wrong too (the run beyond the
horizon is free) or starved (P-T7); the 1a truncation was forced from a right run in 2 of 2
replays with right controls, and on 2x2 from a wrong run in 1 of 6 with the truncation shown at
the changed receive. The milestone E stall was not seen again once a replay's abort opened its
gates. The tester checks `getrf` only on square matrices.
Shown safe by reading: partial-pivoting `getrf` (tag = column, chained by `column[j]`),
`potrf`, `gemmA`/`gemmC`/`herk` (chained broadcasts), `geqrf` and `ttmqr` (disjoint column
ranges), `getrf_nopiv` (shared tags, but row and column process sets meet in one rank), `he2hb`,
the pivot `MPI_Bcast`s in chained panel tasks; 39 tester routines (square 800, 2x2, 4 threads)
pass untraced, with no such overlap in their traces. Report drafted, not sent. Evidence:
[experiments/slate](../experiments/slate/README.md) (`series.csv`, `series-mpich.csv`,
`traced-cells.csv`).

**DLA-Future 09fe442 (master on 30 Oct; since release 0.2.0), `matrix::copy` between two
distributions**, a real bug, found by reading the tags of operations posted as independent pika
tasks through `CommunicatorPipeline::shared()`: the tag (copy.h:215-226) is meant to be a local
tile index, but `ij.row() + ij.col() * ceil(mt / P)` uses the global row, so tiles (i + ld, j)
and (i, j + 1) share a tag when the grid has P > 1 rows, and when both go between the same two
ranks MPI matches them in the order the tasks found their tiles ready. Untraced (`copy_check.cpp`,
an oracle on every element), 20 runs per cell, 2 to 6 ranks: 20 of 20 wrong on 2x1 (source rank
shifted, or block size halved), 4x1 and 3x2; 0 of 20 on 2x2 (no colliding pair), with one pika
thread, and with the global linear tile index as tag (one line) in every cell. The unit test
`CopyReshuffling` has no colliding pair in its configurations. Until milestone F Stretto predicted
nothing (pika: `threads-handoff`, above); `pending_pairs.py` finds 24 pending same-envelope receive
pairs in a plain trace, 0 in a patched one. Since then (30 Oct, 5 traced runs per cell and
variant): 15 of 15 plain traces of the three colliding cells (2x1, 4x1, 3x2) predict L1 swaps or
steals of two receives with one colliding tag (34 to 206 per trace), 0 of 15 patched ones and 0
of 20 controls (2x2 without a colliding pair, one pika thread), plain or patched; every trace
with several workers keeps the false alarms of pika's unrecorded synchronisation (none once pika is
compiled for the tracer's atomics, 1 Nov, §17, where 15 of 15 still predict the race), and every one
`waitany-order` warnings of pika's polling (`experiments/dlaf/traced.csv`). All plain traced runs
of the colliding cells were wrong. Not confirmable by forced replay (30 Oct, [threads.md](threads.md)
§16): 0 of 24 replays and 0 of 24 controls of 12 alternatives ran their course, all ending on a
misapplied lock or chain pin, since pika's workers take other tasks in every run (lock-free
queues, work stealing; P-T5 fails for workers). Shown safe by reading: every collective (`exclusive()`), the
fixed-tag `exclusive()` sends, `bt_band_to_tridiag`'s `shared()` sums, `rot.h`'s serialised
column exchanges, the permutation's tag 0 (one message per pair and call), `band_to_tridiag`'s
four tag families. Report drafted, not sent; its reproduction block, run in an empty directory,
gives 10 of 10 wrong copies and 10 of 10 right ones patched. Evidence:
[experiments/dlaf](../experiments/dlaf/README.md) (`series.csv`, `series-1thread.csv`).

**PaRSEC 6c49997 (master on 30 Oct), local reshapes under `MPI_THREAD_MULTIPLE`**, a real bug,
found by reading which threads call MPI: with `COMM_MT` every computation thread reshapes
inline by `MPI_Sendrecv` on one duplicate of `MPI_COMM_SELF` with tag `es->th_id`
(parsec_mpi_funnelled.c:485-509), and `th_id` numbers the threads of one virtual process
(parsec.c:396), so with two virtual processes (`runtime_vpmap hwloc` on a two-socket node,
emulated by a synthetic hwloc topology) threads t of both share a tag and receive each other's
tiles. Untraced, 20 runs per cell: the shipped `reshape` test fails 3 to 6 of its 7 tests in 20
of 20 runs, a checking variant 20 of 20 (1 rank) and 15 of 20 (4 ranks); 0 with one virtual
process, with `MPI_THREAD_SERIALIZED`, or with tags numbered across virtual processes (an
11-line patch). Traced runs come out right (0 of 10) and were degraded `threads-cancel`;
`overlap.py` finds 2 to 22 same-tag `Sendrecv` pairs pending on two threads in 8 of 10 plain
traces, 0 in 5 patched. Since milestone F (30 Oct) Stretto predicts the race at L1 from these
runs without it: 10 of 10 new plain traces with two virtual processes (1 rank and 4 ranks) have
15 to 20 swaps or steals of two threads' reshape receives on a self duplicate, at the shared
tag; 0 of 10 patched and 0 of 20 controls (`MPI_THREAD_SERIALIZED`, one virtual process); all 40
runs right (`experiments/parsec/traced.csv`). The 10 earlier plain traces give 15 or 17 each.
Confirmed by forced replay (30 Oct, [threads.md](threads.md) §16): of 10 new right runs, 3
alternatives each, twice, 53 of 60 replays (27 of 30 alternatives) took every pin and failed the
check (one or two tiles exchanged) while their controls came out right with every pin taken; 7
inconclusive (gate and control timeouts). It needed the tracer to let a gate come between a
`Sendrecv`'s two postings (idiom 47).
Shown safe by reading: activations (received by the communication
thread only), data messages (communication thread, compare-and-swap tags). Side defects, not
races: the `rr:` and `file:` vpmaps crash (vpmap.c:384, 308-327). Report drafted, not sent; its
reproduction block, run in an empty directory, fails 6 of 7 tests in 3 of 3 runs, 0 patched.
With PaRSEC compiled for the tracer's atomics (1 Nov, [threads.md](threads.md) §17): 10 of 10 plain
traces still predict it (486 to 764 alternatives: fewer pairs are concurrent, so fewer are
rejected by orientation cycles), 0 of 30 patched and controls.
Evidence: [experiments/parsec](../experiments/parsec/README.md) (`series.csv`, `traced-atomics.csv`).

**MUST-vc against Stretto (1 Nov 2026, [experiments/mustvc](../experiments/mustvc/README.md)).**
MUST's vector-clock checks for MPI+OpenMP (SC-W 2024 artifact, MUST v1.9-omp-checks, its Debian
12 / MPICH 4.0.2 / clang 15 environment) run on everything above. Its own suite reproduces its
table (clock layout: 115 of 115 erroneous runs flagged, 5 of 135 correct runs, all
`concurrent_communicator_transitive`). Of the four thread bugs it reports one: SLATE's CALU
collision, the culprit receives in 10 of 10 plain runs and nothing in 10 fixed ones, but only
after a 2-line SLATE change (its static initialisers start OpenMP before `MPI_Init`, and
MUST-vc then crashes in 10 of 10 runs). PaRSEC, Uintah and DLA-Future run threads of their own,
and its checks run only inside OpenMP regions: PaRSEC 0 reports in 10 runs; Uintah 0 reports,
each of 12 runs stalling before the first time step; DLA-Future crashes natively under MPICH
4.0.2 and, rebuilt for Open MPI, under MUST-vc in 20 of 20 runs. On MPI-CorrBench's 103 OpenMP programs as published it flags none: clang starts the
OpenMP runtime at the entry of `main` when it has a `num_threads` clause, which MUST does not
support (300 of 309 runs warn); without the clause 14 erroneous programs. Stretto flags 26 in
every run and 4 in some (25 in every run since 43c4c09, below), and alone finds the critical-section and lock-order cases
(`two_collectives_8`, `_9`, `deadlock_probe`, idiom 43), the request completed by another thread
(`request_reuse`, idiom 26), and all pthreads idioms. Three programs MUST-vc's suite labels
correct deadlock natively (`two_collectives_4` 7 of 10 runs with MPICH and libomp,
`ThreadLevel_serialized` 6 of 10 and `concurrent_communicator_tasking_locks` 8 of 10 with Open MPI
and libgomp); Stretto reports them (`2-lock-order`, `2-thread-collective` at L1+L, observed
hangs), MUST-vc does not. Where Stretto is behind: a probe that a concurrent receive leaves
without a message (MUST-vc's two `RecvProbe` programs, 0 of 10), `MPI_THREAD_SERIALIZED`
violations by local calls such as `MPI_Comm_size` (not traced; 3 programs, 0 of 15), task
programs beyond the tracer's 256 chains (degraded; the false observed classes on 2 correct
programs are gone since 43c4c09, and `nondeterministic_deadlock` is a miss), and the transitive program, which both tools flag. Side defect found on the way:
PaRSEC's `MPI_Allreduce(MPI_BYTE, MPI_SUM)` (parsec.c:2833) is undefined in MPI, and MPICH
rejects it, so PaRSEC on several ranks aborts at start under MPICH.
In the uniform campaign (40 runs per cell, 29 Nov 2026), with Uintah's source tree mounted
(amendment 36), MUST-vc hangs in Uintah's first `MPI_Barrier` (`DataArchiver::initializeOutput`):
6 of 6 calibration runs reached the 1 800 s cap, so both cells cannot run. Under Open MPI,
DLA-Future without MUST shows the bug in 80 of 80 runs, and under MUST-vc rank 1 dies in MUST's
stack unwinding in 160 of 160. Those runs had been counted as missed; amendment 42 counts them,
and 40 such runs of PaRSEC and DLA-Future under MPICH, as tool failures.

**Global Arrays bd1149f (master on 1 Nov), ComEx's progress-thread port (`--with-mpi-pt`)**,
the first blind scan: the shipped tests traced and analysed, the findings committed (d68b241,
1 Nov 18:39 +08) before ComEx's communication code was read. 359 traced runs of 30 C tests, 4
ranks, one or two ranks per node (nodes emulated by answering `gethostname`/`gethostid` to
ComEx only), Open MPI and MPICH. No new bug that the tool found first. Its predictions: steals
at the progress thread's `MPI_Recv(ANY_SOURCE)` of request headers (comex.c:2445; 2 to 1 397
per trace, every test with remote traffic) and once at the put handler's data receive; no
alternative at any receive of a main thread at L1, and at L1+L in `threadsafec` (OpenMP threads
calling GA) none of 12 800 candidates accepted. Read after: harmless by design (each handler
receives the rest of a request from its sender by name, replies travel on another
communicator, a fence is acknowledged after the sender's earlier requests; GA's own mutex holds
each request with its preposted reply receive), and 74 of 74 forced replays of the steals (six
tests, both MPIs) took every pin and passed like their controls. A real bug, deterministic,
that the scan's observed classes surfaced rather than predicted: `nbtestc` hangs in every run
(rank 0 outside MPI, its puts never received), because `comex_test` (comex.c:1346-1374) never
retires a completed request, so `NGA_NbTest` on a pending operation loops forever. Untraced,
20 runs per cell, Open MPI and MPICH, one node and emulated nodes: 120 of 120 plain runs hang,
0 of 120 with a 15-line patch (control `testc`: 2 of 240 runs past the 30 s limit, one per
variant, MPICH, slow); GA's CI builds no `mpi-pt`; report drafted, not sent, its reproduction
block 3 of 3 hangs and 3 of 3 passes patched. Tool false alarm: an observed `2-buffering` in 3
of 36 traces of three tests (tool limits, above). Also by reading, not by the tool: `pnga_lock`
derives the ComEx mutex from `num_mutexes` instead of its argument, so all GA mutexes are one,
and a process holding one that asks for another waits for itself (a driver: 20 of 20 hang, 20
of 20 pass with a 6-line fix). Test defects: `read_only` and `cache_test` call `MPI_Init`,
which this port rejects. Evidence: [experiments/ga](../experiments/ga/README.md).

**Smilei 61aa917 (master on 1 Nov)**, a particle-in-cell code whose OpenMP threads post their
own patch exchanges under `MPI_THREAD_MULTIPLE`, the second blind scan: 426 traced runs of 85
shipped benchmarks (of 173 with a validation script; the rest above 400 MB of trace, or not
runnable here), 4 ranks of 2 threads, 3 runs each with Open MPI and, for the 57 with traces of
at most 150 MB, MPICH; each run checked by Smilei's validation; findings committed (2aa26c9, 2
Nov 06:58 +08) before the communication code was read. The tracer needed two new settings first
(one chain per OpenMP thread across regions, MPI-IO as collectives; tool limits, above). No
trace has a wildcard receive or a probe, and no trace but the 12 of hung runs has an alternative
at L1: the tags are unique among the exchanges in flight (sites shown safe). A real bug,
deterministic, that the scan's observed classes surfaced rather than predicted: the two 3D
benchmarks that inject an envelope laser from xmin hang in every run (12 of 12 traced, rank 0
outside MPI and every other thread waiting on it), because with Python 3.12 the master thread
holds the GIL through the `omp for` of `VectorPatch::injectEnvelopeFromXminIfNeeded`, and a
thread with an xmin patch waits in `PyGILState_Ensure` for it (the loop lacks the
`SMILEI_PY_SAVE_MASTER_THREAD` pair Smilei's other such loops have). Untraced, 20 runs per cell:
80 of 80 plain runs hang and 80 of 80 patched runs pass their validation (Open MPI and MPICH, 4
ranks of 2 threads; 6 of 6 and 6 of 6 with 4 threads; 1 thread passes unpatched, 20 of 20);
report drafted, not sent, its reproduction block 3 of 3 hangs and 3 of 3 passes patched from a
fresh clone. Not a race: no forced replay applies. Tool false alarm: the 31 L1 alternatives per
hung trace are pending receives with their own pending messages (tool limits, above). The issue
307 the audit cited is an invalid tag with Intel MPI (tags about 100 times the patch count), not
a race. Evidence: [experiments/smilei](../experiments/smilei/README.md).

**Athena++ 053bc73 (master on 2 Nov)**, hybrid MPI+OpenMP, the third blind scan: its MPI regression
tests (`hybrid_linwave`, `mpi_linwave`, `jeans_3d`, `turb_3d`, `fft`) through its own `run_tests.py`
and two shipped AMR inputs, built `-mpi -omp`, 2 threads per rank, 3 runs each, Open MPI and (the
linear-wave tests and the examples) MPICH; findings committed (7199084, 2 Nov 11:44 +08) before
the communication code was read. 51 traces analysed; the 4-rank linear-wave calls and the DMR
example (above 1 GB) and `jeans_3d`'s 2-rank call (above 1.5 GB) were not. One class: 408
`waitany-order` per 4-rank `fft` trace at the remap's `MPI_Waitany`, harmless (each receive has its
own buffer and output place). No other finding, and none by reading: tags are unique among
messages in flight, receives name their source, and the wildcard `MPI_Iprobe` calls only push
progress. The audit's lead, tags packed without a check against `MPI_TAG_UB`, is real (a `\todo`
in the code) but needs 2^17 blocks per rank with MPICH. No bug found. Evidence:
[experiments/athena](../experiments/athena/README.md).

**MADNESS 64eaf80 (master on 29 Oct)**, a pthreads task pool with an active-message server
thread that receives with wildcards, the fourth blind scan: its 27 runtime and numerical-library
unit tests, compiled by clang with the atomics instrumented (futures and the task queue
synchronise through them), 2 and 4 ranks of a 2-thread pool, 3 runs each, Open MPI and MPICH,
324 traced runs; findings committed (26bd9e5, 2 Nov 17:09 +08) before the communication code
was read. Every predicted alternative is a steal at the server's 128 preposted
`Irecv(ANY_SOURCE, 1023)`, on 4 ranks only: harmless by design (ordered messages run in
per-source counter order whatever the buffer, unordered ones promise no order; GA's S1 with
counters). The observed classes were tool false alarms (a `2-buffering` through the wildcard
receives; a `2-thread-wait` from MPICH's shared handle for completed sends) or the ends of runs
stopped by memory or time. Forced replays inconclusive: the pool takes its locks in the order of
its schedule (P-T5). No bug found, by the tool or by reading. Two tool changes first (tool
limits, above). Evidence: [experiments/madness](../experiments/madness/README.md).

**StarPU e736b00 (master on 27 Oct)**, a task runtime whose MPI layer has a communication thread
and, with `STARPU_MPI_THREAD_MULTIPLE_SEND` (its default with Open MPI 4 and MPICH), lets workers
post their sends, the fifth blind scan: its 86 shipped MPI tests, clang with the atomics
instrumented, 4 ranks of 2 workers, as shipped (`MPI_THREAD_SERIALIZED`, which rules the
workers' sends out) and with `MPI_THREAD_MULTIPLE` asked for by a preloaded shim, the setting on
and off, 3 runs each, Open MPI and MPICH, 1 548 traced runs; findings committed (49e018b, 2 Nov
18:55 +08) before StarPU-MPI's communication code was read. Every predicted alternative is a
steal at the communication thread's one wildcard envelope receive: harmless by design (each
envelope is answered by a named data receive posted before the next envelope is taken; a
sender posts envelope and data under one mutex, whichever thread sends). A real bug in a test,
which the scan's observed classes surfaced (four sends never received, and the observed
matching's deadlock without buffering) rather than a prediction: with an MPI lacking
`MPI_Type_vector_c` (Open MPI 4.1), ranks 0 and 1 of `large_set` return before `dump()` while
the other ranks `MPI_Send` their output to rank 0 there; the test passes on eager buffering and
hangs without it. Untraced at the minimal eager limit: 39 of 40 plain runs hang (the 40th stopped by hand) and 40 of 40 patched runs pass, 20 per cell, as shipped and with the workers' sends; at the defaults 40 of 40 of either pass; a 2-line fix; report
drafted, not sent, its reproduction block 3 of 3 hangs and 3 of 3 passes patched from a fresh
clone. The other observed `2-buffering` reports were called false alarms at a polling loop
(tool limits, above); corrected on 4 Dec: those of `early_request` are a real bug of StarPU-MPI
(the communication thread's `MPI_Wait` on an envelope, table above), hanging untraced at eager
limits of 16 and 24 bytes, which the check at 0 bytes missed. Forced replays inconclusive
(StarPU's startup lock order). Evidence:
[experiments/starpu](../experiments/starpu/README.md).

**DOLFINx a7b1840 (main on 25 Oct)**, the lead of 29 Oct (below, "Not yet traced"), 1 Dec: its
unit tests and the three demos that build without PETSc, 2 to 4 ranks, 10 traced runs each, 120
runs, Open MPI; findings committed (a6b5435) before the code was read. Every trace first came out
degraded (neighbourhood collectives were unmodelled; db32b41 models them, tool limits above).
The analysis then reports 12 306 alternatives in 104 traces, all of class `1f` at the NBX and PCX
consensus, all within one exchange, harmless by design (30 of 30 forced replays pass). The lead
itself, a cancelled listener taking the next call's message, the analysis cannot ask (a
withdrawn receive is never a candidate); a happens-before survey of all 120 traces finds such
messages only in the unit tests (3, 6 and 15 per trace at 2, 3 and 4 ranks, every run), and
only where the communicator constructors between two calls are taken not to synchronise:
`io::distribute_entity_data` (XDMF meshtags) runs two NBX calls on one communicator separated
by an `MPI_Dist_graph_create_adjacent` and an `MPI_Comm_free` alone. The code records a failed
cancel's message as an in-edge of the current call, so the steal would corrupt both calls'
graphs; but the constructor synchronises in Open MPI and MPICH (measured, `ctor_sync.c`), and
the NBX documentation asks callers for an implicit or explicit barrier, which these callers take
the constructor to be. Latent under the standard, not reachable with either MPI; no bug
confirmed. By reading, untraced: two `compute_graph_edges_pcx` calls in a row on one
communicator could mix their messages (the sends go out before the reduce-scatter is waited
for); every library caller follows it with a graph communicator's creation. Evidence:
[experiments/dolfinx](../experiments/dolfinx/README.md).

**AMReX 1dfb2b7 (development on 25 Nov)**, MPI and OpenMP, a blind scan of 1 Dec: its whole CTest
suite (159 tests), 2 and 4 ranks of 2 OpenMP threads, 3 traced runs each, 954 runs, Open MPI;
findings committed (846af90) before the communication code was read. Alternatives in 34 tests,
all at 4 ranks but one: steals at the particle handshake (`doHandShakeReduceScatter`), other
messages at the sparse matrix's wildcard probes (`SpMatrix::prepare_comm_mv`, `startComm_tr`),
and failed probes and steals in `VisMF::Read`'s dynamic read scheduler; all within one
exchange. Read after: each takes counts or requests from any source and stores them by source,
under a fresh tag per call (`ParallelDescriptor::SeqNum`); 33 of 33 forced replays finish like
their controls. No bug found. The three tests that fail at 4 ranks (outside ctest's counts) fail
untraced too; the Fortran tests leave no trace under Open MPI. Evidence:
[experiments/amrex](../experiments/amrex/README.md).

**Zoltan (Trilinos 6c620af, 30 Nov)**, a blind scan of 1 Dec in place of Realm: Zoltan's
regression suite through its own harness, nine of its 25 test directories (time and disk), 293
traced `zdrive` calls at 1 to 6 ranks, Open MPI; findings committed (a45efd3) before the
communication code was read. Two kinds of finding. Steals at `Zoltan_Comm_Invert_Map`'s wildcard
receives of message lengths in 289 calls, harmless by design (lengths stored by source). And, in
258 of the 293 calls, an observed `2-buffering`: the observed run itself deadlocks below an eager
limit of 4 bytes (`Zoltan_Comm_Exchange_Sizes`, 253 calls) or 72 bytes (`Zoltan_RB_reduce` and
`Zoltan_RB_sum_double` with `TFLOPS_SPECIAL`, 5). Read after: `Zoltan_Comm_Exchange_Sizes`
(reached from `Zoltan_Comm_Resize`, so from migration, PHG, hierarchical partitioning and reverse
communication) sends every size with a blocking `MPI_Send` before it posts a receive, and the
binary-exchange reductions pair a blocking send with the receive from the same partner, head to
head: a real bug, unsafe in the standard's terms, latent at default eager limits. Untraced, Open
MPI's eager limit forced to 0 payload bytes: 30 of 30 runs of six inputs with a predicted cycle
hang and 5 of 5 of an input without one pass; with a 28-line fix (`MPI_Isend`, `MPI_Sendrecv`)
70 of 70 pass, and the harness's verdicts and every partition file of 137 inputs are unchanged.
Report drafted, not sent. Like StarPU's `large_set`, found by the observed class, not by an
alternative; unlike it, in the library's own communication rather than in a test. Evidence:
[experiments/zoltan](../experiments/zoltan/README.md).

**Realm (Legion 21c0afc, 1 Dec)**: built with its MPI network and its integration tests, and
stopped at the pilot: Realm's MPI network moves data through one-sided windows
(`MPI_Win_allocate`), which Stretto does not model, so every trace is `degraded: unmodelled`
(and every run aborts with `MPI_ERR_WIN` in the container, untraced too). Evidence:
[experiments/realm](../experiments/realm/README.md).

Not built in this hunt, by cost (estimated, not measured): HPX's MPI parcelport (read only:
headers on tag 0 with `ANY_SOURCE` carry the sender's tag from an atomic counter, so data
messages are told apart until the counter wraps; HPX's build looks beyond the 3 GB and 6-job
budget), ESMF (Fortran and C++, about an hour's build). Legion/Realm: built 1 Dec, outside the
modelled fragment (above). Trilinos's Tpetra distributor and Zoltan2 directory: scouted 1 Dec
(wildcard receives in `Tpetra_Details_DistributorPlan.cpp`, `Zoltan2_Directory_Comm.cpp`), not
built (Kokkos and the Tpetra stack exceed the hunt's disk); Zoltan, of the same project, was
scanned instead (above).

## Blind scans of MPI codes without threads (3 Dec)

Declared additions after the uniform campaign, on apollo (a-p13's disk was full that day). The
three new bugs found before (HYPRE, SuperLU_DIST, QE) are in MPI codes without threads that
take messages with wildcards or probes, so these scans aim there; each follows the protocol
above (trace and analyse the shipped tests, commit the findings, then read).

**MUMPS 5.9.2 (Nov 2026)**, MPICH: its example drivers and `?simpletest` on two generated grids
(a declared deviation: the shipped inputs have 5 unknowns), 54 runs at 2 to 4 ranks; findings
committed (678a080) before `src/` was read. Probe alternatives and flag flips at the solve's
`Iprobe(ANY_SOURCE, ANY_TAG)` dispatcher, receive alternatives of the gather and scatter of the
solution, and in 21 runs an observed `2-buffering` below 4 bytes. Read after: the dispatcher
receives what it probed by status and dispatches on the tag, termination counts `TERMBWD` per
sender (FIFO keeps each sender's nodes ahead of it), the gather unpacks row indices: harmless.
The `2-buffering` is the known false alarm of a cycle through successful `MPI_Test`s (defects,
above): every one of the 76 wait nodes is the buffer module's request-freeing test; 60 of 60
untraced runs pass at 0 eager bytes. 20 of 40 forced replays finished with the control's
solution; 19 misapplied their probe pins in replay and control alike (MUMPS's polling loops
change the probe ordinal). No bug. Evidence: [experiments/mumps](../experiments/mumps/README.md).

**KaHIP 2b60f22 (master, 24 Nov)**: ParHIP with its six presets, kaffpaE and dspac on the shipped
graphs (the README's commands at 2 to 8 ranks), 86 runs, Open MPI; findings committed (9935fbe)
before the code was read. 548 670 probe alternatives at the ghost-node exchange and the
contraction and projection exchanges, all between the same two collectives; alternatives and
flips at the evolutionary exchanger; every run of the `eco` presets stopped at the 300-second
limit with each rank polling the exchanger (observed `2-blocked`). Read after: each round or
exchange has its own tag and stores by source or by global id; the exchanger runs on a
communicator of its own; `eco` runs the evolutionary phase for `2048/size` seconds by design
(untraced at 4 ranks: 512 s, exit 0). 24 of 24 forced replays of `parhip` finish with the
control's edge cut; kaffpaE's misapply their probe pins. No bug. Evidence:
[experiments/parhip](../experiments/parhip/README.md).

**SPARTA dc8edf9 (master, 23 Nov)**, the first of the LAMMPS family: 29 traced runs of its
examples at 4 ranks; findings committed (d064ba7) before the code was read. In every run that
reached its irregular communication (27), an observed `2-buffering` below 4 bytes through blocking
sends of counts and receives from any source. Read after: `Irregular` sends each destination its
count with a blocking `MPI_Send` before receiving (five routines), the code LAMMPS replaced with
`MPI_Isend` in 2017, and `RCB::compute` has LAMMPS's RCB shape: **a real bug**, latent at default
eager limits. Untraced at 0 eager bytes: 15 of 15 runs of five examples hang at start-up, every
rank in `MPI_Send` at irregular.cpp:330 (gdb); with a 36-line fix 15 of 15 pass, output unchanged
at the defaults. Report drafted, not sent. Evidence: [experiments/sparta](../experiments/sparta/README.md). SPPARKS fb933dd (8 inputs) and LIGGGHTS-PUBLIC 3d5c00f (22 tutorials, dumps left out)
were scanned the same day, not blind for this shape (a `grep` had shown it in their
`irregular.cpp`): no receive from any source in any trace, no finding. **Targeted after SPARTA**
(4 Dec, not blind): with a sorted dump added to the shipped inputs (`dump_modify ... sort id`,
which sends the dump's lines through `Irregular::create_data`), both reach the count exchange
and show the observed `2-buffering` below 4 bytes (SPPARKS 3 of 3 analysed runs that exit 0,
`irregular.cpp:186`/`:197`; LIGGGHTS 6 of 7, receive at `:610`): **real bugs**, the same as
SPARTA's, latent at default eager limits and reached through a documented option. Untraced at 0
eager bytes: SPPARKS 15 of 15 runs of three examples hang, every rank in `MPI_Send` at
irregular.cpp:186 from `Dump::sort()`, 9 of 9 pass without the sort, fix 30 of 30 pass with
output unchanged; LIGGGHTS 15 of 15 runs of three tutorials hang (ranks in `MPI_Send` at
:599 and the receive at :610 from `SortBuffer::sort()`), 9 of 9 pass without the sort, fix 30 of
30 pass with output unchanged. Reports drafted (21, 22), not sent. Evidence:
[experiments/sparta](../experiments/sparta/README.md).

**PETSc 9a50b67 (main, 2 Dec)**: a sample of its own harness (AO, IS utilities, SF, sys and PC
tests and 120 of the 832 Mat tests), 639 traced `mpiexec` calls, 291 on several ranks analysed;
findings committed (90bdd03) before the code was read. Receive alternatives at the two-sided and
message-length helpers, the memory-scalable AO and dense submatrices, probe alternatives at the
`Ibarrier` consensus: a fresh tag per call, counted, stored by source. An observed `2-buffering`
in two runs of mat ex75 at `MatGetRowMaxAbs_MPISBAIJ`, the known false alarm of a cycle through
wildcard receives (above, fixed 4 Dec: a note since): 10 of 10 untraced runs pass at 0 eager bytes. No bug. Evidence:
[experiments/petsc-suite](../experiments/petsc-suite/README.md).

**hypre 5249ac9 (master, 30 Nov)**: the regression suite's job files of eight test directories at
2 to 8 ranks, 862 runs, link-time optimised so that sites name hypre's code rather than its MPI
wrappers; findings committed (a3c10c1) before the code was read. 771 879 probe alternatives and
flips at `hypre_DataExchangeList`'s contact probe (exchange_data.c:324, :413), always of the
probe's own tag, and 811 receive alternatives at the assumed partition (par_csr_assumed_part.c:259).
Read after: contacts are received and answered by source; a call ends on a rank with its parent's
termination sweep, so a later call can only steal if it reuses the `rnum` before a deeper rank has
left, which the callers' alternation (1/2, 3/4, 4/5) or their contacting only the root rules out.
Measured: all 351 433 findings of the 811 kept traces pair messages of one call, in 545 traces
that call one `rnum` up to 22 times. 8 of 48 forced replays applied their pins and finished like
their controls, 40 misapplied them (polling). No bug. Evidence:
[experiments/hypre-suite](../experiments/hypre-suite/README.md).

**SuperLU_DIST cbe6fa1 (master, 29 Nov)**, MPI only: its CTest suite (the new CI driver and the
examples), 147 tests at 2 to 15 ranks; findings committed (4c079fa) before the code was read.
Receive alternatives at the 2D solve's `MPI_Recv(ANY_SOURCE, ANY_TAG)` loops in the 17 runs with
three or more process rows, each within its own phase's tags (no L-to-U crossing, the 3D bug's
shape: the 2D solve has a barrier between the phases, pdgstrs.c:2533); and an observed
`2-buffering` in 96 runs, the known false alarm once more: the communication trees call
`MPI_Test` once after each `MPI_Isend` and ignore the flag (comm_tree.c:161, :321; all 599 wait
nodes of the kept cycles); 35 of 35 untraced runs pass at 0 eager bytes. 30 of 30 forced replays
finish like their controls. Added the same day: the ABglobal example drivers, whose phases share
tags (36 runs, 97 960 alternatives): every alternative pairs sends of the receive's own phase, on
the shipped matrices (a crossing needs an elimination forest). No bug. Evidence:
[experiments/superlu-suite](../experiments/superlu-suite/README.md).

**LAMMPS 298d749 (develop, 30 Nov)**, MPI only: every shipped example with a parallel log, 303
runs at 2 to 8 ranks; findings committed (e9aeff2) before the code was read. Receive alternatives
at `Irregular`'s count receives (harmless: stored by source), and in every traced run of RCB
balancing (`examples/balance`, `examples/grid`; 6 runs) an observed `2-buffering` below 4 bytes
whose cycle is two blocking sends and two receives, no test in it. Read after: `RCB::compute`
sends its count to its partner with a blocking `MPI_Send` before receiving the partner's
(rcb.cpp:519-524), and the 0-byte handshake (:577-580) and `compute_old` repeat it: **a real
bug**, unsafe in the standard's terms, latent at default eager limits, the class LAMMPS fixed in
`Irregular` in 2017. Untraced at a forced eager limit of 0 payload bytes: 25 of 25 runs of the
five examples hang, every rank in `MPI_Send` at :519 (gdb); with a 22-line fix (`MPI_Isend`,
waited after the receives) 25 of 25 pass, and the thermodynamic output of 35 runs at the defaults
is identical. Report drafted, not sent. The third bug of this class found by the scans' observed
check (StarPU's `large_set`, Zoltan), while the day's other `2-buffering` findings (MUMPS,
SuperLU_DIST) were the known false alarm of successful tests. Evidence:
[experiments/lammps-suite](../experiments/lammps-suite/README.md).

**ParMETIS fc99804 and gslib 375eda2 (4 Dec)**, the two fastest builds of the day's candidates:
ParMETIS's test programs on its shipped graphs (14 runs at 2 to 4 ranks: `ptest`, `mtest`,
`parmetis` with five operation types, `pometis`) and gslib's 20 C tests at 2 to 4 ranks (60
runs, 27 of which communicate). Every run exits 0 and every analysis finishes; no trace has a
receive from any source or a probe, so there is no alternative matching and no finding of any
class: nothing to read, no bug shown. Evidence: [experiments/parmetis](../experiments/parmetis/README.md),
[experiments/gslib](../experiments/gslib/README.md).

**Trilinos 6459926 (develop, 2 Dec), Tpetra and Zoltan2**: all 142 Zoltan2 tests and 150 of
Tpetra's 295 under ctest, 292 traced launches, 243 analysed; findings committed (e17fa33) before
the code was read. Receive alternatives at `Teuchos::ireceive` from any source (145 launches):
Tpetra's `DistributorPlan::computeReceives` and Zoltan2's port of `Comm_Invert_Map`, which count
their messages with collectives first and take each sender from the status: harmless. An
observed `2-buffering` below 4 bytes in 7 Zoltan2 launches through blocking `Teuchos::send`s of
sizes: Zoltan2's `Zoltan2_Directory_Comm::exchange_sizes`, Zoltan's `Comm_Exchange_Sizes` (report
17) ported with the same order, **a real bug**, latent at default eager limits. Untraced at 0
eager bytes all eight launches with the class hang (4 in Zoltan2's exchange, 4 first in Zoltan's;
3 of these in Zoltan2's once Zoltan's is fixed); with both fixes 48 of 48 runs pass and Zoltan2's
ctest passes. Report drafted (23), not sent. Evidence:
[experiments/trilinos](../experiments/trilinos/README.md).

**p4est 35d87aa (develop, 2 Dec)** with libsc c299758: its 72 ctest tests (2 ranks) and the 69
that communicate again at 3 and 4 ranks (138 runs); findings committed (e17fa33) before the code
was read. No receive from any source; probe alternatives in 36 runs at `p4est_lnodes_recv`, the
node queries and replies of `p4est_nodes_new`, and libsc's `sc_notify_recursive` (and once its
n-ary variant, report 7's NARY mode). Read after: each probe site counts its messages per source,
receives from the probed source with the probed count and stores by source; `sc_notify` keeps a
tag per level and merges sorted lists: harmless by design. No bug. Evidence:
[experiments/p4est](../experiments/p4est/README.md).

**MUST on the seven buffering deadlocks** (5 Dec, a declared addition;
[experiments/bufdeadlocks](../experiments/bufdeadlocks/README.md)). MUST 1.11.2 at the default
eager limits reports the deadlock in 10 of 10 runs of each of Zoltan, Zoltan2, LAMMPS RCB, SPARTA,
SPPARKS and LIGGGHTS, every report with a call in a file the fix changes; plain runs at a forced
limit of 0 hang 10 of 10 for each. These six are not beyond MUST from one run: they are what its
deadlock check, which takes a standard send as blocking, is for. StarPU-MPI's is: under MUST the
library offers only `MPI_THREAD_FUNNELED` and every run hangs until T without a report, and its
deadlock (a wait on an envelope's nonblocking send) needs a limit between 12 and 32 bytes (0 of 10
hang at 0, 10 of 10 at 16).

## Blind user: the real bugs' codes without knowing the bugs (3 Dec)

A declared addition after the campaign ([experiments/blind](../experiments/blind/README.md)):
would Stretto find the races if run blind? A rule committed before any run (340b82f) derives each
bug's configuration space from public material only (shipped tests, the drivers' `-help`, the
user guides' tables of suggested values, process counts 2, 4, 8), draws 40 traced runs per bug
by a fixed seed, applies T unchanged and replays one alternative per reported site against a
control. Six bugs: HYPRE 3.2.0, SuperLU_DIST 9.3.1, QE `elph_prt`, NPB MG 2.4.1, HYPRE 2.10.1,
Cabana (the other five not run).

- **None found blind.** 230 traced runs of 215 configurations; in none does the report contain
  the bug's alternative. T reports the bug's site in 7 configurations (HYPRE 3.2.0 1, HYPRE
  2.10.1 2, SuperLU_DIST 4), with alternatives inside one exchange or one solve. By the rule's
  letter two bugs count as found (HYPRE 2.10.1, SuperLU_DIST: the bug-site replay's output
  differed from its control's), but neither difference holds in 3 rechecks: one does not recur,
  the other recurs between two controls as well.
- **False leads.** 308 reported sites that are not the bug's; 19 of their replays were judged
  "changed" by the output comparison, none holding (clock-seeded LOBPCG, line order, printed
  statistics). A printed-output oracle against one control is not a replay verdict.
- **Where the triggers are.** Outside the documented space for four: HYPRE 2.10.1 needs `ij -pout
  0` (not in `-help`; ParaSails' logging adds the closing `Allreduce`), SuperLU_DIST a reducible
  matrix (every shipped matrix is irreducible), QE a DeltaVscf file and an undocumented k point,
  NPB MG 16 or more processes (the 2-, 4- and 8-process space, run in full twice, predicts
  nothing). Inside it for two, missed for different reasons: HYPRE 3.2.0 needs two options of
  PETSc's ParaSails together (1 in 900 draws, PETSc ignoring `nlevels` alone); Cabana's drawn
  4-process test holds the bug's test case, but its L1+SP analysis ran to the 1 800 s limit.
- **Probes** (points of the space chosen knowing the bug, not blind): HYPRE 3.2.0 through PETSc
  with `nlevels` 2 and `thresh` 0.01 predicts the bug in 6 of 6 traces, and at 8 processes T's one
  replay at `ReceiveRequest` hangs (4 of 4 runs, no control hangs); `nlevels` alone predicts
  nothing. HYPRE 2.10.1 `ij -solver 8` without `-pout 0`: 0 of 6. Cabana's drawn test at L1
  alone: T reports two sites in `createWithoutTopology`, whose replays finish (no deadlock); the
  4-hour L1+SP probe was stopped unfinished.

So the campaign's 28 of 28 rests on the configuration, which the bug's knowledge supplied; the
analysis was not the limit wherever the configuration was right.

## Labelled benchmarks: MBI's value checks without hand-written twins (2 Nov)

The headline MBI score of one traced run (62 of 65, no false alarm) misses value-check programs:
`MessageRace_{Recv,Irecv}_{Send,Isend}_nok`, where rank 0 aborts unless its last payload is 3.
L1 flags their racing receive (1f). The E7 twins, written by hand knowing the labels, are not
counted. Two methods that use no twin were measured in the experiment image on the
experiment machine (Open MPI 4.1.6), at commit f6367f4:

- **With automatic L2** (re-execution, `run_mbi.py --rerun`, every rank live): 65 of 65 in each
  of 11 traced runs of the 115 programs, 0 false alarms on the 50 correct programs in every run.
  The same runs score 61 to 64 without L2 (63.27 on average). L2 finds the abort in 44 of 44
  runs of the four programs: in 19 of them the run finished cleanly, and in the other 25 it
  aborted by itself. No correct program gets any L2 claim. Of their L2 judgements, 1 422 are
  dismissed and 396 undetermined. All 396 are in the 6 correct `Allgatherv`, `Alltoall` and
  `Alltoallv` templates, where the reproduction check rejects a rank's re-execution
  (docs/l2-auto.md §5). Cost: 760 re-executions and 212 s of analysis
  per pass, summed over the programs. Evidence: `experiments/results/l2auto/mbi-<k>.csv` and
  `summary.csv` (`experiments/mbi/l2_summary.py`).
- **L1 plus forced replay** (`experiments/replay_sample.py --cls 1f --repeat 5`, on pass 1's clean
  traces): 3 of 3 of the programs the corpus run misses are confirmed. In each, the alternative
  where rank 0's second receive takes rank 3's message aborts (SIGNAL:6) in 5 of 5 replays, with
  every pin matched and each replay a valid run. Its control finishes in 5 of 5. Over all
  alternatives, 10, 7 and 11 of 15 replay-control pairs abort where the control finishes. A
  control pins only the horizon, so 4 of 15 controls of `Irecv_Send` aborted too. This is an L1
  prediction whose consequence a replay shows, not an L2 claim. Evidence:
  `experiments/results/l2auto/replay-<program>.csv`.

## Labelled benchmarks: MPI-CorrBench outside its OpenMP directory (6 Nov)

The 513 programs of MPI-CorrBench a05644b outside `openmp/` (311 erroneous, 202 correct MPICH
tests) were each run once untraced, three times traced and three times with the buffer guard,
under Open MPI 4.1.6 and MPICH 4.2. MUST 1.11.2 ran three times on each. Which programs are in
Stretto's scope was committed before any run: 28 erroneous in, 283 out, each with its reason.
Evidence: [experiments/corrbench](../experiments/corrbench/README.md).

- **In scope:** 28 of 28 flagged in every run under both MPIs.
  - 16 hang by themselves (2-blocked).
  - 12 finish and are flagged anyway: 2-buffering for the four that deadlock without eager
    buffering, 1c, 2-collective, and 3-local for the four buffer cases. Only the guarded runs
    report the buffer cases.
  - MUST flags 26 of 28; it misses the two that write a send buffer before the wait.
  - None of these programs has a wildcard, so L1 alternatives and L2 change nothing.
- **Out of scope:** 209 (Open MPI) and 191 (MPICH) of 283 are flagged, all but 3 only in runs
  that failed by themselves. MUST, whose domain these argument errors are, flags 149.
- **Correct:** under MPICH, 5 of 202 are flagged.
  - Four are real. `dtype_send`, `inactivereq` and `patterns` post several receives into one
    buffer; `sendrecv3` receives into a pending send's buffer. CorrBench labels the same shape
    erroneous elsewhere, and MUST reports all four.
  - One is a false alarm, `rqfreeb` (below).
  - MUST flags 47 of the correct programs.
  - Under Open MPI, 46 more correct one-sided programs are flagged, all in runs that hang or
    abort without the tracer too.
- **Tool defects:**
  - Fixed in 1496d9b: with payloads, a message of 2 GiB or more overflowed `MPI_Pack_size`, and
    the tracer's `MPI_Pack` aborted the program (`large_type_sendrec`, every traced run).
  - Not fixed: a receive freed with `MPI_Request_free` takes no message in the observed
    matching. The buffering profile of `rqfreeb` therefore sees its send without a receive and
    reports a deadlock below 4 bytes. The fix touches every corpus's matching (991 MBI and 194
    MPI-BugBench programs free requests), so those tables would need a rerun.

## Configuration sweep without reading (6 Nov)

The three thread races found by reading ([threads](#multithreaded-benchmarks-l1-and-l1l-since-30-oct)) come
out of a mechanical sweep of each project's shipped drivers and documented options, a grid fixed
and committed before any run ([experiments/sweep](../experiments/sweep/README.md); 2 520 cells, one
traced run each, matched after all were analysed):

| bug | cells | predicting at L1 | decided by |
|---|---|---|---|
| SLATE CALU tags | 1 695 (113 runner lines) | 3: wide `getrf_tntpiv` on 2x2, 2x1, 4x1 | shapes for every routine (the runner factors square matrices only) |
| DLA-Future copy tags | 175 (15 miniapps) | 4: `miniapp_redistribution`, unequal blocks, 2x1 and 4x1 | the block pair; matched by a criterion added after the run (the recorded site is the sender adaptor) |
| PaRSEC reshape tags | 650 (130 test registrations) | 0 within the 3 600 s analysis budget; 2 with 21 600 s (outside the rule): shipped `reshape:mt` and `reshape:mp:mt` with two virtual processes | the two-socket topology (a-p13 has one NUMA node); the budget |

The fixed thread analysis of theory-threads (e3ce53c) gives the same predicting cells and counts;
nothing else is predicted at a receive except the safe activation steals of PaRSEC above.

## SLATE leads of the configuration sweep (7 Nov)

The sweep's 1 695 SLATE cells left observed thread findings outside the CALU race and some
traced runs that timed out. Leads and tests were committed before the code was read. Evidence:
[experiments/slate-leads](../experiments/slate-leads/README.md).

- **Tool artefact, fixed (43c4c09):** every 2-thread-finalize, 2-thread-collective and
  2-collective finding (103 cells) came from a trace whose chain table (256) overflowed. The
  analysis took the merged chain of the later threads (tid -1) as one more thread, and paired
  the begins of its blocking calls with other threads' records. Now no observed finding rests
  on that chain. The sweep's 103 traces give no finding of any class; 85 cells traced again
  with a table of 4 096 (a build-time size since 37376a4) are complete and clean.
- **Real bug, not a race: `hetrf` hangs with more than one panel thread.** The panel's nested
  parallel region is inactive because `hetrf` does not raise OpenMP's max-active-levels, as
  `getrf` does, so its spinning barrier waits for a thread that never exists. The tester's
  default, half the threads, reaches it at 4 threads: 0 of 140 untraced runs of seven cells
  finish, 140 of 140 with the one-line guard. Report drafted 7 Nov, not sent.
- **Real bug, not a race: `unmtr_hb2st` (and `heev` with eigenvectors) deadlocks.** Blocking
  broadcasts of 160 kB inside OpenMP tasks, taken in a different order on each rank, leave no
  free thread to post a receive. At 4 threads 13 of 400 runs hang (4x1), 6 of 100 (1x4), `heev`
  4 of 50. Broadcasting before the tasks: 0 of 300 and 0 of 50. Report drafted 7 Nov, not sent.
- **Stretto's part:** neither bug is a matching race. The sweep's timeouts surfaced both;
  untraced series and stack dumps located them. A deadlock in a bounded pool of task threads is
  outside the model (premise P-T7).
- **Open:** with two panel threads, `hetrf` square 2x1 aborts with `std::out_of_range` in
  `tileBcast` in 3 of 110 runs; not examined.

## Recheck after the November fixes (23 Nov)

The merged fixes of November (thread orientation 1544c79, every threshold for several chains
56b8a47, the overflow chain 43c4c09, payloads of 2 GiB 1496d9b) and one more, 385f919 (a receive
freed while pending takes the head of its channel, which removes CorrBench's `rqfreeb` false
alarm), were checked against every committed result: each kept trace analysed before and after
them, and the thread campaigns whose traces were gone traced again. Evidence:
[experiments/recheck](../experiments/recheck/README.md).

- **The paper's corpora and applications do not move.** None of the 16 939 traces of the frozen
  rerun (MBI, MBB, deal.II, NPB MG, AMG, Nekbone, the replays) has a rank with several chains or a
  freed pending receive; 1 093 compared in full (all of MBI and MBB) give the same reports.
- **CorrBench outside OpenMP:** the six programs that call `MPI_Request_free`, run again under
  both MPIs: only `rqfreeb` changes, now clean; correct programs flagged 4 of 202 under MPICH (5
  before), all real, 50 under Open MPI (51).
- **MUST-vc's suite and CorrBench's OpenMP programs**, traced again: 15 of 830 reports differ,
  all on traces whose chain table overflowed, all by 43c4c09. The correct
  `concurrent_communicator_task_nesting` loses its false findings (correct runs flagged 34 of
  135, 39 before); `nondeterministic_deadlock` loses findings that rested on the overflow chain
  and is a miss (25 erroneous programs in every run, 26 before).
- **PaRSEC and DLA-Future**, their atomics campaigns traced again: the races are predicted in 10
  of 10 and 15 of 15 plain traces, 0 in the patched ones and the controls, and both analyses
  give the same report on every new trace; the counts per trace move with the runs.
- **The 1 285 other kept thread traces** (gates, idioms, the GA, Smilei and Athena++ scans, HDF5,
  Uintah's runs, the hunts): no report differs where both versions finish. The new analysis is
  slower on GA's 12 `testmult` traces, with the same reports: 3.1 to 4.2 hours against 24 to 34
  minutes, the cost of judging every threshold; 16 traces exceed 3 hours in both versions.
- **Not rechecked:** the campaigns whose traces were deleted (Uintah's, MADNESS's and StarPU's
  scans, SLATE's cells of 30 Oct); the sweep's traces were re-analysed when it was merged.

## The uniform campaign (25 Nov to 30 Nov)

One rule for every tool and subject, fixed before the first run
([experiments/protocol/RULE.md](../experiments/protocol/RULE.md)): 40 runs per configuration and
version, one machine, MUST 1.11.2 only, NINJA's random mode in the main table. Tables:
[docs/results.md](results.md), E12; the cluster's replication, E12b.

- **What held.** Stretto reveals every application bug in nearly every traced run (MFEM's in 67 of
  80, the others 73 to 320 of as many), with no finding on any fix. A traced run takes 1.00 to
  1.07 times the plain one's wall time where that lasts a second or more (22 configurations). MBI: 61 of 65 at L1 in every
  pass, 65 of 65 with L2 by re-execution, no false report.
- **What changed.** On MBI the lead over random delays with 30 runs per program is 12 against 4,
  p = 0.077, no longer significant. MPI-BugBench: Stretto and MUST score alike (212 and 213). On
  CorrBench's OpenMP programs Stretto finds 20 to 23 of 59 per pass with 3 false reports, and MUST
  with ThreadSanitizer about as many. Replays confirm PaRSEC's race in 35 of 40 sampled
  alternatives, SLATE's in 7 of 40 and DLA-Future's in none.
- **Other tools.** MUST fails on every run of PETSc's `ex2` and of MFEM's driver. Under MUST,
  stempy's race strikes in 79 of 80 runs, against none of 80 plain ones.
- **Harness defects found by reading the tables**, each declared and rerun:
  - amendment 42: MUST-vc runs whose program died were counted as missed;
  - amendment 43: the re-execution shim was never built, so L2 decided nothing in any of 1 150
    rows;
  - amendment 44: MBI's traced and L2 blocks shared one work directory and ran pass for pass at
    once. Rerun apart, the traced block gives the same 61 of 65.
- **Across nodes** (E11b, E12b). One trace analysed on the cluster gives the server's records,
  wildcards and 1f findings for LU, AMG and HYPRE. AMG's replays at 128 ranks on two nodes left a
  probe pin unmatched in 3 of 10, where every replay up to 64 ranks matched. The campaign's protocol
  ran there for 8 subjects on 2 or 3 nodes, every tool (NINJA and MUST 1 Dec, plain, Stretto and
  delays collect 1228904; MUST built natively, its release URL now a landing page): 23 of 515
  cells and 1 of 30 replay rows differ after Holm's correction (43 cells where a tool failed in
  most runs not tested), no fixed version revealing anything. Stretto's traced runs and the
  random delays differ in no cell (Cabana at 4 ranks reported 32 of 40, and its rerun
  1233414 32 and 35 of 40, against 40 of 40 on one machine, not significant after Holm). The
  rerun's kept traces (not committed: they carry the cluster's home path) explain it: across nodes
  the bug itself happened in 20 and 15 of the 40 traced runs, as in the plain runs, a round-1
  wildcard receive taking a second message of the same sender. Where it happened on one or two of
  the four ranks, a rank left with a correct match still gives the predicted deadlock; in the 8
  and 5 runs where it happened on three, every report shows the observed hang (three ranks
  blocked in `MPI_Waitall`, the round's sends never received), but no alternative is left to
  predict one, and Cabana's rule, fixed in advance, counts only a predicted deadlock. So Stretto
  reported the bug or its hang in every bug run there; no traced run on one machine took two
  messages of one sender on three ranks. The nodes themselves reveal more: plain runs show the bug in 416
  of 1 284 bug runs against 123 of 1 560, higher in 11 cells, among them SuperLU_DIST's new 3D-solve
  race in 14 to 38 of 40 (0 to 3 on one machine), stempy 31 and 35 of 40 (0), MFEM at 8 ranks
  and Cabana. NINJA's gains follow the plain rates on stempy and SuperLU_DIST; on Cabana at 3
  ranks they do not (plain 1 of 40, NINJA 36 and 40, its no-noise check 10 of 10). NINJA's
  application mode is lower on HYPRE 3.2.0 at 8 ranks. The one replay row lower on the nodes,
  SuperLU_DIST's blk8x10 under MPICH (17 against 35 of 40 confirmed), is controls that hang there as
  the plain runs do. So the claim that the bugs need prediction to be seen holds on one node; across
  nodes, in the configurations chosen to trigger them, several show up unaided: the documented
  bugs of stempy, MFEM and Cabana, which users hit, and SuperLU_DIST's new race. Stretto's
  predictions agree with the server's (paper wording of 3 Dec).
- **Exhaustive verifiers measured** (E12c, 1 Dec; `experiments/mbi/verifiers`). MBI's own scripts
  and 300 s timeout on the same 115 programs. ISP 0.3.1 finds 62 of 65 with 5 false reports (F1
  0.94), 6 tool errors and 1 timeout, all on the 18 programs with `MPI_Bsend` or persistent
  requests, which its wrappers lose; on the other 97 it is exact (F1 1.00; Stretto 0.96 at L1,
  1.00 with L2) and finds the four payload-checked races L1 misses, in 0.6 s per program. On
  these small programs the cost of exploring every match, the paper's argument against
  verifiers, does not show; the argument has to rest on applications. MPI-SV 1.0 finds 34 with
  12 false reports (deadlocks on correct collective races; F1 0.61). CIVL 1.21 has no
  `MPI_Isend`, `MPI_Irecv` or `MPI_Wait` and judges 13 programs (F1 0.14 over all). CIVL needs
  Java 11 (under 17 it rejects every program); ISP's tarball is gone, built from a 0.3.1 mirror.
- **The closest competitors measured** (E12c, 3 Dec, a declared addition;
  `experiments/competitors`). Code is public for MOPPER, Hermes, SIMIAN, DAMPI and the ASE 2020
  prototype; none found for the match-pair and match-set papers or MAAPED. On the 115 MBI programs
  (MBI's scripts, 300 s): MOPPER 61 found, 10 false reports (F1 0.90; 4 TP and 4 FP from its SAT
  encoding, the rest ISP's own interleaving); Hermes 54/6 as MBI builds it (55 crashes,
  `ServerSocket.cpp:220`), 57/9 on Ubuntu 16.04; SIMIAN 59/9 (14 unsupported calls); DAMPI 52/5
  (54 in another run; finds the 4 payload-checked races by rerunning, misses the 8 buffering
  errors). Stretto 61/0 (F1 0.97). The ASE 2020 prototype does not build (Z3's 2012 API, two
  missing classes) and reads no program. HYPRE 3.2.0 ex5: MOPPER and ISP deadlock in their own
  interleavings on the fixed and race-free configurations too (no verdict); DAMPI cannot link it
  (MPI-3 call, P^nMPI needs MPICH2 1.4). NPB MG: DAMPI records no nondeterminism and misses the bug.
- **MBI's other point-to-point categories** (E12e, 3 Dec, a declared addition;
  `experiments/mbi-p2p`). Every MBI program with a wildcard or probe is in the 115. The 220 other
  point-to-point programs (207 erroneous), campaign settings, 10 passes: Stretto 76 per pass, 65
  of the 81 the matching decides (it misses the 16 that deadlock only if a bcast, scatter or scan
  synchronises, which its model does not assume), 4 false reports, all MBI mislabels
  (`P2PCallMatching_*_ok` deadlock at zero buffering; MUST reports them too); MUST 189 to 191 (81
  of 81); delays 145. The rest (invalid arguments, datatype mismatch, request lifecycle, local
  concurrency, input-dependent calls) is outside matching. Stretto and delays on apollo (a-p13's
  disk was full), MUST on a-p13.
- **The fast check's acceptances, rechecked** (1 Dec; README, "The fast check's acceptances,
  confirmed by the generic check"). With the generic check judging every acceptance of the fast
  check, at any trace size, the campaign's traces give the same reports: 206 646 accepted items
  on 1 280 bug traces and 200 532 on 1 120 fix traces, all confirmed with the same horizon, and
  none of 1 159 fast rejections accepted. SuperLU_DIST's `mhd3200b` traces do not finish in 2 h;
  there the 81 steals counted as the bug are confirmed alone (`--bug-only`).
- **What a user sees without knowing the bug** (3 Dec, a declared addition after the campaign;
  [protocol README](../experiments/protocol/README.md), "What a user sees, and a triage rule";
  `experiments/results/triage/`). Every kept trace analysed again gives its row's report. The
  reports do not tell a bug from its fix by site: a median of 3 sites with predicted findings per
  trace on both versions, the bug's site in every bug trace and the bug's function in 840 of 1 120
  fix traces. The 680 fix traces "with alternatives of the bug's class elsewhere" (tab:cost) have
  them in the bug's own function, at the call the fix left in place (tags, order or barrier
  changed); 600 also elsewhere. Nine of the eleven bugs are named by warnings; only Cabana's (1d at
  L1+SP) and LAMMPS's (observed 2-buffering) by error classes; SuperLU_DIST's observed buffering
  dependence sets exit status 1 on both versions. A triage rule declared before computing it (a
  site with predicted findings in half of the traces, one replay each) finds the bug's site in 28
  of 28 configurations but reports 83 sites on the 28 fixes; over error classes only it finds
  Cabana alone. Telling them apart takes the replays: 7 094 of 7 099 earlier replays of non-bug
  alternatives (HYPRE, deal.II, SuperLU_DIST, both versions) ran like their controls, but at the
  bug's site the bug's alternatives can be few (40 of 19 393 on `mhd3200b`). Thread bugs separate
  cleanly: receive alternatives only where the bug can strike. One table of all bugs, how found and
  replay verdicts with reasons: `experiments/results/evidence/evidence.csv`.
- **Forced replays on the fixes** (3 Dec, a declared addition; sampling and verdict rule committed
  before the first replay, [protocol README](../experiments/protocol/README.md), "Forced replays on
  the fixes"; `experiments/results/fixreplays/`). Every lead on the eight fixes that have any (one
  alternative per site the triage rule reports, and up to 10 of the bug's class at the bug's
  function, seeded) was forced with its control on the fixed program. Of the 225 with pins, 224 ran
  like their control and 1 was not realised; none changed the outcome. On the versions with the bug
  the campaign confirmed 649 of 732. So a forced replay tells each bug from its fix, including at
  the bug's own call site. QE's, NPB MG's and stempy's fixes, and the thread bugs' fixed cells, have
  nothing to replay.
- **RQ1, RQ3 and RQ4 at one clean commit** (5 Dec, apollo, 45402de;
  [experiments/results/rerun-45402de](../experiments/results/rerun-45402de/README.md), kept apart
  from the committed tables). RQ3's and RQ4's claims hold, their counts move by a few programs.
  RQ1's fail: E6 now counts 36 unsound pairs and 8 unconfirmed contained deadlocks, all on the
  multithreaded idioms added after 22 Oct, which E6's one-program-per-rank explorer does not model
  (a guess, unchecked); 28 of Nekbone's 30 sampled replays did not match their pins (unexplained).
  Both explained and fixed later the same day: "Rerun at one clean commit" below.
  RQ2 was still running.
- **Ablations on the kept traces** (5 Dec, a declared addition; [protocol
  README](../experiments/protocol/README.md), "Ablations"; `experiments/results/ablations/`). The
  2 240 main traces analysed again reproduce every classifier count. Without SP Cabana's bug is
  lost (and its analysis drops from 342 s to 0.01 s); at L1 only Cabana's and LAMMPS's; with B
  fixed at 0 HYPRE 3.2.0's, NPB MG's and 33 of HYPRE 2.10.1's 73; with B fixed at infinity
  LAMMPS's and half of Cabana's. Read bounds are not used by the campaign. The generic check
  agrees with the indexed one on all 503 sampled traces it finished, at up to 130 times the time
  (57 of 560 past 30 minutes).
- **End to end from one run** (5 Dec, a declared addition, rule committed before computing it;
  [protocol README](../experiments/protocol/README.md), "End-to-end cell";
  `experiments/results/endtoend/`). Per traced run, T on the run's own report and at most three
  forced replays judged by the version's own judge, a run revealing only on a changed outcome:
  255 of 1 120 bug runs reveal their bug (SuperLU_DIST 140/320, QE 19/40, deal.II NBX 13/80,
  deal.II rc1 3/40, stempy 80/80), 0 of 1 120 fix runs raise a false alarm, at 4 457 replays (689
  minutes). HYPRE 2.10.1, HYPRE 3.2.0, NPB MG, Cabana, MFEM and LAMMPS reveal nothing this way:
  the replays reach the bug's site, but the site's first pinned alternative is not the bug's. The
  campaign's 28 of 28 for T rests on knowing which alternative to replay.
- **Multiplicity** (5 Dec, the committed rows re-tested; `tables.py`, docs/results.md E12). Per
  MBI program over the ten paired passes (McNemar), Stretto is ahead of MUST, the delays and NINJA
  on 16, 21 and 25 programs at p < 0.05 raw, and on none after Holm over MBI's family of 109 tests
  (ten paired passes give at best p = 0.002). In that family the sign test against MUST (p = 0.0039
  raw) becomes 0.29; over the five pooled tests alone it is 0.012, and the permutation tests
  against MUST and the delays stay below 0.001. On the applications, Fisher per configuration with
  Holm over the table's 107 tests: 91 comparisons significant, all with Stretto ahead; not
  significant are deal.II 9.3.0-rc1 against the delays and NINJA (38 and 40 of 40), MFEM against
  both (p = 0.052 adjusted), stempy and LAMMPS against MUST, and 4 of SuperLU_DIST's 8
  configurations against the delays and 2 against NINJA. Intervals are now given per configuration
  beside the pooled cells.
- **The 45 amendments in one table** (5 Dec, docs/results.md E12, generated by `tables.py` from
  RULE.md and the rows): 34 made before the counted runs (none moved a row), 8 during them and 3
  after. By reading, 20 are neutral, 9 favour MUST (its layout, warm-up, ThreadSanitizer cells,
  error counting), 4 favour Stretto and 2 go against it, 3 favour the testing baselines' symptom.
  Seven moved counted rows, 15 025 in all, most of them by moving MUST's CorrBench passes to other
  hosts (37) and by superseding Stretto's MBI blocks (43, 44).

## Theory audit (5 Dec)

Statements and proofs in [docs/theory](theory/README.md); no committed cell changed.

- **Fast check proved equal to the generic check, given the closure** (`fast-check.tex`): on any
  closed prefix, its obligation test and its two reachability queries in the observed graph decide
  exactly what the generic check decides. So its acceptances are sound whenever its closure is
  closed, and its cycle rejections are never "conservative" (the campaign's 1 159 were all
  confirmed). The closure itself stays tested: 815 608 campaign acceptances with identical
  horizons. Making the generic check the default would cost about 96 times the campaign's analysis
  time on the subjects with fast checks (18 CPU-minutes to about 29 CPU-hours). Tests
  `test_least.FastGraphStepExact`.
- **Exact check for single-change alternatives** (`single-change-class.tex`, `stretto.least`):
  the ancestors of the new match in the alternative's graph over the whole trace decide exactly
  whether some execution of SP(trace) realises the change with every other match as recorded.
  The check accepts everything the horizon check accepts, and strictly more (the appendix's
  monotonicity witness). Rule H6 is stronger than necessary; its weak form (deprivation), which
  the code has used since 26 Oct while the paper says it does not, is proved sound. Tests
  `test_least.LeastClosure` (dominance on 40 random runs and 20 E6 programs, soundness against
  the explorer on E6 programs).
- **All steals of eager messages share one horizon per receive** (`complexity.tex`): decided in
  total time O(P_w (n + m) log n + W) by one chained closure per rank, against one closure per
  steal. The NP-hardness of the several-changes problem was not established; the reasons are
  stated (rule H1 removes the gadgets of the known reductions).
- **Explorer reduction proved sound** (`explorer-reduction.tex`): the persistent-set reduction
  reaches every terminal state of the unreduced explorer under four stated premises. Fuzzing:
  16 491 random programs, no difference. Defect found: `explore()` kept one outcome per `sig()`,
  which left out the sends issued (`sent`, `ncoll`). So an L2 twin whose sends depend on a
  `Waitany` index could lose an execution, and with it an L2 "diverges in every execution" claim
  or dismissal. Fixed 6 Dec (a9d2aa6); see the next entry.
- **Explorer outcomes deduplicated by the theorem's observation** (6 Dec, a9d2aa6). The defect was
  found by the reduction proof. `Outcome.sig()` now holds the sends issued, the collective counts
  and the final positions. Errors, undetermined ranks and probe results count as sets, and marks
  as a multiset. A collective group that never fires after its last issue now has its name
  mismatch recorded at the terminal state, so premise (P3) of the theorem keeps only "every
  communicator is named".
  - The tests `SigHidesSent`, `RawSigOrder` and `RootOutsideCommunicator` pass. The full unit
    suite passes: 727 tests, 52 skipped (`stretto-exp:24.04`, a-p13).
  - No report and no L2 claim changed. `report_diff.py` against main 60c5dc0 (text and `--json`)
    compared the 503 corpus traces of the last corpus run, the 84 golden traces and 100 of E6's
    random programs: 0 of 1 374 comparisons differ. `experiments/l2_diff.py` compared both
    versions on the same traces in three settings:
    - E7's hand-written twins on the corpus MBI traces: 4 programs, same claims.
    - The idiom twins on the golden Open MPI traces: 10 idioms, same claims.
    - Automatic L2 by re-execution, on one new `run_mbi.py --rerun` pass of the 115 MBI
      programs: 115 reports, 14 with L2 findings, 155 dismissals and 48 undetermined judgements,
      the same with both versions. The abort is found in the four value-check programs, as in
      `results/l2auto`.
  - So no committed L2 claim or dismissal was wrong. On these corpora no twin's continuation
    depends on a result that the matching leaves open, which is what the defect needs.
- **Thread numbers** (`thread-numbers.md`): 37 of the paper's 45 thread macros were computed after
  the proof fixes of 6 Nov (1544c79, 56b8a47). 6 come from the atomics CSVs of 1 Nov, and 2 are
  partly from earlier scans. The HDF5 Subfiling atomics counts were not rechecked.
- **HDF5 Subfiling atomics rerun** (6 Dec, a declared addition; `experiments/subfiling`, README
  "Rerun at the current code", da3b9af). The uninstrumented build now has 3 data alternatives in
  13 traces, none across pools, against 60 with 56 across pools on 1 Nov. The instrumented builds
  are unchanged: 5 and 0 in 13 traces each.
  - The thread fixes of 6 Nov change no count on the same traces (70 = 70, 3 = 3).
  - The tracer's lock fix of 2 Nov (04d9f71, found by bisection) removed the cross-pool
    over-predictions without the atomics.
  - So the paper's "55 gone with the atomics" for HDF5 no longer holds, and the macros are
    regenerated.
  - The other four pre-fix thread macros are unaffected (`docs/theory/thread-numbers.md`,
    update of 6 Dec): one is an observed count read from happens-before, one a tracer timing,
    and two are patch sizes.

## Rerun at one clean commit: four differences explained (5 Dec)

The rerun of RQ1 at 45402de on apollo (`experiments/results/rerun-45402de`) differed from the
tables of 22 Oct in four places. Evidence and the rerun's own tables:
`experiments/results/rerun-45402de/` (the rerun's own tables as `rerun_*.csv`). No committed cell
changed.

- **E6 on threaded idioms: a defect of the comparison, not of the check.** `nEsixUnsound` 0 -> 36
  and `nEsixLdeadUnsound` 0 -> 8 (72 and 16 with read bounds), all on the idioms with threads or
  tasks added after 22 Oct. E6's single-path explorer made each chain a rank of its own, to which
  no message is addressed (idiom 15: the sends go to "rank 0", whose program is empty, the receives
  sit on "ranks 0.1 and 0.2"), so no execution realised any pair; its contained deadlocks were
  also judged with the single-chain `deadlock.contained_deadlock`, not the threads version the
  report uses. Fixed (75628fe, 2ebd6d6): such traces go to the explorer of several threads
  (`explore_threads.program_of_trace`: chains, reorderable critical sections, hard
  happens-before as dependencies); traces outside its fragment are rows "out of scope" with the
  reason. Rerun on the rerun's own traces at a42d3a5: 868 pairs, 0 unsound, 1 incomplete, 25
  contained deadlocks confirmed, 0 not; the 832 rows of single-chain traces are identical to the
  rerun's; of the 36 threaded pairs (10 idioms) 24 (7 idioms) are compared, all accepted and all
  realised, and 12 (idioms 16 and 17: a probe; 47: a created communicator) are out of scope. With
  read bounds the same per bound (1 736 pairs, 0 unsound, 294 contained deadlocks confirmed, 0
  not; 48 threaded pairs compared, 24 out of scope). The threads version of the contained-deadlock
  test claims none of the 8 (16).
- **Nekbone's sampled replays: a defect of the replay check.** 28 of 30 "not matched" (all matched
  on 22 Oct). Since 28 Oct (a1befb9) a replay trace over 200 MB is not read, and Nekbone's are
  about 1 GB, so its pins were judged from the report lines in mpirun's merged stderr, which cuts
  lines apart: replaying three of the rerun's alternatives again, the one with 831 pins had 4
  lines glued to others and a required "matched" line lost, while the same replay judged from its
  trace (limit lifted) matched and was a run of the program, as on 22 Oct. The pins, the trace
  format and the tracer were not the cause. Fixed (bcad2a1): the library also writes its lines to
  pin-<rank>.log in the trace directory, and the judge counts those; a cut line no longer
  swallows the line glued to it. The rerun's 30 alternatives replayed at a42d3a5 with the
  rerun's trace: 30 of 30 matched and finished, 30 controls matched and finished
  (`nekbone_pinlog.csv`); their traces are still too large to be judged as runs of the program.
  AMG (traces under the limit): the rerun's one unmatched replay, a probe flip whose replay and
  control both lacked their line (flips are read from the report lines only), now matches, 5 of 5
  times. But AMG's sample now draws probe flips, which did not exist on 22 Oct, and another flip
  (`iprobe(1, 29293)`) is not matched in 2 of 5 repeats: the replay library reports "flip pin
  key=2509 unused", its target call never came, since a flip is named by the count of the rank's
  earlier calls other than failed polls and that count differed in those runs; the replays still
  finished and were runs of the program. So on AMG 29 of 30 matched (`amg_pinlog.csv`,
  `amg_flip_repeat.csv`): a limit of flip replays, not fixed, and the claim "every AMG replay
  matched its pins" no longer holds as stated.
- **`nValidMBICommitted` 76 -> 73, `nValidReadsCommitted` 67 -> 63: run-to-run variation,
  mislabelled.** They count one replay per finding of the corpus run's single traced run per
  program. 12 MBI programs have other findings in the rerun; 11 of them vary among the ten
  traced runs of `results/reps/` at the committed code, 9 have a trace of another length, and the
  12th (`MessageRace_Gather_Send_Irecv_nok`) shows the shape its sibling programs show in other
  runs (`run_variation.py`, `mbi_variation.csv` there). No analysis change is involved. The
  claims check had them, and the MBI and read-bound replay counts, among the numbers the inputs
  fix; now among the run-dependent ones (49aadbd). `nValid{MBI,Reads}SamePins` (75 -> 40,
  67 -> 45) compare the replays of 22 Oct with the new corpus run, and hold only when RQ6's
  validity replays are rerun from the same corpus run.
- **`test_buffers.Replays.test_38_openmpi`: not flaky, decided by the container.** Below the
  4 000-byte limit idiom 38's outcome is Open MPI's single copy's: with it (Docker 29 on apollo)
  the receiver's get runs inside `MPI_Irecv`, before the write ("changed", 10 of 10); where the
  container refuses `process_vm_readv` (Docker 20.10 on the experiment machine) the get fails and
  the message comes later ("intact", 10 of 10, one EPERM each); with single copy off the first part
  travels with the rendezvous header ("changed", 10 of 10 on both). Both orders are predicted
  executions. The test now expects the outcome of the container's mode (94b60f3); the committed
  thresholds row `idiom-38,openmpi,below` ("intact", verdict "consistent") is that of the
  experiment machine's Docker.

## Not yet traced

PFLOTRAN (perturbation inversion, needs three or more process groups) and SPECFEM3D (HDF5 I/O
server): read only.

VTK 9.7 c5d8bc83 `vtkPLagrangianParticleTracker` (Filters/ParallelFlowPaths, :434-545): rank 0
decides global termination from statuses it drains with `Iprobe(ANY_SOURCE, 622)`; a status
still in flight after a particle hand-over could let it terminate while a particle is live. The
shipped test `TestPLagrangianParticleTracker` (2 ranks) predicts the stale read (status-unflip,
4 per trace). With the envelope pins of 29 Oct, 40 of 40 replays of it (10 traces) applied their
pins and finished with the regression image exact (ImageError 0), and so did their controls:
in this test the stale status is harmless. At 3 or 4 ranks the test's image differs from its
baseline even without the tracer (ImageError 124 and 72), so no larger shipped setting has an
oracle. Not confirmed; inconclusive beyond the 2-rank test.

dolfinx a7b1840 `nbx_consensus_rounds` (MPI.cpp:182-290): traced and settled on 1 Dec (above,
[experiments/dolfinx](../experiments/dolfinx/README.md)): latent under the standard only.

Thread-level candidates for the multithreaded extension (read only; [threads.md](threads.md)): Uintah + hypre (a code comment in KokkosScheduler.cc documents
crashes from hypre's `Iprobe` taking a Uintah message on the shared communicator, and the
reverse hazard it leaves); Legion/Realm's MPI network in interop mode (wildcard `Irecv` with tag 1
on `MPI_COMM_WORLD`); DLA-Future (tags reused by concurrent tasks; built and confirmed 30 Oct,
above). For Uintah a build of
Core, Schedulers, Solvers and Examples with hypre (driver `Examples/solvertest1.ups`, `sus
-nthreads`) built in 6 minutes with 2 jobs on 30 Oct (above, [experiments/uintah](../experiments/uintah/README.md)). By reading, not a race: Realm's
`generate_payload_tag` (am_mpi.cc:225) uses the attribute key `MPI_TAG_UB` as the tag bound.
