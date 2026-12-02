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

## Files

`build.sh` (the three codes, `VARIANT`/`PATCH` for patched copies), `scan.sh` (`CODE`), and the
tables named above.
