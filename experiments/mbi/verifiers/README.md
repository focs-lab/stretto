# The exhaustive verifiers on MBI: ISP, CIVL, MPI-SV

The campaign scores Stretto, MUST, random delays and NINJA on MBI's 115 message-race,
tag-matching, probe and buffering programs (`experiments/selection.py`, `DEFAULT_SELECT["mbi"]`).
This directory runs three verifiers the paper otherwise cites only in prose on exactly those
programs, each through MBI's own tool script, with MBI's timeout and MBI's verdict
classification, so that their cells are measured and not argued.

| tool | version | image | how MBI runs it |
|---|---|---|---|
| ISP | 0.3.1, ample-set fix | `Dockerfile.isp`: Debian 12, MPICH 4.0.2 | `ispcc`, then `isp.exe -n N [-b]` (`scripts/tools/isp.py`) |
| CIVL | 1.21 (r5476) | `Dockerfile.civl`: Debian 12, Temurin Java 11.0.25, Z3 4.8.12, CVC4 1.8 | `java -jar civl.jar verify -input_mpi_nprocs=N` (`scripts/tools/civl.py`) |
| MPI-SV | 1.0 (KLEE on LLVM 3.1) | `Dockerfile.mpisv`: the authors' image `mpisv/mpi-sv`, pinned by digest | `mpisvcc`, then `mpisv N prog.bc` (`scripts/tools/mpisv.py`) |

MBI is at commit c065725 (`third_party/fetch.sh corpora`); `MBI.py -c run` compiles and runs
each program with the command of its header (the first one: `$zero_buffer` for the buffering
programs, which ISP turns into `-b` and the others drop), and its timeout is MBI's default,
300 s per program, compilation included. `MBI.py` and the tool scripts are used unchanged.

## Where the images differ from MBI's recipe

- ISP: the release tarball at cs.utah.edu is gone (404, and the Web Archive kept only the
  download page); `github.com/cogumbreiro/isp` holds the 0.3.1 tree in a single commit
  (0a37ed9), which is built with MBI's configure line. Its Java GUI is left out
  (`--disable-gui`): MBI only patches it so that it compiles, and no verdict uses it.
- CIVL: MBI's URL with https (port 8080 no longer answers). Under Debian 12's Java 17,
  CIVL 1.21 stops on every program with `Type cycle detected in MPI_Status`, which MBI's
  parser does not recognise; under Java 11 it runs (MBI's README names JDK 14 for CIVL 1.20).
- MPI-SV: MBI's `scripts/ensure_python3` would install Python from a PPA that no longer exists
  into the image's Ubuntu 14.04; a standalone CPython 3.11 in `/opt/python` runs `MBI.py`
  instead, and the image is otherwise the authors'.

## Running

On the experiment host, from a copy of the repository with MBI under `study/apps/MBI`:

    experiments/mbi/verifiers/run.sh build isp      # likewise civl, mpisv; refuses below 10 GB free
    experiments/mbi/verifiers/run.sh all 4          # the three at once, 4 batches each

Each batch is a container of its own (`--network none`, `--ulimit core=0`, one physical core
and its sibling: ISP on 8-11, CIVL on 12-15, MPI-SV on 16-19, plus 40) with a copy of MBI's
scripts and its share of the programs, run with `-b 1/1`: MBI's own batching (`-b N/M`) leaves
one file of each batch out, ISP's scheduler listens on a fixed port, and CIVL's script kills
every `java` process when a program ends. A container is capped at 4 GB (ISP), 8 GB (CIVL;
Java takes a quarter as its heap) or 6 GB (MPI-SV). The tool output lands in
`experiments/results/mbi/verifiers/<tool>/b<k>/logs/<tool>/` (MBI's cache files, not
committed), with `run.env` (image, version, code commit, cores, timeout, host).

`collect.py` classifies every program with MBI's `MBIutils.categorize` and the tool script's
`parse`, and writes `experiments/results/mbi/verifiers.csv`, one row per tool and program
(`VERIFIERS_HOST=a-p13 experiments/mbi/verifiers/collect.py`, after copying the work directory
back; the experiment machine reports a host name other than the one it goes by).

## Classes

MBI's categories map onto the table's `class` column:

| MBI category | class | meaning |
|---|---|---|
| TRUE_POS, TRUE_NEG, FALSE_POS, FALSE_NEG | TP, TN, FP, FN | any reported error counts, as in MBI |
| timeout | timeout | 300 s passed |
| unimplemented | unsupported | the program does not compile for the tool or uses an MPI call the tool lacks |
| failure, other | error | the tool crashed, or its output matched none of the script's patterns (`outcome` says which) |

MBI's class `unsupported` covers only what a tool says it lacks. A call a tool handles wrongly
without saying so shows as FP, FN or error: ISP 0.3.1 loses `MPI_Bsend` (the send never becomes
a transition, so ISP reports a deadlock at its receive) and persistent requests (`MPI_Start` on
a null request, or a leak); the table's `calls` column lets such programs be set apart.

`experiments/tables.py` (section E12c of `docs/results.md`) scores each tool two ways: as the
campaign scores every tool, on all 115 programs, where a labelled error that is not a TP is not
found whatever the reason; and as MBI scores tools, on the programs with a conclusive verdict
only, next to Stretto on the same programs. It scores ISP once more without the programs whose
calls it loses.

## The closest competitors (after the campaign, 3 Dec 2026)

MOPPER, Hermes, SIMIAN and DAMPI run the same way on the same programs, a declared addition
after the campaign (`experiments/competitors/README.md` has where each tool's code was found
and what building it took). Their rows go to `experiments/results/mbi/verifiers-competitors.csv`
(`VERIFIERS_TOOLS="mopper hermes hermes16 simian dampi" collect.py <work> <that csv>`).

| tool | code | image | how it runs |
|---|---|---|---|
| MOPPER | github.com/subodhvsharma/mopper-spo a11617c (ISP 0.2.0, SPO encoding, MiniSat 2.2.0) | `Dockerfile.mopper`: Ubuntu 16.04, MPICH 3.2 | `ispcc`, then `isp.exe -E 1 --minisat -n N [-b]` (`tools/mopper.py`) |
| Hermes | github.com/DhritiKhanna/Hermes 3113718 | `Dockerfile.hermes`: Debian 12, MPICH 4.0.2, as MBI's script builds it | MBI's `scripts/tools/hermes.py` |
| Hermes, Ubuntu 16.04 | the same | `Dockerfile.hermes16`: Ubuntu 16.04, MPICH 3.2, Z3 4.4.1 | `tools/hermes16.py`: MBI's script, its clang include path without `/usr/include/linux` |
| SIMIAN | github.com/rishabh-ranjan/simian 7a67abb | `Dockerfile.simian`: Ubuntu 20.04, MPICH 3.3, LLVM 3.8.0, BLISS 0.73 | clang tool (or `single.sh`), `ispcxx`, `simian -n N [-b]` (`tools/simian.py`) |
| DAMPI | DOE CODE 76533, 8dec12a (P^nMPI 1.3) | `Dockerfile.dampi`: Ubuntu 16.04, MPICH2 1.4.1p1 | `mpicc ... -lpnmpi`, then `dampi/dampi-run -n N` (`tools/dampi.py`) |

MBI wraps only Hermes; the other scripts are ours. `run.sh` copies them into each batch's copy of
MBI's scripts and adds them to the dictionary of tools in that copy of `MBI.py`, which is
otherwise unchanged. MPICH 3.2 and MPICH2 1.4 resolve the container's host name, which
`--network none` leaves out of `/etc/hosts`, so those containers are named `localhost`; MPICH 3.3
(SIMIAN) does not start without a network interface besides loopback, so SIMIAN's containers have
Docker's default bridge. The three scripts read verdicts as ISP's does, plus each tool's own:

- MOPPER: `deadlock (predicted)` when its formula for the first interleaving is satisfiable; ISP's
  verdicts when that interleaving itself fails; `OK` when the formula is unsatisfiable and the run
  ended (MOPPER stops after the encoding, so ISP's closing line never comes);
- SIMIAN: `DEADLOCK detected!` or "free of deadlocks"; an MPI call its verifier does not model
  ("Probe: unknown call") is MBI's `unsupported`;
- DAMPI: a run past `DAMPI_RUN_TIMEOUT` (20 s) is a deadlock; a run that fails on its own check or
  in MPI is that error; every run ending well, with the scheduler done, is `OK`.

## Not run

Aislinn and McSimGrid, also wrapped by MBI, are not near-free here: MBI builds Aislinn's own
Valgrind fork on Ubuntu 18.04 with Python 2.7, and SimGrid from the tip of its repository
(unpinned) with model checking enabled; the experiment host had 14 GB free against a floor of
10 GB.
