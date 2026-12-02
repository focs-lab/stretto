# MBI's other point-to-point categories

A declared addition after the campaign (3 Dec 2026; experiments/protocol/RULE.md is not changed,
and no committed cell is). The campaign scores MBI's 115 message-race, tag-matching, probe and
buffering programs. This directory runs the campaign's MBI pass, with its tools and settings, on
every other MBI program that calls point-to-point routines, and says per MBI error label what each
tool finds and which labels lie outside what Stretto analyses.

## Which programs

[select.py](select.py) reads the `MPI_FEATURES` block and the first verdict of each of MBI's 1 871
generated programs (c065725) and puts each in one scope ([census.csv](census.csv)):

| scope | programs | |
|---|---|---|
| campaign | 115 | the campaign's selection (`DEFAULT_SELECT["mbi"]`) |
| p2p | 220 | point-to-point calls, no one-sided ones, not in the campaign: this addition ([programs.csv](programs.csv)) |
| coll | 1 418 | collective calls only |
| rma | 118 | one-sided communication |

Two LocalConcurrency programs declare no feature at all although they call `MPI_Recv` and
`MPI_Isend`; their calls put them in p2p. **Every MBI program that names `MPI_ANY_SOURCE`,
`MPI_ANY_TAG` or a probe (88) is in the campaign's 115**, so the 220 have no wildcard and no probe:
whatever happens in them, their matching is fixed by the program.

The 220 by MBI's label: CallMatching 72 (68 CallOrdering, 4 P2PCallMatching), IHCallMatching 4,
CommunicatorMatching 9, DatatypeMatching 15, InvalidParam 91 (InvalidCommunicator 27,
InvalidDatatype 30, InvalidSrcDest 18, InvalidTag 15, InvalidBuffer 1), LocalConcurrency 8,
MissingStart 2, MissingWait 4, RequestLeak 2, and 13 correct.

## How they ran

[run.sh](run.sh), from a deployed copy at commit 9b5cce2 (every row's `commit`): the three tools
of the campaign's main MBI cells, with the campaign's commands and outcome rule
(`adapters.py annotate --suite mbi-p2p`):

- Stretto, one traced run per program (`run_mbi.py`), cell `stretto`;
- random delays D50, one run, seed 20261124 + pass (`stress_baseline.py`);
- MUST 1.11.2 without ThreadSanitizer (`suites.py must`, `--must:distributed --must:fanin 4`).

Open MPI 4.1.6 of `stretto-exp:24.04` (MUST: `stretto-must-u:24.04`), every rank bound to its own
hardware thread, R = 10 passes, T = 30 s. T was checked by amendment 15's calibration on the 13
correct programs (slowest run 0.3 s for Stretto, 0.4 s for the delays, 2.8 s for MUST, so
T = max(30, 10 x slowest) = 30 s, the campaign's). Two harness changes came first, neither
touching the campaign's programs: `suites.py` knows the selection as the suite `mbi-p2p`, and
every runner passes the arguments of MBI's header to the program (commit "mbi: Pass the
arguments of MBI's header", needed by the eight InputHazardCallOrdering programs).

**Machines** (every row has its `host`). The experiment machine's disk was full on 2 Dec, so
Stretto's and the random delays' passes ran on the second machine (apollo), CPUs 12-15 and 44-47 of
node 0, two passes at a time on 4 hardware threads each; its images are built from the same
Dockerfiles but are not the experiment machine's. Once the disk had room, MUST's ten passes ran
on the experiment machine (a-p13), in its own `stretto-must-u:24.04`, CPUs 10-17 and 50-57, two
passes at a time on 8 hardware threads each, from the same commit and with `run.sh`'s commands
(its copy there turned Docker's logging off, `--log-driver none`, as `run.sh` now does); the MUST
stage of the apollo script was stopped when it reached it, before any MUST row there.
`collect.py` joins the passes of both machines into the block tables.

Results: `results/mbi-p2p/openmpi-{stretto-traced,delays-D50,must-1.11.2}.csv`;
[summary.py](summary.py) gives [per_category.csv](per_category.csv), and
`experiments/tables.py` section E12e the macros `MbiPtp*`.

## Per category

Programs found per pass, the mean over the 10 passes with the range where it varies (no tool
failure in any pass); on correct programs, false reports. The campaign's 115 above for comparison
(its committed rows, experiment machine).

| scope | MBI label | programs | Stretto | MUST 1.11.2 | delays D50 | what decides it |
|---|---|---|---|---|---|---|
| campaign | BufferingHazard | 12 | 12 | 12 | 0 | matching under bounded buffering (the threshold) |
| campaign | CallMatching | 4 | 4 | 0 | 4 | matching: an order of calls whose matches block each other |
| campaign | MessageRace | 34 | 30 | 24.7 (21-29) | 19 (15-23) | matching: which send a wildcard receive takes |
| campaign | TagMatching | 15 | 15 | 15 | 15 | matching: a tag that no send carries |
| campaign | correct (false reports) | 50 | 0 | 6 | 0 | correct programs (false reports) |
| p2p | CallMatching | 72 | 56 | 72 | 44 | matching: an order of calls whose matches block each other |
| p2p | CommunicatorMatching | 9 | 9 | 9 | 9 | matching: a communicator that no send uses |
| p2p | DatatypeMatching | 15 | 0 | 15 | 0 | type signature: the match is right, its datatypes differ |
| p2p | IHCallMatching | 4 | 0 | 0 | 0 | input: the calls depend on the program's argument |
| p2p | InvalidBuffer | 1 | 0 | 1 | 0 | argument: a local check of one call |
| p2p | InvalidCommunicator | 27 | 0 | 27 | 27 | argument: a local check of one call |
| p2p | InvalidDatatype | 30 | 0 | 30 | 30 | argument: a local check of one call |
| p2p | InvalidSrcDest | 18 | 9 | 17.2 (16-18) | 18 | argument: a local check of one call |
| p2p | InvalidTag | 15 | 0 | 15 | 15 | argument: a local check of one call |
| p2p | LocalConcurrency | 8 | 0 | 0 | 0 | local buffer access before completion (the buffer guard's cell) |
| p2p | MissingStart | 2 | 2 | 2 | 2 | request lifecycle |
| p2p | MissingWait | 4 | 0 | 0 | 0 | request lifecycle |
| p2p | RequestLeak | 2 | 0 | 2 | 0 | request lifecycle |
| p2p | correct (false reports) | 13 | 4 | 4 | 0 | correct programs (false reports) |

Over the 207 labelled errors of the 220: Stretto 76 in every pass (65 of the 81 decided by the
matching), MUST 189 to 191 (81 of 81), the random delays 145 in every pass (53 of 81); 4 false
reports of 13 for Stretto and MUST in every pass, none for the delays.

## Scope, in the paper's terms

None of the 220 has a wildcard receive or a probe, so none has an alternative matching: the
only reports Stretto can make on them are about the observed matching (a blocked call, a
deadlock below a buffering threshold, a collective a rank never reaches, an unreceived send).

- **Decided by the matching, in scope** (CallMatching, CommunicatorMatching: 81 programs).
  Stretto reports 65 in every pass. The 16 it misses are `CallOrdering_{Recv,Irecv}_{Send,Isend}_
  {Bcast,Scatter,Scan,Exscan}_nok`: rank 1 receives before the collective, rank 0 sends after it.
  They deadlock only where the root of a broadcast or scatter, or a scan member, waits for ranks
  it does not need data from. MPI allows that but does not require it, and Stretto's model gives a
  rooted collective only its guaranteed edges (root to others; scan members from lower ranks), so
  its deadlock claims hold for every conforming implementation and these are not claimed. MUST
  reports all 72 in every pass. The 4 programs MBI labels correct
  among the P2PCallMatching ones (`P2PCallMatching_*_ok`, run with `$zero_buffer`) exchange
  head-to-head sends whose waits come before the receives; they deadlock when the sends are not
  buffered, and Stretto (2-buffering) and MUST report them in every pass.
  These are the 4 false reports of both; MBI's label is wrong for a zero-buffer run.
- **Decided by the input** (IHCallMatching: 4). The calls depend on the program's argument; run
  with MBI's first argument, the program is correct, and no tool reports it. A trace of one input
  says nothing about another input's calls.
- **Decided by one call's arguments** (InvalidParam: 91; DatatypeMatching: 15). An invalid rank,
  tag, communicator or datatype is a local check of one call; a datatype mismatch leaves the
  matching as it is and breaks the type signature. Stretto checks neither. Where the MPI library
  rejects the call, the run fails by itself (observed, not reported, by the campaign's rule); the
  9 InvalidSrcDest programs Stretto reports are invalid sources whose receive then blocks for good.
  MUST, whose domain these errors are, finds nearly all; the random delays "find" those whose run
  fails by itself in every run.
- **Request lifecycle** (MissingStart 2, MissingWait 4, RequestLeak 2). Stretto reports the two
  missing starts, whose runs block; a missing wait or a leaked request changes no
  matching.
- **Local concurrency** (8): a buffer used before its operation completes. This is the buffer
  guard's class (3-local), a separate appendix cell in the campaign that its MBI pass does not
  run; MUST without ThreadSanitizer does not check it either.

So within MBI, the 115 programs are exactly those where a matching can change; the other
point-to-point categories are either decided by the observed matching (where Stretto reports
what any run shows, as MUST does, except rooted collectives it does not assume to synchronise), or
not about matching at all.
