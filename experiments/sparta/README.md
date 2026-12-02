# The LAMMPS family: SPARTA, SPPARKS and LIGGGHTS

Blind scans of 4 Dec 2026, declared additions after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): the
shipped examples are traced and analysed first, the findings committed (the pre-registration),
and only then is the code read at the reported sites. The reason to look here: LAMMPS's RCB had
a blocking send before its receive between partners ([experiments/lammps-suite](../lammps-suite)),
and LAMMPS fixed the same shape in its `Irregular` in 2017; SPARTA (DSMC), SPPARKS (kinetic Monte
Carlo) and LIGGGHTS (granular, a LAMMPS fork) share LAMMPS's design and have an `irregular.cpp`,
SPARTA an `rcb.cpp` too.

Built by `build.sh` (gcc 13, Open MPI 4.1.6, `-O2 -g1`, image of
[experiments/container/Dockerfile.scan](../container/Dockerfile.scan)): SPARTA master dc8edf9
(23 Nov 2026, CMake preset `mpi`, no packages), SPPARKS master fb933dd (9 Oct 2025, `make mpi`
without JPEG and PNG), LIGGGHTS-PUBLIC master 3d5c00f (7 Jun 2024, `make mpi` without VTK). Ran on
apollo, CPUs 4-11,36-43. What was read before the pre-registrations: the build files, the names
of the source files (`irregular.cpp`, `rcb.cpp`), the lists of example inputs and logs, a `grep`
of the inputs for `rcb` (140 of SPARTA's inputs balance with RCB), and what the analysis and
`stretto sites` print.

## SPARTA: blind scan (pre-registration)

**What ran.** `scan.sh` (`CODE=sparta`, `RUNS=1`, 4 ranks), 3-4 Dec: the 128 inputs that ship a log
of a run on 4 processes ([cases-run.tsv](cases-run.tsv)) were started in order with a 300-second
limit; after 8, which showed the same finding each, the scan was narrowed to the first input of
each of the 37 example directories with a 180-second limit, and stopped after 29 runs in all
(three analyses running past 15 minutes were stopped and dropped, the other directories never
started). Tables: [scan-openmpi-runs.csv](scan-openmpi-runs.csv),
[scan-openmpi-sites.csv](scan-openmpi-sites.csv) (`--no-tags`),
[cycles-openmpi.csv](cycles-openmpi.csv). Analysed with the analysis of 5a3b040 (the poll fix).

**The runs.** 27 exit 0; 2 stop with an error of their own (`python` needs embedded Python;
`explicit2implicit` a missing file); one analysis ran past its limit, one trace is above the
bound.

**Findings, by site.**

| # | Site | Class | Runs (of 29) | Per run |
|---|---|---|---|---|
| P1 | `Irregular::create_data_uniform` (`src/irregular.cpp:330` send, `:341` receive), `create_data_variable` (`:664`, `:675`), `augment_data_uniform` (`:754`, `:764`) | observed `2-buffering`: the observed run deadlocks below an eager limit of 4 bytes; every cycle is blocking standard-mode sends of 4 bytes and receives from any source at these lines | 27 (every run that reached the irregular communication, the two failing ones included) | 1 |
| P2 | the receives from any source at `irregular.cpp:180` (`create_procs`), `:341`, `:675`, `:764` (and four addresses `stretto sites` did not name in one run) | `1f` (another sender of the same shape) | 27 | 42-36 024 (350 474 in all) |

**Questions for the reading.** P1: do these routines send each destination its count with a
blocking `MPI_Send` before receiving the counts from any source (the shape LAMMPS removed from
its `Irregular` in 2017, 411c069b), so that two ranks sending to each other wait in their sends
unless MPI buffers 4 bytes? Does an untraced run hang with Open MPI's eager limit forced to 0
payload bytes, and does a nonblocking send remove that without changing the output? P2: are
the counts stored with their status's source?

## SPARTA: verdicts (after the pre-registration, d064ba7)

Read from 04:20 +08 on 4 Dec: `src/irregular.cpp:160-215, 320-385, 495-555, 655-680, 745-775`, and,
by a `grep` for the same shape, `src/rcb.cpp:485-560`.

| # | Verdict | Why |
|---|---|---|
| P1 | **a real bug, latent at the default eager limits**: SPARTA deadlocks when the MPI library does not buffer a 4-byte message | `Irregular::create_procs` (`:174`, 0 bytes), `create_data_uniform` (`:330`, and `:502` in `create_data_uniform_grouped`), `create_data_variable` (`:664`) and `augment_data_uniform` (`:754`) send each destination its count with a blocking `MPI_Send` and only then receive the counts with `MPI_Recv(MPI_ANY_SOURCE)`; two ranks that send to each other wait in their sends unless the library buffers the message. This is the code LAMMPS fixed in its `Irregular` on 17 Mar 2017 (411c069b, "Prevent possible deadlock", `MPI_Isend`), never ported to SPARTA. `Grid::acquire_ghosts` reaches it at the start of every run with more than one rank (the stacks below). `RCB::compute` has LAMMPS's RCB shape too (`rcb.cpp:492-497`, `:555-558`), fixed in the same patch; that path is not shown separately, since the irregular deadlock comes first |
| P2 | harmless by design | the counts are stored with their status's source (`proc_recv[i] = status->MPI_SOURCE`, `size_recv[proc2recv[...]]`), and the data exchange that follows (`exchange_uniform`, `exchange_variable`) posts all its receives before its sends, after the barrier that ends each `create_*` |

The fix ([fix-irregular-rcb.patch](fix-irregular-rcb.patch), 36 changed lines): the counts and
the handshakes go out with `MPI_Isend` and are waited for after the receives.

**Confirmation** (`eager.sh`, untraced, [eager-openmpi.csv](eager-openmpi.csv), 4 Dec): five of the
examples (`ablation.3d`, `circle.adjust`, `circle`, `collide.group`, `emit.face`, 4 ranks),
Open MPI's eager limit forced to 0 payload bytes and at the defaults, plain and fixed builds,
3 runs per cell, 90-second limit (a run takes 1 to 25 s), after a pilot of one run per cell
(the same verdicts). Plain at the forced limit: 15 of 15 runs hang; at the defaults 15 of 15
pass. Fixed: 30 of 30 pass, at the forced limit and at the defaults. Stacks of hanging runs (`backtrace.sh`, [backtrace-openmpi.txt](backtrace-openmpi.txt)):
all four ranks of `ablation.3d` and of `circle.adjust` wait in `MPI_Send` at `irregular.cpp:330`,
from `Grid::acquire_ghosts`. Whether the fix changes the results
(`../lammps-suite/same_answers.sh`, [same-answers-openmpi.csv](same-answers-openmpi.csv), the
CPU column left out): in all 15 pairs of runs at the defaults the fixed build's output is
identical to the plain build's.

A report is drafted (outside this repository), not sent.

## SPPARKS and LIGGGHTS: scans (not blind for the count exchange)

**Not blind.** While SPARTA's verdict was being written (4 Dec, 04:2x +08), a `grep` for the same
shape also printed the count exchanges of SPPARKS (`src/irregular.cpp:186` send, `:197` receive)
and LIGGGHTS (`src/irregular.cpp:378`/`:389`, `:599`/`:610`): blocking `MPI_Send` of counts before
`MPI_Recv(MPI_ANY_SOURCE)`, as in SPARTA. Both scans had started; their results below are
reported as they came, without a separate pre-registration.

**What ran** (`scan.sh`, 4 ranks, 1 run each, 180-second limit, analyses 600 s): SPPARKS's 8
inputs that ship a log of a run on 4 processes; LIGGGHTS's 22 inputs of
`examples/LIGGGHTS/Tutorials_public`, with their dump commands left out (`NODUMPS=1`: a first pass
as shipped stopped 17 of 22 at `dump ... vtk`, which the build without VTK lacks). Tables:
[scan-spparks-openmpi-runs.csv](scan-spparks-openmpi-runs.csv),
[scan-liggghts-openmpi-runs.csv](scan-liggghts-openmpi-runs.csv) and their `-sites.csv`.

**Results.** SPPARKS: 4 of 8 exit 0 (4 stop with errors of their own); no trace has a receive
from any source, no finding. LIGGGHTS: 16 of 22 exit 0 (5 errors of their own, 1 stopped by the
limit); no trace has a receive from any source either, so the count exchanges above are never
reached by these inputs; the only observed findings are in the runs that stopped with an error
or by the limit (`2-blocked`, `1c`, one `2-buffering` of a run that aborted). So no bug is shown
in either; by reading, both carry SPARTA's (and pre-2017 LAMMPS's) unsafe count exchange, in
code the shipped examples do not reach (named in report 20's notes, not confirmed).

## SPPARKS and LIGGGHTS: targeted after SPARTA (sorted dumps, 4 Dec)

**Not blind.** These runs were chosen after SPARTA's verdict and after the `grep` above, to reach
the count exchanges the shipped examples do not reach. Reading what calls `Irregular` (4 Dec,
before these runs): in SPPARKS only `Dump::sort()` (`dump.cpp:517`, for `dump_modify ... sort`);
in LIGGGHTS `SortBuffer` (`sort_buffer.cpp:363`, the same option), `fix insert` (migration of
inserted particles), `displace_atoms`, `change_box`, `fix deform`, `read_dump` and
`read_restart`. The inputs are the shipped ones with one edit (`EDIT`, a `sed -E` script of
`scan.sh`, `eager.sh` and `backtrace.sh`): SPPARKS, `dump_modify 1 sort id` after the `dump 1 text`
line; LIGGGHTS, the VTK dumps made plain `custom` dumps, the mesh dumps and other `dump_modify`
lines left out, and `dump_modify dmp sort id` added.

**Traced** (`scan.sh`, 4 ranks, 1 run each, as the scans above). SPPARKS (8 inputs): of the four
that exit 0, three (`ising`, `membrane`, `erbium`) each show an observed
`2-buffering` below 4 bytes whose cycle is the count exchange head to head, `irregular.cpp:186`
(`MPI_Send`) and `:197` (`MPI_Recv` from any source) on ranks 0 and 1
([cycles-spparks-sorted-openmpi.csv](cycles-spparks-sorted-openmpi.csv)); `potts` was too large
to analyse; the other four stop with errors of their own, as before. LIGGGHTS (22 inputs): 17
exit 0; of the 7 analysed among them, 6 (`cohesion`, `noCohesion`, `newModels`, `hysteresis`,
`noHysteresis`, `meshGran`) show an observed `2-buffering` below 4 bytes and receive alternatives
(`1f`) at `irregular.cpp:610`, the count receive of `Irregular::create_data`; the traces were
above the 40 MB kept, so the cycle is not named record by record; `mesh_tet` has 3 receives
from any source and no finding; 7 were above the 400 MB analysed and 3 ran past the 600-second
analysis limit. Tables: [scan-spparks-sorted-openmpi-runs.csv](scan-spparks-sorted-openmpi-runs.csv),
[scan-liggghts-sorted-openmpi-runs.csv](scan-liggghts-sorted-openmpi-runs.csv) and their
`-sites.csv` (analysis of 6dc71fc with the `EDIT` option uncommitted, hence `-dirty`).

**Confirmation** (untraced, `eager.sh`, Open MPI's eager limit forced to 0 payload bytes and at
the defaults, 5 runs per cell). SPPARKS (`ising`, `membrane`, `erbium`, 60-second limit,
[eager-spparks-openmpi.csv](eager-spparks-openmpi.csv)): plain at the forced limit 15 of 15
hang, at the defaults 15 of 15 pass; with [fix-spparks-irregular.patch](fix-spparks-irregular.patch)
(the counts sent with `MPI_Isend`, waited for after the receives) 30 of 30 pass. Control without
the `dump_modify` line, plain at the forced limit: 9 of 9 pass
([eager-spparks-unsorted-openmpi.csv](eager-spparks-unsorted-openmpi.csv)). Stacks of a hanging
`ising` ([backtrace-spparks-openmpi.txt](backtrace-spparks-openmpi.txt)): all four ranks in
`MPI_Send` at `irregular.cpp:186`, from `Dump::sort()` in `Output::setup()`. Output
([same-answers-spparks-openmpi.csv](same-answers-spparks-openmpi.csv)): 15 of 15 pairs at the
defaults identical (CPU column aside). LIGGGHTS (`cohesion`, `hysteresis`, `meshGran`,
120-second limit, [eager-liggghts-openmpi.csv](eager-liggghts-openmpi.csv); `eager.sh` gives
LIGGGHTS `-screen /dev/null`, since it crashes in `fprintf` with `-screen none`): plain at the
forced limit 15 of 15 hang, at the defaults 15 of 15 pass; with
[fix-liggghts-irregular.patch](fix-liggghts-irregular.patch) (the same change in
`Irregular::create_atom` and `create_data`) 30 of 30 pass. Control without the `dump_modify`
line, plain at the forced limit: 9 of 9 pass
([eager-liggghts-unsorted-openmpi.csv](eager-liggghts-unsorted-openmpi.csv)). Stacks of a
hanging `cohesion` ([backtrace-liggghts-openmpi.txt](backtrace-liggghts-openmpi.txt)): ranks 0
and 2 in `MPI_Send` at `irregular.cpp:599`, rank 1 in the count receive at `:610`, rank 3 in the
barrier after it (`:619`), all from `SortBuffer::sort()` in `Dump::write()`. Output
([same-answers-liggghts-openmpi.csv](same-answers-liggghts-openmpi.csv)): 15 of 15 pairs at the
defaults identical.

So both carry SPARTA's bug, reached through a documented option of their dump command rather
than by the shipped inputs: **real bugs**, latent at default eager limits. Report 21 (SPPARKS)
and report 22 (LIGGGHTS) are drafted, not sent. LIGGGHTS's `Irregular::create_atom` (`:378`,
called by `migrate_atoms()`, which `fix insert` and the other callers above use) has the same
shape and is fixed by the same patch; no traced run here reached it (no site at `:389`).

## Files

`build.sh` (the three codes, `VARIANT`/`PATCH` for patched copies), `scan.sh` (`CODE`,
`NODUMPS`, `EDIT`), `eager.sh`, `backtrace.sh`, `fix-irregular-rcb.patch`,
`fix-spparks-irregular.patch`, `fix-liggghts-irregular.patch`, and the tables named above.
