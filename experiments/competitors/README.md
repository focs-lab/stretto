# The closest competitors: is their code there, does it build, does it run

A declared addition after the campaign (3 Dec 2026; experiments/protocol/RULE.md is not changed).
The paper discusses MOPPER, Hermes, the ASE 2020 analysis and DAMPI as the closest predictive and
dynamic tools, and ran only ISP, MPI-SV and CIVL, and those on MBI only. Each tool here was looked
for, built where its code was found, and run on the campaign's 115 MBI programs through MBI's own
driver (`experiments/mbi/verifiers/`, which has the images and the tool scripts), then tried on
the smallest application subjects. [availability.csv](availability.csv) is the table, with the
commit of the code that measured it. Nothing was run on a tool's behalf by argument: a cell
without a run says "not attempted" and why.

## Where the code is (searched 2 Dec 2026)

Each paper's own links first, then GitHub, GitLab and Bitbucket by tool and author, Zenodo,
DOE CODE, the groups' pages, Software Heritage and the Web Archive.

| tool | code found | revision |
|---|---|---|
| MOPPER (FM 2014, TOPLAS 2017) | github.com/subodhvsharma/mopper-spo, which the TOPLAS paper names; a binary tarball at www.cprover.org/mpi/ | a11617c, 30 Jun 2016 |
| Hermes (FM 2018) | github.com/DhritiKhanna/Hermes, also the source of MBI's Hermes script | 3113718, 19 Jul 2021 |
| SIMIAN (ASE 2022, Hermes' successor) | github.com/rishabh-ranjan/simian | 7a67abb, 13 Apr 2023 |
| ASE 2020 analysis | bitbucket.org/byu-vv/mpi-deadlock-patterns, linked from the pre-print: the paper's LaTeX and a Java prototype | 19c02ce, 15 Sep 2020 |
| DAMPI (SC 2010) | DOE CODE 76533 (LGPL 2.1): gitlab.osti.gov/osti-public/the-dynamic-analyzer-for-mpi-the-first-dynamic-analyzer-of-mpi; the Utah page only redirects, the OSTI record is gone | 8dec12a, one commit, 21 Mar 2022 |
| match pairs and match sets (Parallel Computing 2020, TPDS 2023, CLUSTER 2022, ParCo 2024, Internetware 2024) | none found: abstracts and catalogue records only | |
| MAAPED (SC Companion 2012) | none found | |

The searches for the last two rows found nothing; that is a search result, not a proof that no
code exists (GitHub's search API was rate-limited for part of it).

## What building took

Every image is under `experiments/mbi/verifiers/` (`Dockerfile.<tool>`), built on a-p13 with 8
jobs; each Dockerfile lists what the attempt showed it needs.

- **MOPPER** builds on Ubuntu 16.04 (gcc 5, MPICH 3.2) as its INSTALL says, with two steps it does
  not name: `autoreconf` (the tree has no configure), and removing a stale `libopts.la` from the
  repository, without which libopts is never built and the link fails.
- **Hermes** builds on Debian 12 exactly as MBI's script builds it. Purging git and the autotools
  afterwards removed MPICH's headers, so nothing is purged. It builds on Ubuntu 16.04 too, with the
  ncurses and zlib headers its clang tool links against.
- **SIMIAN** builds on Ubuntu 20.04 as its README says; LLVM 3.8.0 comes from releases.llvm.org,
  BLISS 0.73 from tcs.hut.fi (the Aalto mirror has lost it). Its MPICH 3.3 does not start in a
  container without a network interface besides loopback, so it runs on Docker's bridge.
- **DAMPI** builds after six fixes. P^nMPI generates its MPI wrappers from the header's
  prototypes and cannot parse MPI-3's const ones (MPICH 3.2 gives `int errorcode, *string char`),
  so MPICH2 1.4.1p1 is built from source, with Fortran for P^nMPI's Fortran library. P^nMPI's patch
  tool needs old libiberty macros (`vparams.h`), its and DAMPI's C++ needs headers older compilers
  included implicitly, DAMPI's module Makefiles link with an option `-ma` that gcc rejects, the
  upload lost the scripts' execute bits, and MPICH2's hydra crashes in a container unless it
  forks. There is no README for DAMPI itself; `dampi/dampi-run` runs it as its scheduler expects
  (one run that records the alternatives, then the scheduler's reruns, each bounded).
- **The ASE 2020 prototype** does not build. Its 33 Java files have no build file; `javac` 11
  with Z3's Java API (Ubuntu 20.04, `libz3-java`) stops at 138 errors: the capitalised Z3 Java
  API of about 2012 (`MkEq`, `MkInt`, ...), and two classes the code uses that the repository does
  not have (`ZeroIncompat_Checker`, `MatchGenerator`). Nothing in it reads a program or a trace:
  its inputs are Java objects in `Benchmark.java`, and the translation from traces the paper
  describes is not in the repository.

## MBI (the campaign's 115 programs, one run each, MBI's 300 s timeout)

`experiments/results/mbi/verifiers-competitors.csv`, classified by MBI's own code; the campaign's
cells for comparison. *F1* is the campaign's (every labelled error not found counts as missed).

| tool | found (of 65) | false reports (of 50) | F1 | other |
|---|---|---|---|---|
| Stretto, one traced run (campaign) | 61 | 0 | 0.97 | misses the 4 races whose payload the program checks |
| ISP 0.3.1 (campaign) | 62 | 5 | 0.94 | loses MPI_Bsend and persistent requests |
| MOPPER | 61 | 10 | 0.90 | 4 found and 4 false reports by its SAT encoding (the four `MessageRace_Loop` pairs); the rest from ISP's first interleaving; 1 timeout |
| Hermes, Debian 12 (MBI's recipe) | 54 | 6 | 0.86 | 55 runs crash at `ServerSocket.cpp:220` (Hermes issue 2), 44 of them on correct programs |
| Hermes, Ubuntu 16.04 | 57 | 9 | 0.87 | 2 errors |
| SIMIAN | 59 | 9 | 0.89 | 14 unsupported (Probe, Allgatherv, Alltoall(v), Scan) |
| DAMPI | 52 | 5 | 0.85 | misses the 8 buffering errors and 5 races; finds the 4 payload-checked races by re-execution; false reports on persistent receives. Its verdicts vary between runs: a first run (at an earlier state of the same scripts) found 54, six collective races changing class |

The ISP-based tools (MOPPER, Hermes, SIMIAN) share ISP's false reports on MPI_Bsend (and Hermes
and SIMIAN on MPI_Ssend) in the tag-matching programs. MOPPER, SIMIAN and Stretto miss the same
four races, whose wrong match shows only in the received value; DAMPI, which reruns the program
with each match, finds them.

## Applications

| tool | HYPRE 3.2.0 ex5 (bug, fix; np 4, 8; 1 and 2 levels) | NPB MG 2.4.1 / 3.3.1 (class S, np 16) |
|---|---|---|
| MOPPER | built with its `ispcc`; every one of the 8 runs ends in ISP's own first interleaving: "No matching MPI call found!", "Detected a DEADLOCK in interleaving 1" at the Waitall after ParaSails' exchange, on the fix and at one level (no race) too, before MOPPER's encoding runs: no verdict on the bug | not attempted: ISP's wrappers are C only (no Fortran wrapper in the install) |
| DAMPI | does not link: HYPRE 3.2.0 calls MPI_Comm_split_type (MPI-3), which MPICH2 1.4.1p1, the MPI P^nMPI can wrap, lacks | builds against P^nMPI's C library (its Fortran library loads no module); on both versions the first run records no alternative ("Code had no non-determinism"), the run verifies, nothing is reported: the bug is missed |
| Hermes, SIMIAN | not attempted: their clang tool instruments one source file per program; their scheduler is ISP's, which stops on HYPRE as under MOPPER | not attempted: as MOPPER |
| ISP 0.3.1 | built with its `ispcc` (the campaign's image); at np 4, 1 and 2 levels of the bug, it explores 720 interleavings and every one ends "No matching MPI call found!" and is reported as a deadlock, the race-free single level included; np 8 was stopped by hand after 145 such interleavings: no verdict on the bug | not attempted |
| MPI-SV, CIVL | not attempted in this addition | not attempted |

The HYPRE and NPB MG attempts ran on a-p13 (CPUs 10-17 and 50-57), in the tools' images, from
the campaign's sources (`third_party/apps/hypre3`, sha256-checked; `third_party/apps/npb-mg`).
Their outputs were read by hand; the counts above are from `grep` over them.

How each attempt was made, so that it can be repeated (outputs not committed):

- HYPRE under MOPPER and ISP: in the tool's image, `./configure CC=ispcc CXX=ispcxx CFLAGS="-O2 -g"
  --disable-fortran --with-MPI && make -j8` in `src/`, then `ispcc -O2 -g -I../hypre/include -o
  ex5_levels ex5_levels.c -L../hypre/lib -lHYPRE -lm` (the campaign's `ex5_levels.c`; the fix is the
  campaign's patched `ParaSails.c`), and `isp.exe [-E 1 --minisat] -n NP ./ex5_levels -solver 8
  -sai_levels L -n 33`, with `--network none --hostname localhost`.
- HYPRE under DAMPI: the same configure with MPICH2's `mpicc`; the link of `ex5_levels` with
  `-lpnmpi` fails.
- NPB MG under DAMPI: `make MG NPROCS=16 CLASS=S` with `MPIF77 = /opt/mpich2/bin/mpif77`,
  `FMPI_LIB = -L<P^nMPI lib> -lpnmpi`, `FFLAGS = -O2 -std=legacy`; then `DAMPI_RUN_TIMEOUT=60
  dampi-run -n 16 ./mg.S.16`. Linked with P^nMPI's Fortran library (`-lpnmpif`) instead, no DAMPI
  module loads and the scheduler finds no trace file.
