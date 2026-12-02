# ParMETIS: its test programs

A blind scan of 4 Dec 2026, a declared addition after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): the
programs ParMETIS ships are run on its shipped graphs, every run traced, the traces analysed,
and the findings committed before any code is read. Chosen among the candidates of 4 Dec
(DBCSR, p4est, ADIOS2, Nek5000/gslib, preCICE, ParMETIS) as one of the two that build fastest.

ParMETIS main fc99804 (16 Nov 2026) with GKlib a4aeab5 and METIS f86e4e1 (both main, 15-16
Nov), 32-bit indices, ParMETIS's own flags with `gdb=1` (`-g`, no optimisation), gcc 13 and
Open MPI 4.1.6 (`build.sh`, image of [experiments/container/Dockerfile.scan](../container/Dockerfile.scan)).
Ran on apollo, CPUs 4-11,36-43. What was read before: README.md (build), `programs/CMakeLists.txt`
(the program names), the usage lines the programs print, and the names in `graphs/`.

**What ran** (`../scan_cases.sh` over [cases.tsv](cases.tsv), `COPY=1`, 1 run each, 300-second
limit, analyses at L1 with `--no-order --no-sp`, 900 s): `pm_ptest` on `rotor.graph` with its
coordinates at 2, 3 and 4 ranks (it calls the partitioning, refinement, repartitioning and
ordering routines in turn), `pm_mtest` on `bricks.hex3d` at 2 and 4, `pm_parmetis` on
`rotor.graph` with operation types 1 to 5 (8 parts) and `pm_pometis` with operation types 1 and 2
and both matching types, at 4 ranks: 14 runs. Tables: [scan-openmpi-runs.csv](scan-openmpi-runs.csv),
[scan-openmpi-sites.csv](scan-openmpi-sites.csv).

**Results (the pre-registration).** All 14 exit 0 and all 14 analyses finish. No trace has a
receive from any source or a probe (up to 278 157 sends in `ptest` at 4 ranks): no alternative
matching exists, and no finding of any class. Nothing to read and nothing to confirm; ParMETIS
pairs each receive with its source in these routines. No bug shown.
