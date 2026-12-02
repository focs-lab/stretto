# gslib (Nek5000's gather-scatter library): its tests

A blind scan of 4 Dec 2026, a declared addition after the uniform campaign
([docs/findings.md](../../docs/findings.md), "Blind scans of MPI codes without threads"): the
tests gslib ships are run, every run traced, the traces analysed, and the findings committed
before any code is read. Chosen among the candidates of 4 Dec (DBCSR, p4est, ADIOS2,
Nek5000/gslib, preCICE, ParMETIS) as one of the two that build fastest; gslib holds Nek5000's
communication (crystal router, gather-scatter, point location).

gslib master 375eda2 (19 Sep 2026), its C tests built as `tests/run_tests.sh` builds them
(`NBC=1`), `-O2 -g1`, gcc 13 and Open MPI 4.1.6 (`build.sh`, image of
[experiments/container/Dockerfile.scan](../container/Dockerfile.scan)). Ran on apollo, CPUs
4-11,36-43. What was read before: the Makefile's targets and `tests/run_tests.sh`.

**What ran** (`../scan_cases.sh` over [cases.tsv](cases.tsv), 1 run each, 300-second limit,
analyses at L1 with `--no-order --no-sp`): the 20 C tests at 2, 3 and 4 ranks (the shipped
runner also runs 1 rank, which has no messages): 60 runs. Tables:
[scan-openmpi-runs.csv](scan-openmpi-runs.csv), [scan-openmpi-sites.csv](scan-openmpi-sites.csv).

**Results (the pre-registration).** All 60 exit 0. 33 runs (11 tests) record nothing on ranks
other than 0 (`single`: the sort, polynomial, bounding-box, element-local point-location and
array-sort tests do not communicate); the other 27 (comm, crystal router, gather-scatter in its
blocking, nonblocking and unique forms, global point location twice, array transfer) have up to
395 sends, no receive from any source and no probe: no alternative matching, no finding of any
class. Nothing to read and nothing to confirm. No bug shown.
