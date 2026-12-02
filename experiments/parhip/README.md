# KaHIP's ParHIP and its MPI programs on the shipped graphs

A blind scan of 3 Dec 2026, a declared addition after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): the
programs are traced and analysed first, the findings committed (the pre-registration), and only
then is the communication code read at the reported sites. The reason to look here (a scouting
`grep`, unverified before the scan): ParHIP's distributed graph communication and its contraction
and projection take messages with `MPI_Iprobe(MPI_ANY_SOURCE, ...)`, and KaHIP's evolutionary
code (`lib/parallel_mh`, used by kaffpaE and by ParHIP's `eco` presets) probes with
`MPI_ANY_SOURCE, MPI_ANY_TAG`; the screen of 26 Oct read KaHIP only for its exchanger's
destructor.

KaHIP master 2b60f22 (24 Nov 2026), built with CMake, `-O2 -g1`, without `-march=native`, gcc 13,
Open MPI 4.1.6 (`build.sh`, image of
[experiments/container/Dockerfile.scan](../container/Dockerfile.scan)); `OMP_NUM_THREADS=1`.
Ran on apollo, CPUs 4-11,36-43, in place of a-p13, whose disk was full that day.

What was read before the pre-registration: `README.md` (the commands), `CMakeLists.txt` (options
and targets), the option list of `parallel/parallel_src/app/parse_parameters.h` (the preset
names) and `dspac --help`, the names of the files that call wildcard probes (the `grep` above),
and what the analysis and `stretto sites` print.

## Blind scan (pre-registration)

**What ran.** `scan.sh` (`RUNS=2`), 3 Dec 00:50-01:39 +08 (the binary-graph `dspac` case at 01:44): the cases of [cases.tsv](cases.tsv),
the commands of KaHIP's `README.md` at 2, 4 and 8 ranks instead of 24: `parhip` with each of the
six presets on the shipped graphs `rgg_n_2_15_s0` (text and binary) and `delaunay_n15` at 2 and 4
ranks (and `fastmesh`, `fastsocial` at 8), `kaffpaE` with a 5-second limit, `dspac` at 4 ranks;
each trace analysed at L1 (`--no-order --no-sp`). 86 runs. Tables:
[scan-openmpi-runs.csv](scan-openmpi-runs.csv), [scan-openmpi-sites.csv](scan-openmpi-sites.csv)
(`../scan_tables.py --no-tags`: every exchange round takes its own tag),
[alt-calls-openmpi.csv](alt-calls-openmpi.csv) (`../dolfinx/alt_calls.py`). The traces were
analysed at 07216fc.

**The runs.** 58 exit 0, with the same edge cut in both runs of a case. Every run of the `eco`
presets (`ecomesh`, `ecosocial`; 24 runs) is stopped by the 300-second limit; untraced, a run of
each at 2 ranks does not finish within 600 seconds either (on the scan's loaded processors; not
measured on idle ones). `dspac` aborts on the text graphs ("wrong file type version", before any
message) and passes on the binary one: it reads binary graphs only, a mistake of the case list,
added to with the binary graph.

**Findings, by site.** All 86 reports complete.

| # | Site | Class | Runs | Per run |
|---|---|---|---|---|
| P1 | `ghost_node_communication::receive_messages_of_neighbors`, `lib/data_structure/parallel_graph_access.h:1037` | `probe-alt`: the probe could see another neighbour's message of the same tag | 42 | 3 088-58 786 |
| P2 | the contraction, projection and block propagation (`parallel_contraction.cpp:121, :233, :307, :467, :593, :666`, `parallel_projection.cpp:128, :168`, `parallel_block_down_propagation.cpp:83, :157`, `distributed_partitioner.cpp:322`) | `probe-alt`, each exchange on its own tag | 42 | 64-2 419 |
| P3 | the evolutionary exchanger, `lib/parallel_mh/exchange/exchanger.cpp:44, :55, :252, :292`, `MPI_Iprobe(ANY_SOURCE, ANY_TAG)` | `probe-alt`, `probe-flip`, `probe-unflip` | 28 (kaffpaE and `eco`) | 4-360 |
| P4 | `lib/communication/mpi_tools.cpp:133` | flag flips | 78 | 1-14 |
| P5 | the `eco` runs: when the limit stopped them, every rank was in `MPI_Iprobe(ANY_SOURCE, ANY_TAG)` at P3's sites, polling | observed `2-blocked` ("a polling loop whose condition never became true") | 24 of 24 | one per rank |

All 548 670 alternatives that observe a message stay between the same two collectives
(`alt-calls-openmpi.csv`); 2 184 are flips, which it does not place.

**Questions for the reading.** P1, P2: does each round take one message per neighbour and store
it by its source, and does each round's tag keep it apart from the next? P3: does the exchanger
take any message in any order? P5: are the `eco` presets only slow (an evolutionary phase with a
time limit, its ranks polling between local work), or does the exchanger wait for a message that
never comes; does an untraced run on idle processors finish?

## Verdicts (after the pre-registration, 9935fbe)

Read from 01:46 +08: `parallel/parallel_src/lib/data_structure/parallel_graph_access.h:95-130,
955-1110` (the ghost-node exchange), `parallel_contraction.cpp:71-143` and the probes of
`parallel_projection.cpp`, `lib/parallel_mh/exchange/exchanger.cpp`,
`lib/parallel_mh/parallel_mh_async.cpp:36-133`, `interface/kaHIP_interface_mpi.cpp:60-75`,
`parallel/parallel_src/lib/distributed_partitioning/distributed_partitioner.cpp:100-125` and
`initial_partitioning/distributed_evolutionary_partitioning.cpp:120-175`, and
`parallel/parallel_src/app/configuration.h:43-50` (the `eco` preset).

| # | Verdict | Why |
|---|---|---|
| P1 | harmless by design | each round probes `(ANY_SOURCE, m_recv_tag)` and takes one message from each adjacent PE (`parallel_graph_access.h:1030-1048`); every message lists (global id, label) pairs of the sender's own nodes, applied by id, so their order does not matter. The round's tag is incremented on both sides (`m_send_tag++`, :959; `m_recv_tag++`, :1033) from `100*size`, so a round never takes the next round's message, and the send buffers are reused only after the previous round's `MPI_Waitall` (:1083) |
| P2 | harmless by design | each exchange sends one message to every PE with the tag `receiver + c*size`, a constant `c` per exchange (`parallel_contraction.cpp:103`, `:121`; `parallel_projection.cpp:128`, `:167`), counts one message per PE and stores it by its status's source (`inc_messages[st.MPI_SOURCE]`, :131-133); every alternative stays within one exchange |
| P3 | harmless by design | the evolutionary exchanger runs on a communicator of its own (`MPI_Comm_dup`, `kaHIP_interface_mpi.cpp:66-67`); every message is a whole partition map with the tag of its target, received by its status's source and inserted into the population by objective (`exchanger.cpp:252-292`), in any order. The destructor's drain (`:39-58`, a barrier, `Iprobe` drain, barrier, then `MPI_Cancel` of the sends) can miss a message in flight (the flips at :44, :55), but the communicator is freed after it and nothing reads it again |
| P5 | not a hang: the `eco` presets run an evolutionary initial partitioning for `2048/size` seconds (`configuration.h:48`; `distributed_evolutionary_partitioning.cpp:155`), 1 024 s at 2 ranks and 512 s at 4, longer than the scan's 300-second limit; the ranks poll the exchanger between local runs, as designed. Untraced, `parhip rgg_n_2_15_s0.graph --k 4 --preconfiguration=ecomesh` at 4 ranks exits 0 after 512 s (01:44-01:53 +08) with an edge cut of 348, below every other preset's |

**Forced replays** (`replay.sh`, [replay-openmpi.csv](replay-openmpi.csv); the programs'
options pass through `with-args.sh`): up to 10 sampled alternatives, flips included, of four
traces. Of `parhip` (`rgg` `fastmesh` at 4 ranks, `delaunay` `ultrafastsocial` at 4, binary `rgg`
`fastsocial` at 2), 24 of 24 replays applied their pins and finished with their control's edge
cut. Of `kaffpaE` (10), 8 ended with the replay library's misapplied-pin exit (86): its
time-limited loop polls a varying number of times, so the probe ordinal the pin names moves
(as in MUMPS and VTK); inconclusive.

No bug found. The scan's runs of the README's other commands give the same edge cut in both runs
of each case.

## Files

`build.sh`, `cases.tsv`, `scan.sh`, `replay.sh` with `with-args.sh`, and the tables named above.
