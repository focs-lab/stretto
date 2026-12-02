# LAMMPS develop: the shipped examples

A blind scan of 3 Dec 2026, a declared addition after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): the
shipped examples are traced and analysed first, the findings committed (the pre-registration),
and only then is the communication code read at the reported sites. The reason to look here:
LAMMPS takes atoms and counts from `MPI_ANY_SOURCE` in its irregular communication and
rendezvous algorithms, and one of its documented bugs (a deadlock without buffering in
`Irregular`, fixed in March 2017; [experiments/lammps](../lammps/run.sh)) is of a class the
analysis reports from a correct run.

LAMMPS develop 298d749 (30 Nov 2026), CMake, MPI only (no OpenMP), KISS FFT, the packages of
`build.sh` (those without external libraries that the examples use), gcc 13, Open MPI 4.1.6
(image of [experiments/container/Dockerfile.scan](../container/Dockerfile.scan)). Ran on apollo,
CPUs 4-11,36-43, in place of a-p13, whose disk was full that day.

What was read before the pre-registration: `cmake/presets/most.cmake` (package names), the list
of `examples/*/in.*` and of their `log.*` files, and what the analysis and `stretto sites` print.

## Blind scan (pre-registration)

**What ran.** `scan.sh` (`RUNS=1`), 3 Dec 01:00-02:37 +08: every `examples/<dir>/in.<name>` that
ships a log of a parallel run (`log.<date>.<name>.g++.<N>`, N of 2 to 8), run once at that N from
a copy of its directory, traced, and analysed at L1 (`--no-order --no-sp`): 303 cases
([cases-run.tsv](cases-run.tsv)). Tables: [scan-openmpi-runs.csv](scan-openmpi-runs.csv),
[scan-openmpi-sites.csv](scan-openmpi-sites.csv) (`--no-tags`),
[cycles-openmpi.csv](cycles-openmpi.csv). The traces were analysed at 07216fc.

**The runs.** 209 exit 0. 77 stop with an error of LAMMPS's own: 58 use a style of a package
this build leaves out, 9 need several partitions (NEB, TAD), 5 embedded Python, 4 a missing
input file (3 of them written by another example first), 1 an index error. 17 are stopped: 7 by
the 300-second limit, 10 by the trace-size guard; 13 traces are above the analysis bound. The processors were shared by five
scans for most of the run, so the limits cut more runs than they would on idle ones.

**Findings, by site.**

| # | Site | Class | Runs (of 303) | Per run |
|---|---|---|---|---|
| L1 | `Irregular::create_atom`, `src/irregular.cpp:422`, a receive from any source | `1f` (another sender of the same shape) | 18 | 3-56 |
| L2 | `Irregular::create_data`, `src/irregular.cpp:696` | `1f` | 2 | 168-200 |
| L3 | `RCB::compute`, `src/rcb.cpp:519` (send) and `:522` (receive) | observed `2-buffering`: the observed run deadlocks below an eager limit of 4 bytes; the cycle is each of two ranks in a blocking standard-mode `MPI_Send` of 4 bytes to the other at :519, before its `MPI_Recv` from the other at :522 | 6: `balance` (`balance`, `balance.bond.fast`, `balance.bond.slow`, `balance.neigh.rcb`, 2 ranks) and `grid` (`grid.2d`, `grid.3d`, 4 ranks) | 1 |
| L4 | runs stopped by the time limit (`DIFFUSE`, `KAPPA`) | observed `2-buffering` (1 464-14 904 bytes; 5 runs), `1c` (a message never received; 6), `2-blocked` | 5-7 | - |

L4's findings are those of traces cut where the limit stopped the ranks (their traces were above
the size kept, so their cycles are not listed). The other observed findings (`abort`,
`2-blocked`, `2-collective`) are in runs that stopped with LAMMPS's own error.

**Questions for the reading.** L3: does `RCB::compute` pair a blocking `MPI_Send` with the
`MPI_Recv` from the same partner, so that both partners wait in their sends unless the library
buffers 4 bytes (the shape of Zoltan's `Zoltan_RB_reduce`, [experiments/zoltan](../zoltan))?
Does an untraced run hang with Open MPI's eager limit forced to 0 payload bytes, and does
`MPI_Sendrecv` remove that without changing the output? L1, L2: are the counts and data taken
from any source stored by source?

## Files

`build.sh`, `scan.sh`, and the tables named above.
