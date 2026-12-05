# Experiment runbook

## Inputs

`third_party/fetch.sh all` clones MBI, MPI-BugBench, AMG, MACSio and Nekbone at the commits
the results refer to, generates the MBI programs and the MPI-BugBench level-2 programs, builds
AMG with the system Open MPI wrapper, downloads NPB 3.4.3 and builds its kernels twice (Open
MPI for the plain reference, MPICH for the traced run, since Open MPI's Fortran bindings bypass
C interposition), and builds the MUST container image from MPI-BugBench's Dockerfile. Each part
can be fetched alone (`corpora`, `apps`, `npb`, `must`). Everything it writes is git-ignored.
Every part but `must`, which needs docker, also runs inside the experiment image
(`artifact/reproduce.sh inputs`). The image has the tools the generators need, among them the
clang-format that formatted the paper's MPI-BugBench programs.

## Steps

`experiments/run_remaining.sh [step ...]` runs, inside the container, `build tests mbi mbb e2 e6
amg e4 e3`: the tracer and replay libraries for both MPI implementations and the idioms; the
unit tests with `STRETTO_REQUIRE_TRACES=1` after tracing the idioms; the two corpora with
replays (`experiments/mbi/run_mbi.py --confirm`, one row per finding in `replays.csv`); the
eager-threshold measurement and the buffering ablation with its forced-rendezvous replays
(`experiments/b_impl.py`, `experiments/e2_buffering.py --replay`); the checker-versus-explorer
comparison on the corpus traces and on synthetic ones (`experiments/e6_checker_vs_explorer.py
--synthetic`); AMG traced, analysed and replayed (`experiments/amg/run.sh`); the E4 analysis
times; the level table. MUST runs on the host, where docker is: `experiments/mbi/run_must.py
<corpus>.csv --timeout <same as the run>` for the corpora and `experiments/amg/must.sh` for
AMG. `experiments/tables.py` then writes `docs/results.md`.

The buffer guard (local concurrency, class 3-local) is opt-in and outside that sequence:
`experiments/mbi/run_mbi.py --guard` (or `experiments/run_remaining.sh guard`) traces a corpus
with it into `experiments/results/guard/<corpus>.csv`, and `experiments/guard/run.sh` checks it on the real stack (cases with known
answers, MPI-BugBench's LocalConcurrency programs, NPB LU, HYPRE and AMG with the guard off and
on), once in the default container with `SINGLE_COPY=off` and once with `DOCKER_ARGS="--cap-add
SYS_PTRACE"` and `SINGLE_COPY=on`, which lets the MPI libraries use single-copy transfers; the
script stops when the container gives the other mode (Docker's default seccomp profile allows the
calls on versions newer than 20.10). Its tables are in `experiments/results/guard/`;
`experiments/tables.py` adds the corpus rows with the guard to E1 and the checks to E8.

Read bounds (rule H1', `docs/firstread.md`, E3b) are outside that sequence too
(`experiments/reads/run.sh` runs the steps below but E6, `artifact/reproduce.sh rq1` and `rq4`
all of them). The image of
`experiments/container/Dockerfile.firstread` (the experiment image plus clang 18 from the same
archive snapshot) runs `experiments/mbi/reads_maps.py experiments/results/mbi/mbi.csv`, which
writes the first-read map of every MBI program to `experiments/results/reads/mbi/`. The
experiment image then reanalyses the corpus run with them (`experiments/mbi/reanalyze.py
experiments/results/mbi/mbi.csv --reads experiments/results/reads/mbi --out
experiments/results/reads/mbi.csv`), replays the programs whose levels change with the witness
pins (`run_mbi.py --replay-only --reads ... --out <a copy of that table>`, whose `replays.csv`
becomes `experiments/results/reads/replays.csv`), and compares rule H1' with the explorer
(`run_remaining.sh e6reads`, `experiments/results/e6_reads_{never,random}.csv`). A map records the
SHA-256 of the sources it was made from, and the analysis refuses it for a trace of a program
built from other sources (`stretto.reads.check_sources`). The committed MBI maps were made again
on 22 Oct 2026 with the hashes (paths under `/w`, the experiment container's mount point); their
sites and free sets are those of the maps they replace, which had none (`reanalyze.py --reads
... --reads-unchecked` accepts such a map as it is). The HYPRE map
(`hypre-2.10.1-parasails.json`) predates the hashes; it has no free site.

E6 for several threads with locks is outside that sequence: `experiments/e6_locks.py --programs
3000 --seed S` (stretto.explore_threads: random programs of worker threads and mutexes, each run
once and traced as the tracer would, every L1 and L1+L claim checked against every interleaving;
about 35 s on one processor) writes `experiments/results/e6_locks.csv` and exits with status 1 on
an unsound row ([docs/threads.md](../docs/threads.md) §13.4).

E6 and its runs with read bounds were redone on 22 Oct 2026 (`run_remaining.sh e6 e6reads`, two
containers on 8 processors, about 10 and 20 minutes, with the idiom traces and the traces of the
last corpus run mounted read-only at `traces/` and `experiments/results/{mbi,mbb}/`): the
explorer then began to require a ready send's own receive to be posted before it (docs/model.md
§2, ready sends). The synthetic generator keeps only executions without errors, and program 017
had been drawn from one that issues a ready send before the receive that takes it; drawn again,
it has no alternative, so E6 lost its 2 pairs and every other row is the same. The tables with
read bounds had come from the traces of an earlier corpus run; their corpus rows now come from
the traces E6 uses (310 pairs instead of 308).

Amendment of 5 Dec 2026, traces of several chains. The idioms with threads and tasks (15 to 53)
came after the tables of 22 Oct, and the rerun of 5 Dec (`experiments/results/rerun-45402de`)
gave E6 its first traces whose processes have several chains: 36 pairs (72 with read bounds) on
10 idioms came out unsound, and 8 (16) contained deadlocks unconfirmed. The single-path explorer
had made each chain a rank of its own, to which no message is addressed, so no execution matched
any of their receives; the check was not at fault. Since then E6 compares such a trace with the
explorer of several threads (`stretto.explore_threads.program_of_trace`: the trace's chains,
the critical sections the analysis may reorder, the hard happens-before), against the analysis
of several threads as the report runs it (`threads.candidates`, `threads.contained_deadlock`).
A trace outside that explorer's fragment (a probe, a nonblocking call, a collective, a created
communicator) or whose program does not reproduce its own observed matching is not compared:
its pairs are rows of kind `out of scope` with the reason. The column `explorer` names the
explorer of each row. The rows of single-chain traces are computed as before.

The stress baseline with the eager limit forced down is opt-in too: `run_remaining.sh
stresseager` runs `stress_baseline.py --eager 0` on MBI and on MPI-BugBench's call-ordering and
correct programs, with the runs, delays and timeout of `stress`, and writes `stress-eager.csv`
next to each corpus table. Every run uses E2's TCP setting at the least eager limit Open MPI
accepts (56 bytes, its header: no payload byte is buffered; below that it refuses to start), so
it needs `experiments/results/b_impl.csv`. The tables of 22 Oct 2026 come from a copy
of commit 0dabfce with the harness files of 1a0ec98, the only files in which the two differ; the
rows record the copy's `COMMIT`, 0dabfce. They ran in the experiment image on 4 processors
(`CPUS=18-19,58-59`, `MEMORY=8g`, containers `stretto-eager-mbi` and `stretto-eager-mbb`),
`TIMEOUT=60`, MBI at `JOBS=2` in 37 minutes and MPI-BugBench at `JOBS=4` in 63 minutes, one
after the other. The programs are the binaries the corpus runs built: MBI's are identical byte
for byte in the runs of 20 and 21 Oct, while MPI-BugBench's correct programs are numbered as in
`mbb.csv` only in those of 21 Oct, which the runs used. The replay library was built in the copy.

Step `stress` selects MPI-BugBench's call-ordering and correct programs since commit 604c639;
before it, its pattern had '/' where the program names have '__' and selected none, so the
default-limit baseline first ran on that corpus on 22 Oct 2026. `experiments/results/mbb/stress.csv`
comes from a copy of commit 604c639 (its `COMMIT`) with the MPI-BugBench binaries of the
forced-down run above, so both settings ran the same 365 programs (the copy's `mbb.csv` agrees
with that run's in every program's name, label, process count and build), and the replay
library built in the copy. It ran in the experiment image on the same 4 processors
(`CPUS=18-19,58-59`, `MEMORY=8g`, container `stretto-mbbstress-mbb`), `JOBS=4`, `TIMEOUT=60`,
in 57 minutes (01:13 to 02:10 UTC). MBI's `stress.csv` is that of the corpus rerun of 21 Oct.

One stress pass is one sample: a program whose outcome under stress depends on the schedule can
turn the sign test against Stretto either way (12 against 4 on 21 Oct, 12 against 3 on 23 Oct).
`run_remaining.sh stressreps` runs the MBI baseline `REPS` more times (default 10) at the
settings of `stress` (30 runs, the default limits, `TIMEOUT`, `JOBS`, the same programs), pass k
with the seed 20261020 + k for its delays (`stress.csv` has 20261020, the default), and writes
`experiments/results/reps/stress-mbi-<k>.csv` with the seed on every row. It needs the MBI
binaries of the `mbi` step. `REPS_FIRST` (default 1) numbers the first pass, so that two
containers can share the passes; `stress.csv` stays the table of the single pass.

The ten passes of 26 Oct 2026 ran from a fresh clone of commit 1db69d3 on the second machine,
in the experiment image (`MACHINE=apollo`, `MEMORY=24g`, `JOBS=6`, `TIMEOUT=60`). The MBI
binaries came from that clone's own `build` and `mbi` steps (05:39 to 06:01 UTC, on
`CPUS=4-9,36-41`), the corpus run's tables of which were discarded. Then two containers ran
five passes each, as the single pass had run, on 12 processors at `JOBS=6`: passes 1 to 5 on
`CPUS=4-9,36-41` and 6 to 10 on `CPUS=10-15,42-47`, 06:01 to 06:56 UTC, 10 to 12 minutes a pass.
Every row records 1db69d3.

Variables the scripts read (all optional):

| variable | script | meaning (default) |
|---|---|---|
| `JOBS` | `run_remaining.sh` | parallel programs (6) |
| `TIMEOUT` | `run_remaining.sh`; `scripts/env.sh` | seconds per run, replay and MUST run (60 in the corpus harness; 15 for a bare `mpi_run`) |
| `STRETTO_MPIRUN_MPICH`, `STRETTO_MPIRUN_OPENMPI`, `STRETTO_MPIRUN` | `stretto confirm` and every replay (`stretto.confirm.run_pinned`) | the launcher of a program built with that MPI (default Open MPI's `mpirun` for both: Ubuntu's MPICH is built with PMIx and its hydra starts every rank as a singleton); a hydra `mpiexec` gets the environment by `-genv` |
| `MPI` | `scripts/*.sh`, Makefiles | `openmpi` or `mpich`: which wrapper, library and idiom binaries |
| `STRETTO_TRACE_DIR` | tracer | where the ranks write `rank-N.jsonl` (`./traces`) |
| `STRETTO_PAYLOAD` | tracer; `scripts/run_idiom.sh`, `experiments/guard/run.sh` | record message contents up to this many packed bytes per buffer (off); level L2 by re-execution needs them |
| `STRETTO_GUARD` | tracer; `scripts/run_idiom.sh` | `1`: the buffer guard, local-concurrency findings (class 3-local); `experiments/mbi/run_mbi.py --guard` sets it (off) |
| `STRETTO_PIN`, `STRETTO_PIN_PROBE` | replay library | `rank:ordinal:world-src[:tag],...` for wildcard receives and probes (`replay/pin.h`) |
| `STRETTO_SEND_DELAY_MS`, `STRETTO_RECV_DELAY_MS`, `STRETTO_DELAY_AT` | replay library | sleeps before sends/receives, per rank or at the k-th one (`replay/pin.h`) |
| `STRETTO_REQUIRE_TRACES` | tests | `1`: idiom tests fail instead of skipping without traces (Open MPI idioms fall back to `analysis/tests/golden`) |
| `STRETTO_KEEP_REPLAYS` | `stretto.confirm.run_checked` (every replay script) | a directory: keep there the trace, pins and stderr of each replay or control that is not, or not known to be, a run of the program (off) |
| `KEEP_TRACES` | every driver that traces (`stretto.keep`; `keep_trace` in `experiments/harness.sh`), `experiments/container/run.sh`, `experiments/mpiprv/prv.sh`, `artifact/reproduce.sh` | a directory: keep there every trace a run records, traced runs, replays and controls, one `.tar.xz` each with a line in `MANIFEST.tsv` ("Keeping every trace" below; off) |
| `STRETTO_COMMIT` | experiment scripts | the code commit written into every CSV row; unset, the `COMMIT` file at the root is read, else git is asked (`experiments/provenance.py`) |
| `MUST_IMAGE`, `MUST_CPUS`, `MUST_KEEP` | `scripts/must_run.sh`, `experiments/amg/must.sh` | image (`mbb-must:latest`), cpuset, keep the work directory |
| `MUST_ARGS` | `experiments/amg/must.sh` | MUST layout (default `--must:distributed`; empty for the centralised one) |
| `STRETTO_MACHINE_LOCK`, `STRETTO_CPUS` | `scripts/heavy.sh` | the shared-host lock file and the processors a heavy job may use |
| `IMAGE`, `CPUS`, `MEMORY`, `NAME`, `MACHINE`, `DETACH` | `experiments/container/run.sh` | container image, cpuset (`0-11,40-51`), memory (`24g`), name, the host name the summaries print (the host's), `0` to run in the foreground (detached) |
| `DOCKER_ARGS` | `experiments/container/run.sh` | more `docker run` options; `--cap-add SYS_PTRACE` lets the MPI libraries use single-copy transfers (`experiments/guard/run.sh`) |
| `CPUS`, `MEMORY`, `JOBS`, `NEKBONE`, `SCALE`, `MPIPRV`, `HISTBUGS`, `NEWCASES` | `artifact/reproduce.sh` | as above, but `CPUS` defaults to every processor; `NEKBONE=0` leaves Nekbone out, `SCALE=0` the runs from 16 to 64 processes, `MPIPRV=0` MPI-PRV (E9), `HISTBUGS=0` the five bugs from projects' histories (E5g), `NEWCASES=0` the two new bugs (E5h) |
| `PRV_IMAGE`, `CPUS`, `MEMORY`, `DOCKER_ARGS`; `REPS`, `TWIN_REPS`, `DELAY`, `MAXNP` | `experiments/mpiprv/prv.sh`; its scripts | MPI-PRV's image (the pinned digest), cpuset (every processor), memory (`16g`), more `docker run` options (`--cap-add SYS_PTRACE`); rounds of its RQ1 and runs per probe (5), runs of the twin probes (20), the Adept delay in ms (2500), the largest process count `apps.py` runs (24) |
| `NPS`, `SAMPLE`, `TIMEOUT` | `experiments/scale/run.sh` | process counts (`16 32 64`), replays sampled per trace (10), seconds per replay (120) |
| `BENCHMARKS`, `CLASSES`, `CSV` | `experiments/e4_overhead.sh` | which NPB rows to measure and which table to write |
| `DOCKER_BUILD_ARGS` | `third_party/fetch.sh must` | e.g. `--cgroup-parent=docker.slice` on the development host |

## Where experiments run

The development host is shared and reserved for another project's benchmark legs, so the
experiments that execute MPI programs at scale run on a second machine inside a container
with the development host's userland (`experiments/container/Dockerfile`: Ubuntu 24.04,
Open MPI 4.1.6, MPICH 4.2.0, gcc 13, Python 3.12). Traces, replays and analysis are therefore
comparable across the two. The second machine is shared as well: use it for runs and
analysis, and for timing claims only inside an announced timed leg (below).

The paper's runs used another image with the same packages. Since 21 Oct 2026 the Dockerfile
pins its base by digest and its packages by an Ubuntu archive snapshot, and
`experiments/container/check.sh` compares a built image with `versions.txt`. The package
versions it shares with that image are identical. `artifact/reproduce.sh` drives the whole
evaluation through this image (`artifact/README.md`).

The copy goes to `$DIR` on the second machine, a directory on disk. A tmpfs such as
`/dev/shm` is faster but not durable there: logind's `RemoveIPC=yes` (the default) deletes
the files a user owns in `/dev/shm` when that user's last login session ends, so a copy made
over ssh on a freshly booted machine is gone before the next ssh command.

```bash
# on the development host: copy the repository and the inputs to $DIR on the second machine
# (a relative DIR, for example stretto, is taken from the remote home directory)
git ls-files > /tmp/files.txt
rsync -a --files-from=/tmp/files.txt . $REMOTE:$DIR/
# the commit every CSV row records, and the code's files at that commit, against which
# experiments/provenance.py checks the copy: a row from changed code says "<commit>-dirty"
python3 experiments/provenance.py --write && rsync -a COMMIT COMMIT.files $REMOTE:$DIR/
rsync -a --relative --exclude bin/ study/apps/MBI/gencodes third_party/mpi-bugbench/scripts/gencodes $REMOTE:$DIR/
rsync -a --relative study/apps/AMG/test/amg third_party/apps/NPB-mpich/bin tracer/bin replay/bin $REMOTE:$DIR/
rsync -a --relative study/apps/Nekbone $REMOTE:$DIR/      # sources: nekbone/run.sh build runs inside the container
rsync -a --relative experiments/results/e4/e4.csv experiments/results/e4/trace.* $REMOTE:$DIR/

# on the second machine: build, test, then every remaining step, detached
cd $DIR
IMAGE=stretto-exp:24.04 experiments/container/run.sh bash -c \
  "experiments/run_remaining.sh > experiments/results/run-remaining.log 2>&1"

# MUST baseline, on the second machine's host (its own container, MUST 1.9.2 + MPICH), the
# run's timeout; and MUST on AMG
for c in mbi mbb; do MUST_CPUS=0-11,40-51 python3 experiments/mbi/run_must.py experiments/results/$c/$c.csv --jobs 3 --timeout 60; done
MUST_CPUS=0-11,40-51 experiments/amg/must.sh 1800
# MUST's distributed layout (the default, as on the corpora) crashed inside its wait-state
# module on AMG; MUST_ARGS= (empty) runs the centralised layout instead
MUST_ARGS= MUST_CPUS=0-11,40-51 experiments/amg/must.sh 1800

# back on the development host: fetch the tables and regenerate docs/results.md
rsync -a $REMOTE:$DIR/experiments/results/ experiments/results/
python3 experiments/tables.py
```

The MUST image is MPI-BugBench's (`third_party/mpi-bugbench/Dockerfile.must`, built by
`third_party/fetch.sh must`); it can be copied between machines with `docker save
mbb-must:latest | gzip -1 | ssh $REMOTE 'gunzip | docker load'`. Any `docker build` on the
development host needs `--cgroup-parent=docker.slice` (`DOCKER_BUILD_ARGS`).

## Timed leg

`experiments/timing_leg.sh`, inside the container on the second machine, measures the E4
plain, traced and analysis times (`e4_overhead.sh`, `REPS` repetitions of the whole set,
default 5, with NPB's own timer next to the wall time) and the AMG analysis (`amg/run.sh
analyse`, tracing AMG first if its trace is missing), then runs the AMG analysis twice more
for the log and marks the summary as written by the leg. The leg of 20 Oct (UTC) took 25
minutes on `CPUS=0-11,40-51`. The whole host is idle for it: the
leg is announced to the other lanes with a START and an END message, nothing of theirs runs
in between, and anything that did run is written into `experiments/results/timing-leg.log`
next to the rows it may have touched (which are then rerun inside the window). `MACHINE=<name>`
on `container/run.sh` sets the host name the summaries print. With `KEEP_TRACES` set, E4 keeps
each trace after its analysis is timed and before the next plain run starts, the archive
written through to the disk ("Keeping every trace").

## Second application: Nekbone

`experiments/nekbone/run.sh [build|trace|analyse|summary|sample|all]` builds Nekbone's
communication suite (`test/nek_comm`, `PPLIST=NEKCOMM`, the build that reaches the
`MPI_ANY_SOURCE` wrappers of `comm_mpi.f`) with the MPICH wrappers, traces it at 8 ranks,
analyses the trace and replays a sample of 30 alternatives with controls
(`experiments/replay_sample.py`, which analyses the trace again);
`experiments/results/nekbone/{summary8.txt,replay_sample.csv}` are committed. `amg/run.sh
sample` does the same for AMG in a few minutes. The trace is
10 million records (1.1 GB) and the analysis needs about 33 GB and an hour in one process:
run it in a container with a memory cap of at least 40 GB (`MEMORY=48g` on
`container/run.sh`). A `docker run
--rm` container killed by its cap leaves empty outputs and exit code 137 with nothing in
`docker events` beyond create and start; sample `docker stats` into a file to see the peak.
MACSio's one wildcard site lies in `src-stuff/`, outside the built program, so MACSio is not
traced.

## Scale: 16 to 64 processes (E11)

`experiments/scale/run.sh [hypre|amg|lu|all]`, inside the container after `third_party/fetch.sh
apps npb` and `experiments/hypre/run.sh build`, traces HYPRE 2.10.1's `ij` with ParaSails
(MPICH), AMG with 16^3 points per process (Open MPI) and NPB LU class A (MPICH) at each process
count of `NPS`, analyses each trace in one process under `/usr/bin/time`, and replays `SAMPLE`
of its alternatives with the pins of their horizon and a control (`experiments/replay_sample.py`,
which analyses the trace again). One row per trace goes to `experiments/results/scale/scale.csv`;
`samples/<app>-<np>.{csv,sample,time,run}` hold the sample's rows and log, the analysis time and
peak memory, and the traced run's output. The reports (`samples/<app>-<np>.report`; AMG's at 64
processes is 200 MB) are not committed, nor are AMG's run logs. In the campaign at b7c886f those
were mostly warnings, one per single-copy transfer that Open MPI tried and the container refused
(`process_vm_readv`), each naming host and process; in both campaigns every AMG run converged
in 20 iterations.

The committed campaign ran on 22 Oct 2026 at commit 8771752, after the analysis changes of that
day (Lamport-ordered and chained closures, compact clocks and profiles), on the second machine
in one container alone on its processors (`--cpuset-cpus 0-5,40-45 -m 48g`: 6 cores, 12
hardware threads) with `NPS="16 32 64" SAMPLE=10`, from 03:30 to 04:46 UTC: 76 minutes, AMG at
64 processes 416 s and 8.7 GB of it. The campaign before those changes, at b7c886f on 21 Oct
in a container of 12 cores (`CPUS=0-11,40-51`), took 7 hours, most of them AMG at 64 processes:
its analysis 3 hours and 37.5 GB, its sample, which analyses the trace again, nearly 3 more; its
rows are kept in `scale-b7c886f.csv`, which `experiments/tables.py` compares with the current
ones. Neither was a timed leg (other containers ran on the machine's other processors), so the
times show the cost and are not timing claims; and process counts above the container's
hardware threads oversubscribe it, so the runs measure the analysis, not the traced program's
speed.

## Real bug: HYPRE

`experiments/hypre/run.sh` fetches HYPRE 2.10.1 and 2.11.0 (sha256-checked) and builds both
with MPICH; `HYPRE_DIR` points the scripts at that directory (on the second machine
`~/rematch-hypre`, mounted as `/h`). `experiments/hypre/campaign.sh [predict|stress|all]`
traces `RUNS` runs of `test/ij -solver 8 -pout 0` at 4 and 8 ranks, replays every
request-probe alternative with its horizon pins and control (`JOBS` at a time; the 2.10.1
campaign took about four hours at `JOBS=4`, most of it in the 60 s timeouts of hanging
replays), and runs the untraced stress baseline; `HYPRE_VERSION=2.11.0` runs the same on the
fix (`predict-2.11.0.csv`). Replays or controls that neither finish nor time out leave their
output under `experiments/results/hypre/failed/`. Keep a few processors of the node outside a
long campaign's `--cpuset-cpus` for short jobs (tables, LaTeX): two bursts of runs that exited
with status 15 coincided with such jobs on the campaign's own processors.

## Third documented bug: deal.II

`experiments/dealii/run.sh [fetch|build|predict|stress|all]` fetches deal.II 9.3.0-rc1 (the
race in `Utilities::MPI::RemotePointEvaluation`) and 9.3.0 (the fix), p4est 2.2 and CMake
3.28.3, which the image lacks, each checked by sha256. The deal.II archives leave `tests/` out,
so the tests of RemotePointEvaluation and their expected outputs come one by one from the two
tagged commits. The build step builds p4est and both deal.II versions with the MPICH wrappers
in Release, `-j8`, about 25 minutes each in a 24 GB container, then the tests as programs;
`predict` traces `RUNS` runs of `mapping_01` per version at 4 ranks and replays every probe
alternative on RemotePointEvaluation's tag with its horizon pins and control, `JOBS` at a
time; `stress` runs the untraced baseline and `changes` locates the values that changed. A
test's log is compared with its expected output after deal.II's own
`cmake/scripts/normalize.pl`, which removes the line naming host and date. `DEALII_DIR`
(default `third_party/apps/dealii`) is where the sources and builds go. Each run of an MPICH
program under Open MPI's `mpirun` spends about 4 s idle in start-up in the image (an MPICH
hello world takes 4.4 s), so the campaign of 21 Oct ran `RUNS=20 JOBS=8 predict` (about 3.5
minutes per trace of 9.3.0-rc1, 2 per trace of 9.3.0) and `RUNS=50 stress`, two hours in all.

## Documented bugs from projects' histories (E5g)

Five bugs that their projects fixed and described, each a case with `run.sh
[fetch|build|predict|stress|fixed|all]`: `experiments/cabana/` (CommunicationPlan's
createFromImports, PR #835: a round-1 wildcard receive takes a round-2 id and the plan hangs; the
in-tree test CommPlan.Test10NoTopo at 3 ranks), `experiments/stempy/` (gatherEvents in 3.3.5,
issue #292: the map receive takes another worker's size and cereal throws; a harness around
stempy's own gather code at 4 and 8 ranks), `experiments/mfem332/` (GroupTopology::Create in
MFEM 3.3.2, c52c6243b: a receive takes a row of the next ParMesh's call; `twomesh.cpp`, two meshes
back to back, at 4 and 8 ranks), `experiments/dealii8929/` (deal.II's ConsensusAlgorithm_NBX at
master 2c1b27fbee49 of 21 Oct 2019, issue #8929: a slow rank's post-barrier Iprobe takes the next
call's request; the fix is the merge f9ea339613b8 of PR #8997, a CollectiveMutex in `run()`;
`nbx_calls.cc`, three NBX calls back to back, at 4 and 8 ranks) and `experiments/lammps/`
(Irregular::create_atom before 411c069b: blocking count sends before the wildcard receives, a
deadlock without eager buffering; `in.displace` at 4 and 8 ranks). `fetch` downloads the version
with the bug and its fix and every dependency (Kokkos 4.1.00, googletest 1.14.0 and CMake 3.28.3
for Cabana; cereal and BigMPI at pinned commits for stempy; HYPRE 2.11.2 and METIS 4.0.3 for
MFEM; CMake 3.28.3 for deal.II, whose two commits come as GitHub's archives of them) under
`third_party/apps/<case>/`, each archive checked by sha256 (`fetch_checked` in
`experiments/harness.sh`); `build` builds with the Open MPI wrappers at `MAKE_JOBS` (8). Every
case exports `OMPI_MCA_btl_vader_single_copy_mechanism=none`: the container refuses
`process_vm_readv`, and Open MPI's shared-memory transport would print a line per refused
transfer. `predict` runs `experiments/history_predict.py` (`experiments/lammps/predict.py` for
LAMMPS), `stress` `experiments/history_stress.py` on the version with the bug, and `fixed` both
on the fix; the tables are `experiments/results/<case>/{predict,stress}-<version>.csv`, the
outputs of failed runs, replays and controls under `outputs/` there (not committed).

`history_predict.py` traces `RUNS` runs per process count, analyses each clean one (status 0 and
the output `--ok` expects), replays its findings of an error class with `stretto confirm` and,
with `--classify`, the alternatives of the kinds `--replay` names with their horizon pins and
controls; each traced run with its analysis and replays is a process of its own, `JOBS` at a
time, and every run of one campaign runs in one directory. The classifiers:
`experiments/stempy/classify.py` (cross: the receive would take a size where it took a map, or
the reverse) and `experiments/mfem332/classify.py` (cross: the receive and the one that took the
message in the run lie in different calls of Create, calls counted by the waits of Create's
closing MPI_Waitall) and `experiments/dealii8929/classify.py` (cross: a probe of NBX's request tag
12 and the request it would see lie in different calls, a rank's call counted by its Ibarriers
before its last request send; the cross alternatives are flag flips of the post-barrier Iprobe,
replayed with `STRETTO_PIN_FLIP`). deal.II's case builds each commit in Release with MPI only at
`MAKE_JOBS` (12), about 8 minutes, and links the driver against it. Its replays run with
`TIMEOUT=5 JOBS=1`: a replay that hangs spins in two alternating polls, whose records the tracer
does not fold, and wrote gigabytes in 20 s; `stretto.confirm.judge_replay` reads no replay trace
over 200 MB. A normal run takes under a second. Its controls pin the recorded false of the flip
once and nothing after the horizon, and under the replay library the race strikes on its own in
some of them, mostly in other ranks' loops; such a replay is inconclusive, and the tables count
a replay as confirmed only where its control printed the expected answers (campaign of 28 Oct,
apollo node 0, 12 processors). Cabana's campaign classifies nothing: its deadlock is an L1+SP finding,
which `stretto confirm` replays with the explorer's witness. MFEM's is analysed at L1 only (the
explorer hits its state cap on these traces), and stempy's at 8 ranks too: on one 8-rank trace
the explorer had not finished after 15 minutes (26 Oct, a-p13), while a 4-rank trace takes 0.2 s.
`lammps/predict.py` reports each traced run's 2-buffering finding and reruns the untraced program
`REPLAYS` times with the default settings and on TCP with the eager threshold just below and at
the bound (`experiments/b_impl.py`'s TCP header, as E2). The stress settings are plain runs and
runs with the replay library's random delays (per rank one of 0, 0, 0, 1, 5 and 20 ms, the delays
of NPB MG and deal.II), and for LAMMPS also Open MPI's eager threshold forced down to 0 bytes, as
the corpora's stress testing does.

The campaign of 26 Oct ran every step of the four cases one after another in one container on
a-p13 (`--cpuset-cpus 0-9,40-49 -m 24g`; other lanes' containers ran on other processors of the
node) at the defaults: Cabana `RUNS=15` at 3 ranks, `STRESS_RUNS=40` at 3 and 4, with one call
and two (`--gtest_repeat=2`); stempy `RUNS=15` and MFEM `RUNS=20` at 4 and 8, `STRESS_RUNS=40`;
LAMMPS `RUNS=20`, `REPLAYS=10`, `STRESS_RUNS=40` at 4 and 8; `JOBS=3`. Fetch and build took 4
minutes for all four (1.6 GB under `third_party/apps/`); the campaigns took about 6 minutes for
stempy, 3 for MFEM, 36 for LAMMPS (most of it the 30 s timeouts of the hanging reruns and the
per-run `addr2line` that names the cycle's call sites) and 43 for Cabana (25 of them the
prediction: a 3-rank trace's analysis takes about a minute, nearly all of it the explorer, and
each of its 160 replays hangs until its 20 s timeout), 87 minutes in all. deal.II's NBX case ran
on 28 Oct on apollo (`--cpuset-cpus 4-9,36-41 -m 24g`) at `RUNS=10` at 4 and 8, `STRESS_RUNS=40`,
`TIMEOUT=5 JOBS=1`: fetch and build took 15 minutes (1.7 GB), the campaign 38 (1 360 replays,
each with its control, under a second each). An earlier pass of its stress step at `JOBS=2`
(16 ranks on 12 processors, not committed) failed 23 of 40 plain runs at 8 ranks, against 1 of
40 at `JOBS=1`: oversubscription exposes this race. The scouting
prototypes of the same day (commit dca7f96) differ in three ways: they confirmed or replayed at
most three findings per trace, these every one (Cabana 160 confirmations instead of 28, stempy
360 cross replays instead of 90, MFEM 120 instead of 42); they ran fewer runs in places (MFEM
30 stress runs per setting and 12 traced runs of 3.4, LAMMPS 10 traced runs and 5 reruns, no
untraced LAMMPS runs); and their stress runs ran next to other campaigns, while the failure
rates of stempy and MFEM depend on the load (stempy's plain runs failed 5 of 40 and 21 of 40
there, none here).

## Two new bugs in current code (E5h)

Two bugs that Stretto found in current code and that a separate verification of 27 Oct
reproduced, each a case like those of E5g with `run.sh [fetch|build|predict|stress|fixed|all]`
(QE also `inputs`): `experiments/superlu3d/` (SuperLU_DIST master 9f7c819, the same commit as
9.3.1: the L-solve and U-solve loops of the default 3D solve receive with `MPI_ANY_SOURCE` and
`MPI_ANY_TAG` and the barrier between them is commented out, so on a reducible matrix the
L-solve loop can take a U-solve message and the solve hangs or returns a wrong x; the driver is
the unmodified `EXAMPLE/pddrive3d`; the fix `barrier.patch` restores the barrier) and
`experiments/qeelph/` (Quantum ESPRESSO develop 615e40c, PHonon's `elph_prt`: with LSDA and three
or more pools both spins of a k point are sent to the ionode at once, with tags that do not
depend on the spin, and received from any source, so the printed electron-phonon table can have
the spins exchanged or mixed; the driver is the test-suite's Ni case at X with
`electron_phonon='prt'` and k(39), 3 ranks, `-nk 3`; the fix `spin-tags.patch` adds `ispn - 1` to
the tags). Neither is reported upstream yet.

`superlu3d/run.sh fetch` downloads SuperLU_DIST's archive at the commit, CMake 3.28.3 and NOS2
and mhd3200b from NIST's Matrix Market (the SuiteSparse collection answers 403 since 16 Oct),
checks every archive's and every matrix's sha256, and writes the block-diagonal matrices with
`blkdiag.py` (`12 6`: six 12x12 grid operators, `8 10`: ten 8x8), checked by sha256 too; g20.rua
comes with the source. `build` builds `pddrive3d` with and without the patch for Open MPI and
MPICH (`MPIS`), with CMake's defaults but no ParMETIS (not in the image; the column ordering is
then `MMD_AT_PLUS_A`), the internal BLAS and double precision only, `-O2 -g`; OpenMP stays on and
every run has `OMP_NUM_THREADS=1`. The settings (`SETTINGS`) are NOS2, mhd3200b and the six
12x12 blocks on the 1x3x1 grid, the ten 8x8 blocks on 2x3x1, and the connected g20 on 1x3x1 as
the contrast. `predict` traces `RUNS` runs per setting and MPI, analyses each clean one at L1
(the explorer is not needed: the alternatives are L1 findings), and replays a seeded sample of
`SAMPLE` cross alternatives per setting (`history_predict.py --sample`; `classify.py`: a receive
whose recorded message carries one solve's tag and whose alternative the other's) with their
horizon pins and controls, `TIMEOUT` (60) seconds each; a traced run gets 120 seconds. A run is
correct when the x error pddrive3d prints is at most 1e-4 (`judge.py`). `stress` runs
`STRESS_RUNS` plain and delayed runs per setting, with a timeout of `SLOW_TIMEOUT` (300) seconds
for NOS2 and mhd3200b, whose delayed runs take up to three minutes when they finish (NOS2 makes
about 7 700 MPI calls per process), and `TIMEOUT` for the others.

`qeelph/run.sh fetch` downloads QE's archive at the commit from GitLab, the three submodules its
build needs (devicexlib, wannier90, libmbd) at the commits QE records in
`external/submodule_commit_hash_records`, CMake and the test-suite's Ni pseudopotential, each
checked by sha256, and unpacks the submodules into `external/` with an empty `.git` marker, since
QE's CMake clones a submodule into a directory without one. `build` builds `pw.x` and `ph.x` with
and without the patch with the MPICH wrappers (Open MPI's Fortran bindings call `PMPI_*`
directly, below the tracer), no OpenMP, no ScaLAPACK, QE's internal FFTW, the system's
reference BLAS and LAPACK and `-fno-lto`. `inputs` runs the scf of the test-suite's `ni.scf.in`
(3 ranks, `-nk 3`) into `run/k39/`, writes `ph.in` from `ni.phX.in` and runs the reference: ph.x
with one pool (`-nk 1`), where `elph_prt` sends nothing. `predict` and `stress` run every run in
a fresh copy of `run/k39/` (`--base`: ph.x writes its outdir), replay every cross alternative
(`classify.py`: a receive of `elph_prt` that would take another pool's message), and judge each
table against the reference (`judge.py`, with `elphtab.py`: the eigenvalues as printed and
`|g_sym|` to 5e-3, the gauge-invariant column).

On the 2x3x1 grid the analysis also reports class 1b (cross-purpose) for a receive that would
take the other tag of its own solve, with the fix as without it (about 60 per traced run of the
fix on blk8x10). The loops handle both tags of their solve, so `superlu3d/run.sh tags` replays a
seeded sample of `SAMPLE` of them per MPI on the fix (`TAG_SETTINGS`, blk8x10 at 2x3x1) with
their controls, into `tags-9f7c819-barrier-<mpi>-<matrix>-<grid>.csv`; `all` ends with it.

The campaign of 28 Oct ran `qeelph/run.sh` and then `superlu3d/run.sh`, every step at the
defaults (`JOBS=3`), one after another in one container on a-p13 (`--cpuset-cpus 0-9,40-49 -m
24g`). The archives were already on disk from a probe of the download addresses that morning, so
`fetch` took seconds. QE: build 3 minutes (both trees, `-j8`), inputs 14 s, predict 3 minutes,
stress 5, fixed 5, 17 minutes in all. SuperLU_DIST: build 45 s (four builds), predict 48 minutes,
stress 3 hours 19 minutes (nearly all of it delayed runs hanging until their timeouts, 300 s on
NOS2 and mhd3200b; mhd3200b's delayed runs that finished took up to 170 s), fixed 63 minutes,
tags one minute (added after the others had run, at commit 2266720), 5 hours 12 minutes in all.
Disk: 2.1 GB under `third_party/apps/qeelph/` (the archives 0.33 GB, wannier90's 0.23 GB of it,
and two source trees and builds) and 0.34 GB under `third_party/apps/superlu3d/`.

The verification of 27 Oct (its own scripts, outside the repository) differs in four ways. It
analysed every finished traced run of QE, also those that had printed a wrong table themselves (4
of 12), where these tables analyse only clean ones (6 of 10 here), and judged tables against the
fix's table at the same pool layout by the gauge-dependent `|g|` column, where these use the
one-pool table and `|g_sym|`; it also ran Open MPI builds untraced (plain and with the TCP eager
limit forced down), which this case leaves out. Its delayed runs drew each run's delays from a
seed of its own label, where `history_stress.py` draws them from the run's number and process
count, so the delays of the two campaigns differ. Its controls all finished correctly; here 3 of
the 10 on blk8x10 at 2x3x1 with Open MPI did not (2 hung, 1 wrong x), as untraced runs of that
setting fail too (7 of 40 plain): a control pins only the alternative's horizon. And it stressed
three reducible matrices, not mhd3200b, and did not replay the other-tag alternatives.

## Happens-before selection against the check (E8b)

`experiments/e8_hb.py [trace|compare|replay|all]`, inside the container. `trace` traces the
applications it compares into `experiments/results/e8/` with the binaries the application
scripts build (AMG at 8 ranks; HYPRE 2.10.1 at 4 and 8 ranks under `HYPRE_DIR`; NPB MG 2.4.1
class S at 16 and 32 ranks under `NPB_MG_DIR`). `compare` judges every pair (wildcard receive
or probe, send) by the two happens-before rules of `analysis/stretto/hb.py` and by the check,
on the corpus traces of the latest run (`experiments/results/{mbi,mbb}/<program>/trace`), the
idioms (`traces/openmpi`) and those applications, and with `--synthetic N` on random programs
that the explorer decides; it writes `e8_hb_counts.csv` (pairs per program, kind of receive and
verdicts), `e8_hb.csv` (one row per disagreement) and `e8_hb_traces.csv`. MG at 32 ranks takes
about 20 minutes of it, in the generic check of nonblocking alternatives. `replay` replays up
to `--sample` disagreements per program and class with the tracer preloaded: it applies the
pins and records each replay, whose trace tells a run of the program from one that only the
pins make possible. A replay that hangs waits out `--timeout` (corpus programs) or
`--app-timeout` (applications). The committed tables come from `e8_hb.py all --synthetic 100
--max-states 100000 --jobs 2` in a container on 12 processors; at the explorer's default cap
the generator keeps larger programs but takes a minute or more for each. Their synthetic rows
were redone on 22 Oct 2026 by `e8_hb.py compare --only synthetic --synthetic 100 --max-states
100000` with `--out`, `--counts-out` and `--traces-out` elsewhere, put in place of the old
synthetic rows: a fix of the enumeration's pruning changed the candidates of one synthetic
program and of no trace (about 25 minutes, one process). They were redone the same way later that
day for the explorer's ready-send rule (docs/model.md §2, ready sends), which can change both the
executions the generator draws traces from and the ones that decide a disagreement; every
synthetic row came out as before.

## Baselines: NINJA and MUST 1.11.2

`experiments/ninja/build.sh` (inside the container) clones NINJA v1.0.2 into `third_party/ninja`
and builds its library for both MPI implementations, as shipped and with the two repairs the
runs use (random noise, Fortran programs; the script says why), and NINJA's ParaSails replica.
`experiments/ninja/campaign.sh [calibrate|hypre|mbi|mg]` then runs the replica, HYPRE (mount the
HYPRE builds and set `HYPRE_DIR`, as for the HYPRE campaign), the MBI corpus (its binaries under
`experiments/results/mbi/*/main`) and NPB MG 2.4.1 (`NPB_MG_DIR`) under each mode, one run at a
time except the corpus (`JOBS`), into `experiments/results/ninja/`. The campaign of 21 Oct
2026 ran on `CPUS=20-25,60-65` (borrowed until 21:19 UTC) at commit 3b8e846: `RUNS=10
campaign.sh calibrate`, then `hypre` for 2.10.1 at 4 ranks; the rest was cut to fit the window
and made the same `run.py` calls `campaign.sh` makes, without random noise of 1.2 s: HYPRE 2.10.1
at 8 ranks and 2.11.0 at 4 and 8, MG at 16 ranks, then the MBI corpus in the application-centric,
random (50 ms) and system-centric modes. One 8-rank run of 2.10.1 that the first invocation
recorded before it was stopped (it finished) is not in the table, so that each configuration
has 40 runs.

`experiments/must/build.sh` builds the MUST 1.11.2 image (`stretto-must:1.11.2`) from MUST's
release archive in `third_party/must/`, checked by sha256. The two runs per corpus, on the host:

```bash
export MUST_IMAGE=stretto-must:1.11.2 MUST_PREFIX=/MBB-builds/MUST1112 MUST_CACHE=$HOME/must-cache MUST_CPUS=...
for c in mbi mbb; do
  python3 experiments/mbi/run_must.py --jobs 3 --timeout 60 --column must1112 experiments/results/$c/$c.csv
  MUST_TSAN=1 python3 experiments/mbi/run_must.py --jobs 3 --timeout 60 --column must1112tsan experiments/results/$c/$c.csv
done
```

MUST builds the ThreadSanitizer tool layouts at run time into `MUST_CACHE`, which
`must_run.sh` creates as the user (a directory docker creates for the volume belongs to root,
and every run then fails); with `MUST_TSAN=1`, `run_must.py` runs the first program of each
process count alone before the others, so that parallel runs do not build the same layout.
The four runs of 21 Oct 2026 (UTC) took 12 minutes (MBI, plain), 46 (MPI-BugBench, plain), 16
(MBI with ThreadSanitizer) and 80 (MPI-BugBench with ThreadSanitizer) on `CPUS=20-25,60-65`, from
the copy deployed at commit 3b8e846; their tables `<corpus>/must1112*.csv` were then merged
(`run_must.py --merge-only --column ...`) into the corpus tables of the current commit.

## Baseline: MPI-PRV (E9)

`experiments/mpiprv/` runs MPI-PRV's artifact image, `mpiprv/mpiprv` pinned by digest in
`experiments/mpiprv/prv.sh` (24 GB on disk), unchanged; `experiments/mpiprv/README.md` lists
each script and its table. Stretto's tracer and pin library, built for Open MPI in the
experiment image, run inside MPI-PRV's image too, since both use the Ubuntu package of Open MPI
4.1.6. Every script but `stretto_corpus.py` (experiment image) runs through `prv.sh`, which
sources the image's `/root/.bashrc`, runs as root with `--cap-add SYS_PTRACE` and hands the
files back. The runs of 21 and 22 Oct 2026 (UTC) used `CPUS=26-27,66-67` of the second machine
and `MEMORY=16g`, one step at a time, from copies deployed at the commits their rows name:
`rq1.sh` (RQ1, the motivating example, RQ2) 27 minutes, `probes.sh` 3, `run.py` 8, `adept.sh`
43, `apps.py` 1 h 46 min (most of it clustalW at 20 processes and kf-ray's analyses),
`stretto_corpus.py` 2; about 6 GB under `experiments/mpiprv/work/`. Without the capability Open
MPI's single-copy transfers fail and the artifact's RQ1 program for property 6 hangs. kf-ray's
rank 0 ends with a segmentation fault with or without the tracer, so `apps.py` does not replay
it. `artifact/reproduce.sh rq2` runs every step (`MPIPRV=0` leaves them out).

## Replays as runs of the program (E8c)

A replay pins wildcard receives and probes to named sources, which makes it another program:
it can match every pin of an alternative that no run of the program has (E8b, idiom 14).
`stretto.confirm.run_checked` therefore runs every replay and control with the tracer
preloaded when the tracer is built. The tracer applies the pins as the replay library does
and records the run with the original envelopes, and `judge_replay` reads that trace back:
the replay counts as a run of the program if its matches keep MPI's matching order and its
constraint graph is acyclic, with each receive still pending at the end read as unmatched or
as matched to a message no other receive took; a replay that hangs is judged at its end too
(a receive or probe still waiting there that takes, without its pin, a message nobody took
is no state the program stays in). `confirm`, `run_mbi.py`, `replay_sample.py` and the
campaigns' `predict.py` write `run_valid`, `violation`, `control_valid` and
`control_violation` into every replay row; `run_mbi.py` adds `strict_verdict`, the verdict
that also needs `run_valid`.

The rerun of every confirmation claim is in `experiments/results/valid/`, made in a copy of
the tree at the commit its rows name (`git archive HEAD`, `COMMIT` written) in containers on
12 processors of the second machine, with the inputs of the earlier campaigns mounted
read-only, by the commands below; `experiments/valid/run.sh` runs the same on the paths of an
artifact checkout (`artifact/reproduce.sh rq6`):

```bash
J="export PYTHONPATH=/w/analysis OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_hwloc_base_binding_policy=none"
# MBI, E1 and E3b: every replay again, from the corpus run's program directories (trace and
# binary), copied to work/mbi; the table and its replays.csv are read, not rewritten
P='^(MessageRace_(Allgather_Send_Irecv|Alltoall_Send_Irecv|Bcast_Send_Irecv|Gather_Isend_Irecv|Gather_Send_Irecv|Loop_Isend_Irecv|Loop_Isend_Recv|Loop_Send_Irecv|Loop_Send_Recv|Reduce_Isend_Irecv|tag_ANY_TAG_1_Send_Recv)_nok|MessageRace_tag_ANY_TAG_ANY_TAG_Send_Recv_ok)$'
experiments/container/run.sh bash -c "$J; python3 experiments/mbi/run_mbi.py --replay-only --select '$P' --work work/mbi \
  --out experiments/results/mbi/mbi.csv --replays-out experiments/results/valid/mbi.csv --jobs 3 --timeout 60 \
  --max-states 30000 --sp-max-events 600"
# the same with read bounds (the replays of E3b): add --reads experiments/results/reads/mbi and
# --replays-out experiments/results/valid/reads.csv
# NPB MG 2.4.1 (the build of npbmg/run.sh mounted at /mg), deal.II 9.3.0-rc1 (the build of
# dealii/run.sh mounted where it was built, /w/third_party/apps/dealii) and HYPRE 2.10.1
# (HYPRE_DIR mounted at /h): new traced runs, every alternative pooled, a sample of 60 drawn
# with the seed 20261022 and replayed with its control
D=/w/third_party/apps/dealii
python3 experiments/npbmg/predict.py /mg/NPB2.4.1/NPB2.4-MPI/bin --version 2.4.1 --runs 3 --np 16 --sample 60 \
  --timeout 120 --jobs 1 --out experiments/results/valid/npbmg.csv
python3 experiments/dealii/predict.py $D/drivers-9.3.0-rc1 --version 9.3.0-rc1 --runs 5 --np 4 --kinds cross --sample 60 \
  --expected "$D/dealii-9.3.0-rc1/tests/remote_point_evaluation/mapping_01.mpirun={np}.output" \
  --normalize $D/dealii-9.3.0-rc1/cmake/scripts/normalize.pl --timeout 120 --jobs 2 --out experiments/results/valid/dealii.csv
python3 experiments/hypre/predict.py /h/hypre-2.10.1/test --runs 10 --np 4 8 --kinds cross --sample 60 \
  --timeout 60 --jobs 2 --out experiments/results/valid/hypre.csv
# AMG and Nekbone: the alternatives of their committed samples, on the traces they were drawn
# from (amg/run.sh and nekbone/run.sh, mounted at /amgtrace and /nektrace); Nekbone in two
# halves of 15 rows, one container each (40 GB), whose tables are joined
python3 experiments/replay_sample.py --from-csv experiments/results/amg/replay_sample.csv --timeout 600 \
  --out experiments/results/valid/amg.csv /amgtrace 8 /amg/amg -P 2 2 2 -n 16 16 16 -problem 1
(cd /nek && python3 /w/experiments/replay_sample.py --from-csv /w/work/nek/half1.csv \
  --mpi mpich --timeout 600 --out /w/work/nek/valid1.csv /nektrace 8 ./nekbone data)
```

A check of one Nekbone replay's trace (ten million records) takes about 17 GB and seven
minutes in one process; `replay_sample.py --from-csv` lets the original trace go before the
first replay, so a 40 GB container holds one sample.

The traces of the earlier application campaigns were not kept (`predict.py` removes each
after its replays), so their pins cannot be replayed again; the new samples come from new
traced runs of the same builds. A replay under the tracer runs a little slower than under the
replay library. Open MPI's `mpirun` merges the ranks' stderr in chunks (Notes), so a pin's
report line can be cut apart; the first rerun of Nekbone's sample (at 58fa178) counted three
of its first four replays as missing a pin, while a repetition of the first reported every
one of its 20,277 required pins, so the replays now also read the pins taken from their own
trace (13f2174) and Nekbone's sample was run again from the start. `experiments/tables.py`
reports the campaigns side by side in E8c of `docs/results.md`.

The reruns of 22 Oct took about eight hours on `CPUS=12-17,52-57`, up to four containers at a
time, with `STRETTO_KEEP_REPLAYS` set (nothing was kept: every replay and control was judged a
run of the program). A first rerun of the MBI replays shared the processors with three other
campaign containers; three of its controls, of programs that finish in half a second, then
hit the 60 s timeout, and one replay ended with a segmentation fault of a rank, which twelve
repetitions of the same replay (six under the tracer, six under the replay library) did not
show again. The committed MBI tables come from a second rerun with the processors to
themselves; both reruns judged every replay and control a run of the program. A replay of
`MessageRace_Allgather_Send_Irecv_nok` with its second receive pinned to a tag nobody sends
(`STRETTO_PIN=1:0:2:0,1:1:0:7`) shows what the check catches: the run hangs in the wait for
that receive while rank 0's message, which the receive takes without its pin, is still
there, and `judge_replay` says so.

## Scouting current releases for a new matching bug (RQ6b)

`experiments/scout.py` traces clean runs of one driver, analyses each, and replays every probe
or receive alternative with the pins of its whole horizon and with its control, comparing the
outputs (or, with `--output-file`, a file the program writes, after an optional `perl -p`
normaliser, as deal.II's tests need). It classifies an alternative by the message it would take
against the one it took: `cross-tag` (another tag), `cross-phase` (a message its sender issued
after a different number of collectives on the communicator, i.e. another exchange when the
exchanges are separated by a collective on the sending side), or `same`. Each row carries the
realisable-threshold range `B` and the message size, and the `run_valid`/`control_valid` columns
that say the replay and its control are runs of the program without the pins. The campaign
scripts below drive it; each writes `experiments/results/<code>/`.

Since 22 Oct each traced run's row also has `by_site`: every finding of the run by class, kind
and call site, replayed or not, so that triage by site does not depend on the sample. A site is
named by the outermost function its MPI call is inlined into, with the inlined location in
brackets (PETSc calls MPI through inline wrappers in `petscsys.h`, which would otherwise name
every site), from one `addr2line` per object; a library built without debug information (the
deal.II Release build) leaves its sites as `object+offset`, which `addr2line -f -C -e <object>
<offset-1>` names by symbol. `--same-sample S` replays every alternative of an error class, of
another tag or of another exchange, and a seeded sample of `S` of the rest, the same-exchange
alternatives, which PETSc's, MFEM's and deal.II's probe loops produce by the hundred or the
hundred thousand per run. The campaign scripts pass `SAME_SAMPLE` (20 per driver; `all` replays
every one). A receive alternative whose steal has no feasible horizon is replayed as the swap
the analysis found (two receives posted together exchanging their messages, as in
`PetscCommBuildTwoSided`); before that, 37 of PETSc's sampled alternatives were reported as
`no horizon` and not replayed. Each trace stays on disk, not in memory, from its analysis until
the sample is drawn, and each chosen alternative's horizon is computed once: an MFEM run at 8
processes has up to five million records, keeping ten traces in memory went past the
container's 48 GB (two drivers were killed with status 137), and one feasibility check of such a
trace takes minutes.

The scouts of 22 Oct used the tracer from before communicator creation was recorded at every
member: a trace of it that has an `MPI_Comm_split`, `MPI_Comm_split_type`, `MPI_Comm_create`,
`MPI_Cart_create` or `MPI_Graph_create` now loads as degraded (`creation-unknown`, observed
findings only), since the ranks that obtained `MPI_COMM_NULL` left no record. One traced run per
driver and process count with that tracer shows which tables rest on such traces: every driver
of `mfem/predict.csv` (HYPRE's sub-communicators, created by `MPI_Comm_create` a different number
of times per rank, for example 11, 9, 7 and 8 in `ex6p` at 4 processes), and in
`petsc/predict.csv` the drivers `ex2-boomeramg` (the same, on 3 of 4 ranks) and `ex2-tfs`
(PCTFS's `MPI_Comm_create`, once per rank); no other driver of `petsc/predict.csv`, nor
`petsc/scan.csv` or `dealii98/predict.csv`, creates a communicator that way. Their rows stay as
they were made; a rerun with the current tracer re-traces those drivers.

### HYPRE 3.2.0 ParaSails: a level race in the current release

`experiments/hypre3/run.sh [fetch|build|predict|stress|ninja|all]` downloads HYPRE 3.2.0
(`sha256 5273205a310fb6aa3ae506ce216760fb67b30e02024874f3cdb8b811e4801de7`; its
`src/distributed_ls/ParaSails/ParaSails.c` is byte-identical to master at 9f52d27,
`sha256 7f682a9d...`) and builds it with the Open MPI wrappers. `ExchangePrunedRows` sends every
pattern level's row requests with tag 221 and probes `MPI_ANY_SOURCE`, with no collective between
one level's probes and the next level's requests, so with two or more levels a probe can take the
next level's request and the setup hangs (the 2.10.1 race of `experiments/hypre/`, left across
levels rather than across the pruned and stored exchange that 2.11.0 split by tag). The default
level count is 1 and hypre's own drivers fix it there (`ex5.c` hard-codes 1, `test/ij.c` sets
`max_levels = 1` for its ParaSails solvers), so the driver is `ex5.c` with one added option,
`-sai_levels`, which sets ParaSails' `nlevels` and nothing else. `predict` traces `RUNS` runs per
process count (4, 8) and level count (1, 2); `stress` and `ninja` are the untraced baselines (the
budget and delays of the 2.10.1 campaign). `VARIANT=fix` builds, in a copy of the tree, a minimal
fix (the requests of even levels under a tag of their own, 227) and runs `predict`/`stress` on it
(`-fix` tables). The campaign of 22 Oct ran `RUNS=10` at `JOBS=2`, `STRESS_RUNS=40`, `TIMEOUT=30`,
in the newbug container (`--cpuset-cpus 6-9,12-19,46-49,52-59 -m 48g`). `HYPRE3_DIR` holds the
tree. The cross-level alternative is realisable at `B >= 920` bytes, the pruned-rows reply size;
Open MPI's default shared-memory eager limit is 4040 bytes (`experiments/results/b_impl.csv`), so
the race occurs at the default settings, which is why the replays hang with no eager limit forced.
`predict.csv` is the first campaign (made at e3d3933, before the table had the `B` and `bytes`
columns); `predict-fix.csv`, `stress*.csv` and `ninja*.csv` come from a copy at 0ca587d. The
stress, NINJA and fixed-variant runs shared the container with the PETSc replay campaign, so
they were not run on an idle machine. A first NINJA pass ran without `third_party/ninja` built:
`run.py` preloaded a library that was not there (the dynamic loader only warns), so those runs
were plain; it was discarded and NINJA built (`experiments/ninja/build.sh fetch build`) before
the committed tables. `run.py` now refuses to start a NINJA mode without the library.
The replay library's delays are sleeps before a call, so they cannot make a request issued before
the level's Allreduce arrive after a request issued after it, which the race needs; NINJA delays
sends in transit from a helper thread and can.

The race is realisable under MPICH's defaults too. `experiments/b_impl.py --mpi mpich` builds the
head-to-head program with MPICH's wrapper, launches it with Open MPI's `mpirun` (as every MPICH run
here: the image's MPICH 4.2.0 is built with PMIx and its own hydra starts singletons) and writes
`experiments/results/b_impl_mpich.csv`. The image's MPICH is the `ch4:ucx` device. With its
defaults, two ranks on one node buffer up to 650 633 bytes on every send path (`MPI_Send`,
`MPI_Isend`, persistent); with `MPIR_CVAR_NOLOCAL=1`, which sends every message through the UCX
netmod, the same; with UCX restricted to TCP no exchange up to the 1 MiB cap hangs. The race's
cross-level alternatives are realisable from thresholds between 256 and 3 868 bytes (920 for
`ex5`, 1 340 for PETSc's `ex2`, 256 to 3 868 for `ex45`, some of whose are realisable at any
threshold), far below every one of these. UCX chooses its rendezvous threshold at run time from
its model of the transports, so the shared-memory figure is this machine's, not a constant of
MPICH.

### PETSc 3.26.0: the same race through an unmodified driver

`experiments/petsc/run.sh [fetch|build|parasails|predict|stress|ninja|scan|all]` builds PETSc 3.26.0
(`sha256 3f1d722d...`) with f2cblaslapack 3.8.0.q2 (`sha256 12fa8d50...`) and the HYPRE 3.2.0 it
downloads, Open MPI wrappers, optimised. PCHYPRE exposes ParaSails' level count and threshold, so
PETSc's own KSP tutorial `ex2` reaches the race with command-line options only, nothing patched:
`-pc_type hypre -pc_hypre_type parasails -pc_hypre_parasails_nlevels 2 -pc_hypre_parasails_thresh
0.01`. PETSc 3.26.0 passes the level count to HYPRE only together with the threshold
(`PCSetFromOptions_HYPRE_ParaSails`, `src/ksp/pc/impls/hypre/impl/ihypre.c`: `HYPRE_ParaSailsSetParams`
inside the `if` of `-pc_hypre_parasails_thresh`), so `-pc_hypre_parasails_nlevels 2` alone runs one
level (ParaSails' logging prints `num_levels 1` while `-ksp_view` prints `nlevels 2`) and shows no
cross alternative; with the threshold given, at 0.01, 0.05 or PETSc's default 0.1 alike, every
level count of two or more does (`scan.csv`). `parasails` runs the two-level case with the
threshold 0.01 ("dense"), its one-level control and the level count without a threshold
(`parasails-default-m32.csv` is a first pass of the latter at `-m 32`, made at 3a87e3a); `predict` scouts
PETSc's own wildcard sites (below). `stress` and `ninja` are the baselines on the dense
two-level case, and `scan` (run from a copy at 518a9df) the reach of the race over threshold,
level count and symmetry setting on `ex2` and on `ex45`'s 3D Laplacian, analysis only. The cross
alternatives of `ex2` at `-m 48 -n 48` are realisable at `B >= 1340` bytes, again below Open MPI's
default eager limit. The campaign of 22 Oct ran `RUNS=10 JOBS=2 STRESS_RUNS=40 TIMEOUT=30` from a
copy at 0ca587d; the third ParaSails driver (the level count without a threshold) was stopped
before its replays, as the scan covers it, and `stress` was stopped after its two-level block
(160 runs) and 43 runs of the one-level control. NINJA's application-centric mode ended every
`ex2` run after its learning run with exit status 59 (`APP-ERROR:59` in `ninja.csv`; not
investigated), so only its random and system-centric modes give results on PETSc. The first scan
(at 518a9df) was stopped with `ex45` complete at 4 processes; the committed `scan.csv` is a whole
rerun from a copy at f372280 (22 Oct, about an hour in the newbug container next to the other
campaigns): 144 traced runs, all finished. Every one of the 96 runs with two or three levels has
cross-level alternatives and none of the 48 with one; `ex45` at 8 processes adds alternatives
realisable from 256 bytes, and 48 of the multi-level runs (all of them `ex45`) have some
realisable at every threshold. There is no PETSc build with the fixed HYPRE, so the NINJA control
of the fix was made on the HYPRE driver only.

Rerunning both campaigns in full, as `artifact/reproduce.sh rq6` does (`NEWBUG=0` skips them),
takes about eight hours at `JOBS=2`, an estimate from the run times the tables record and their
run counts: about 2 hours for the traced runs and replays of `ex5`, 1 for its fixed variant, 1
for the untraced runs and NINJA on both, 2.5 for PETSc's ParaSails step with its three drivers,
0.5 for its untraced runs and NINJA, and 1 for the full scan (its rerun of 22 Oct, next to other
campaigns; each `ex45` analysis at 8 processes takes about three minutes). The builds take 1.3 GB
of disk (each HYPRE tree 0.2 GB, PETSc with its HYPRE 0.8 GB); traces are removed once analysed.

### PETSc 3.26.0's own wildcard sites: every alternative within one exchange

`experiments/petsc/run.sh predict` drives PETSc's own `MPI_ANY_SOURCE` sites with nine drivers
built from the KSP tutorials `ex2` and `ex3` and their options: GAMG (`PetscCommBuildTwoSided`,
`PetscGatherMessageLengths`), ASM with overlap 2 (`MatIncreaseOverlap`), BoomerAMG (HYPRE's
`hypre_DataExchangeList` through PETSc), `ex3` (the Mat and Vec stashes) and `ex3` with the legacy
stashes and the allreduce variant of `PetscCommBuildTwoSided`; and for the older sites that do not
take a fresh tag per call, PCTFS (`comm.c` and `gs.c` on `MPI_COMM_WORLD` with fixed tags; powers
of two only), SBAIJ with PCJACOBI's row maximum (`MatGetRowMaxAbs_MPISBAIJ`, `MPI_ANY_SOURCE` and
`MPI_ANY_TAG`) and SBAIJ with ASM overlap 2, by default and with `-IncreaseOverlap_old`, the only
setting in which `MatIncreaseOverlap_MPISBAIJ_Once` and its probes run. The campaign of 22 Oct
(`RUNS=5 JOBS=2 SAME_SAMPLE=20`, from a copy at 77deb1b; `predict.csv`) traced 60 runs, all
finished, and found 4 766 alternatives and 1 009 completion-order findings. All but 300 lie within
one exchange: the `MPI_ANY_SOURCE` receives of `PetscCommBuildTwoSided_Allreduce`
(`src/sys/utils/mpits.c:164`, the default variant below 1 024 processes), of
`PetscGatherMessageLengths` and `PetscGatherMessageLengths2` (`mpimesg.c:107, 185, 258`) and of the
legacy `VecStashScatterBegin_Private` (`src/vec/vec/utils/vecstash.c:264-265`), HYPRE's
`hypre_DataExchangeList` under BoomerAMG, and the old SBAIJ overlap's probes (`sbaijov.c:259,
313`). Each of these takes a fresh tag per call (`PetscCommDuplicate`, `PetscObjectGetNewTag`),
starts with a collective and stores every message by its source, so the alternatives only reorder
the sources. The 300 cross-tag alternatives are at `MatGetRowMaxAbs_MPISBAIJ`
(`src/mat/impls/sbaij/mpi/mpisbaij.c:2797`): every rank sends its row maxima to every higher rank
under its own rank as the tag, and every rank receives once per lower rank from `MPI_ANY_SOURCE`
with `MPI_ANY_TAG` and keeps the maximum, which no order changes; the communicator is the matrix's,
PETSc's inner duplicate of the user's, so no message of the user's can be taken. PCTFS's receives
have none: their tags name the sender, and each exchange posts its receives before its sends. All
480 replays (the 300 cross-tag ones and 20 sampled per driver) matched their pins, are runs of the
program and printed the control's output, and every control finished with the traced output: no
new race. A first pass at 1f4af5f pinned every receive alternative as a steal, and 37 of its
sampled alternatives, swaps of two receives posted together, came out as `no horizon`; this table
is the rerun with swaps. The row-maximum driver also shows, in 7 of its 10 traced runs, an
observed `2-buffering` finding ("observed run deadlocks on any implementation with eager threshold
< 2048 bytes"). It holds for the run's own matching, whose blocking sends to every higher rank
precede the receives; with no buffering the receives take the messages in the one order a chain of
synchronous sends allows (each rank first from its nearest lower sender) and the program
completes, so it is not a deadlock of the program.

### MFEM 4.10: every alternative within one exchange

`experiments/mfem/run.sh` builds MFEM 4.10 (`sha256 d5aabe99...`) with METIS 4.0.3 and HYPRE 3.2.0
and scouts eight drivers from its adaptive examples: `ex6p` on `star.mesh` with and without
rebalancing (`-no-reb`; rebalancing is the default) at 4 and 8 processes, on `inline-quad.mesh`,
with p-refinement, and on the triangle mesh `square-disc.mesh` refined non-conformingly (the
default) and conformingly (`-cs`, 4 and 8 processes); and `ex15p` (dynamic refinement,
derefinement and rebalancing) on `star-hilbert.mesh` and `inline-hex.mesh`. The campaign of 22 Oct
(`RUNS=5 SAME_SAMPLE=20`, `JOBS` 1 or 2; each driver ran from the copy its rows name, as the script
was corrected: f372280, 1f4af5f, 3b0f2ee, 855ab8a, a829798; `predict.csv`) traced 55 runs, all
finished, and found 562 361 alternatives and 38 902 completion-order findings, all within one
exchange: HYPRE's `hypre_DataExchangeList` probes (`src/utilities/exchange_data.c:324, 413`,
named `hypre_MPI_Iprobe` since HYPRE's MPI wrappers are functions, not inlined; 519 540); MFEM's
`VarMessage` probes from `MPI_ANY_SOURCE` (`general/communication.hpp:831, 843`) in
`ParNCMesh::Refine` (`mesh/pncmesh.cpp:2140`), `RedistributeElements` (2641, 2768),
`RecvRebalanceDofs` (2905), `Derefine` (2327), `CommunicateGhostData` (3756) and
`ParFiniteElementSpace::BuildParallelConformingInterpolation` (`fem/pfespace.cpp:4314`); and the
receives of `hypre_LocateAssumedPartition` (`src/parcsr_mv/par_csr_assumed_part.c:259`). Each
exchange receives by the probed source and is bounded by collectives (`Refine`'s
`MPI_Allreduce`, the `MPI_Ibarrier` of `RedistributeElements`). `ParMesh::LocalRefinement`'s
`MPI_ANY_TAG` receive (`mesh/pmesh.cpp:3789`), reached only with `-cs`, has no alternative: it
names its neighbour, which sends one message per round, and an `MPI_Allreduce` separates the
rounds. Of the 160 replays (20 per driver), 150 matched their pins, are runs of the program and
printed the control's output. The other 10, late in `ex15p` on the hex mesh, are inconclusive:
the control or the replay does not finish in 120 s because the run leaves the traced schedule
before the pinned probe (`BuildParallelConformingInterpolation` batches its row messages into
rounds by how many `IProbe`s find nothing, which pins do not fix), and the validity check names
a pinned probe still waiting. No new race.

`ex6p` on the triangle mesh and `ex15p` on `star-hilbert.mesh` run at 4 processes only: at 8
their runs have 3 and 5 million records, and with two replays at a time, each judged by analysing
its own trace, the container went past 48 GB: the triangle mesh's scout was killed, and
`ex15p`'s was stopped before its replays. Their 8-process analyses
in those passes found 196 900 alternatives per run (5 runs) and 166 070 (4 runs), all within one
exchange; they are not in the table. NINJA (`experiments/ninja/`) crashed MFEM's examples with a
segmentation fault in every run, with no noise and without p-refinement too, so it gives no
baseline on MFEM.

By reading the code, `ParFiniteElementSpace::OrderPropagation` (`fem/pfespace.cpp:3705-3753`)
sends with `MPI_Isend`, calls `MPI_Barrier`, receives with `MPI_Iprobe` until a probe finds
nothing, and then drops what a second such loop finds. MPI does not make a message sent before a
barrier visible to a probe after it, so an order message can miss its round. The analysis takes
an `MPI_Iprobe` that found a message as finding that message and does not propose that it found
none, so this lies outside its model. On a hex mesh with p-refinement (`ex6p -m inline-hex.mesh
-pref`, 20 order messages per run), making one successful probe on one rank report no message
(an LD_PRELOAD wrapper of `MPI_Iprobe`, 12 settings of rank and probe) left the output identical
to the plain run's, so no consequence was shown; the 2D drivers send no order message at all.

### deal.II 9.8.0: every alternative within one exchange

`experiments/dealii98/run.sh` builds deal.II 9.8.0 (`sha256 d8d66aac...`, the tag's tests fetched
one by one from commit 02c5025 and checksummed) with p4est 2.2, in Release with MPI and p4est
only, and scouts eight of its own tests at 4 processes, each compared with its expected output
after `cmake/scripts/normalize.pl`: `RemotePointEvaluation` (`mapping_01`), the consensus
algorithms, two of `some_to_some`, `point_to_point_pattern_01`, `parallel_partitioner_05`,
`cell_weights_01_back_and_forth_01` and `mpi_noncontiguous_partitioner_02`. The campaign of
22 Oct (`RUNS=5 JOBS=2`, from a copy at f372280; `predict.csv`) traced 40 runs, all finished, and
found 8 419 alternatives, all at probes from `MPI_ANY_SOURCE` within one exchange: the NBX
consensus algorithm's request and answer probes (`ConsensusAlgorithms::NBX::maybe_answer_one_request`,
tag 321, and `all_locally_originated_receives_are_completed`, tag 322), PEX's `answer_one_request`,
`GridTools::internal::exchange_cell_data`, `compute_index_owner_and_requesters` and the index-owner
`Dictionary`, and `RemotePointEvaluation::evaluate_and_process`; and 536 completion-order findings,
which are not replayed. The consensus and some-to-some tests have none. Twenty alternatives, at
tag 322 in two tests, are cross-phase only because an NBX answer can leave before or after its
sender's `MPI_Ibarrier` inside the same exchange, and the phase counts that Ibarrier; answers are
processed by their source. Consecutive consensus calls cannot mix: `run()` takes a
`CollectiveMutex`, whose `lock` and `unlock` are both blocking `MPI_Barrier`s on the communicator
in 9.8.0 (`source/base/mpi.cc`), so one call's late probe cannot see the next call's request even
between two template instantiations, each of which has its own static mutex. The 120 replays (the
20 cross-phase alternatives and 100 sampled ones) all matched their pins, are runs of the program
and wrote the control's output; every control finished with the traced output. deal.II 9.8.0
also still takes a `CollectiveMutex` around both `RemotePointEvaluation` exchanges
(`mpi_remote_point_evaluation.h`, lines 776-777 and 987-988), the fix of the 9.3.0-rc1 race.

## Buffer-guard findings at forced eager limits, and buffer races

`experiments/guard/run.sh thresholds` (not in `all`) traces the guard scenarios,
MPI-BugBench's point-to-point LocalConcurrency programs and idioms 07, 37 and 38 with the guard
and message checksums (`STRETTO_SUMS=1`), and runs each finding's program again with the eager
threshold just below and at the misused message (`experiments/guard/thresholds.py`): Open MPI
over shared memory with `btl_vader_eager_limit` B + 56 and no fast boxes (B < 256 is not
reachable on its send paths), MPICH through UCX (`MPIR_CVAR_NOLOCAL=1`, `UCX_RNDV_THRESH` B +
1). Measured on 30 Oct 2026 on the experiment image: a 4 000-byte message is changed by a later
write at limit 4 055 and not at 4 056 (Open MPI), at UCX threshold 4 000 and not at 4 001
(MPICH). Open MPI's TCP transport is not used: the first message to a peer is read from the
buffer after the call even at an eager size. The table is
`experiments/results/guard/thresholds.csv`.

`experiments/dealii13206/run.sh` (deal.II 9.3.0 from `experiments/dealii/run.sh build` with
`DEALII_VERSIONS=9.3.0`): the test `mpi/fe_tools_extrapolate_03` at 3 ranks, as built and with
the fix of PR 13206 compiled into a library of the file's instantiations that the fixed driver
loads first; traced runs with the guard, untraced runs at MPICH's defaults, with every message
by rendezvous, and just below and at the largest misused message. Results in
`experiments/results/dealii13206/`. In the campaign of 30 Oct the installed tree of another copy
was mounted read-only at `/w/third_party/apps/dealii`, its build prefix, with `EXTRAPOLATE_DIR`
outside it.

Buffer races between threads and tasks (class 3-race) need `-x STRETTO_BUFS=1` at tracing
time; idioms 39 and 40 trace with it (their file `env`). SLATE's `geqrf` tester was traced with
it on 30 Oct in SLATE's image (`experiments/slate`, 2x2, 4 threads, 800 by 800, nb 100).

## Keeping every trace

The drivers delete the traces they record once they have analysed them (a replay's as soon as it
is judged, a traced run's once its alternatives are drawn), or leave one in place for the next
run of the step to replace (`amg/trace8`, the corpus programs' `trace`, the idioms'). With
`KEEP_TRACES` set to a directory, each driver hands every trace it records to `stretto.keep` as
soon as the run is over, or after its analysis where that is timed (E4, the scale runs, the
guard's applications), and an archive of the directory is written:

```bash
KEEP_TRACES=artifact/out/traces artifact/reproduce.sh all     # or on any driver, in or out of the container
```

- An archive is `<KEEP_TRACES>/<campaign>/<name>.tar.xz`, the trace's files under `<name>/`.
  The campaign is the table the run's rows go to, as its path under `experiments/results/`
  without `.csv` (`mbi/mbi`, `guard/mbb`, `reps/mbi-3`, `hypre/predict`, `npbmg/predict-2.4.1`,
  `petsc/scan`, `valid/nekbone`, `scale/samples/amg-64`), or the step for a trace with no table
  of its own (`amg`, `nekbone`, `hypre`, `scale`, `e4/e4`, `guard/apps`, `idioms/openmpi`,
  `mpiprv/apps`, `mpiprv/adept`); `--keep-campaign` names another on `run_mbi.py`, the
  `predict.py` scripts, `scout.py` and `replay_sample.py`. The name is the run as the rows name
  it: the program (`MessageRace_Bcast_Send_Irecv_nok`), the process count and run
  (`np8-run03`, `np4-levels2-run07`, `lu.A.16.rep3`), and for a replay or control the class,
  level or kind, the changed pin and `replay` or `control` (`np8-run03-probe-5.12.2-replay`,
  `MessageRace_Bcast_Send_Irecv_nok__1d-L1+SP-1.0.0.0__control`,
  `07-probe-alt-probe-3.41.1-replay` for the seventh row of a replay sample). A replay's archive
  also holds `replay.txt`: the command, the pins, the outcome, the verdict on its trace, and its
  stderr (the pin lines confirmation reads) and stdout.
- Nothing is overwritten: a name taken already gets `~2`, `~3`, so a step run twice keeps the
  traces of both runs.
- `<KEEP_TRACES>/MANIFEST.tsv` has one line per archive: campaign, name, archive, source (the
  trace directory), files, bytes, archive_bytes, sha256, commit, time. Drivers in several
  containers append to it at once, each line under `flock`.
- A relative directory is the repository's (the containers mount it at `/w`) and must be one git
  ignores, as `artifact/out/traces` is: a new file under the code would make every row's commit
  `-dirty`, so `reproduce.sh` refuses such a directory. An absolute directory is mounted into the
  containers at its own path (`container/run.sh`, `mpiprv/prv.sh`, which also hands MPI-PRV's
  root-owned archives back).
- A trace that cannot be kept (a full disk) stops the driver with `KEEP-ERROR`, E4 at the end of
  the leg; unset, no driver does anything it did not do before, and set, the tables are the same.
- Not kept, because they record no trace of the tracer: the stress runs, plain and delayed, and
  NINJA's, E2's buffering replays, AMG's single-pin confirmation and MPI-PRV's applications'
  rendezvous replays (the replay library), MUST's runs, MPI-PRV's own (its `output.txt` stays
  under `experiments/mpiprv/work/`), the re-executions of L2 (`stretto.rerun`, a log of the
  shim), E6's and E8b's synthetic programs (written by the generator, not traced) and the runs
  inside the unit tests.

Size: a full rerun (`all`, every step on) records about 26 000 traces, 220 GB before
compression, estimated from the committed tables (records per traced run, every replay and
control the size of its traced run) and from traces of each application. xz at preset 1 makes
them about 5 GB: Nekbone's trace and its 120 replays and controls (its own sample and E8c's)
are 146 GB of it, kept in 2.5 GB (60 times smaller); the scale runs 22 GB in 1 GB, deal.II's
10 600 traces 25 GB in 0.6 GB, everything else under 0.3 GB a campaign. Compression takes about an hour of one
processor over the whole rerun (30 to 80 MB/s), 17 minutes of it in each of Nekbone's two
samples. gzip -6 would keep about 12 GB at 1.6 times the speed; xz -6 makes files at most a
quarter smaller than preset 1 at a tenth of its speed or less.

## Checking that a faster analysis reports the same

A change that only makes the analysis faster or leaner must leave every report as it was.
`experiments/report_diff.py --base <old>/analysis --out <dir> --jobs N @list` analyses each
trace directory of the list with the old code and with this repository's, as a text report,
with `--json` and with `--full-profile --json`, and compares the outputs and exit statuses byte
for byte; `--no-sp` and `--modes` narrow it for large traces, whose text and JSON are enough.
The old code is `git archive <commit> analysis` unpacked next to the copy. The inputs used for
the analysis changes of 22 Oct 2026 (closures in Lamport order and chained over a rank's probes,
vector clocks at joins only, one graph per threshold, profiles as intervals):

- the corpus traces of the last corpus run (`experiments/results/{mbi,mbb}/*/trace`, 503) and
  the idiom traces (`traces/openmpi`, 14) of the copy E8b ran in, mounted read-only, and the
  golden traces (`analysis/tests/golden/openmpi`, 14);
- E8b's application traces (`experiments/results/e8/*/trace`: AMG at 8 ranks, HYPRE 2.10.1 at 4
  and 8, NPB MG at 16 and 32);
- AMG at 16 and 32 processes and HYPRE's ij at 16, traced as `experiments/scale/run.sh` traces
  them, with `--no-sp --modes text,json`;
- 100 of E6's random programs and 100 random runs with many probes per rank, written as trace
  directories by `--synthetic <dir>:100` (`e6_traces` and `random_probe_records` of
  `analysis/tests/test_checker.py`); the probe runs with `--no-sp`, as the single-path
  explorer, which those changes do not touch, takes hours on each of them.

The unit tests cover the same properties on the closures themselves (`closure_orders_agree`).

The change of 29 Oct 2026 (profiles judged at every breakpoint share their closures and graph
searches between thresholds, `feasible.check_profile`) was compared with its parent, 747afe3,
in the experiment image on 16 processors, 14 analyses at a time, every mode: the corpus traces
of the frozen rerun (`experiments/results/{mbi,mbb}/*/trace`, 503), the golden traces (48) and
idioms 1 to 32 traced with both MPI implementations (64), 615 traces; the 84 traces of several
threads of milestone B (CorrBench 38, MPICH's `mt_*` at 16 iterations 7, golden 39); 112
application traces (E8's five; SuperLU_DIST and Quantum ESPRESSO traces of the new-bug screen
and of their verification, 49; the historical cases' traces, Cabana, LAMMPS, libMesh, MFEM,
stempy and HDF5 ph5diff, 58); and `--synthetic <dir>:100` with `--no-sp`. All 3 033
comparisons were equal. The SuperLU_DIST ABglobal trace that prompted it (7 403 records, 6
ranks, 2x3 grid) took 1 582 s before and 24 s after (text report; 1 072 s before alone), 1 164 s
and 41 s with `--full-profile`; NPB MG at 16 and 32 processes 630 and 2 203 s before, 172 and
823 s after (times under that load).

The changes of 1 Dec 2026 (one closure continued over a profile's thresholds,
`horizon.compute_cuts`; graphs the observed run's clocks show acyclic left unbuilt,
`feasible._acyclic_by_clocks`; an alternative's indexes read off the observed matching,
`matching.observed_index`) were compared with main's analysis on focs, CPUs 28-43, 14 analyses
at a time, every mode: the corpus traces of the last corpus run (`experiments/results/{mbi,mbb}/*/trace`,
503), the idiom traces (`traces/{openmpi,mpich}`, 16) and the golden traces (84), with the
single-path explorer, 1 809 comparisons; with `--no-sp`, the E4 traces
(`experiments/results/e4`, all but lu.A.16), AMG's `trace8` and `trace8pin`, the scale traces
of the emulated cluster at 4 and 8 processes (AMG, HYPRE, LU, MG bug and fix) and
`--synthetic <dir>:100`, 693 comparisons; and NPB MG 2.4.1 (bug) and 3.3.1 (fix), class S,
traced with MPICH at 8, 16, 32 and 64 processes, 24 comparisons. All were equal. Timed one
analysis at a time on the same processors (text report, `--no-sp`, median of three, other
lanes loading the host), MG's bug trace took 36, 176 and 958 s before and 4.3, 12.5 and 45 s
after at 16, 32 and 64 processes; peak memory 310 MB before and 667 MB after at 64, the vector
clocks of the observed run at each threshold at which some graph is checked.

The changes of 5 Dec 2026 (the alternatives judged by `--workers N` forked processes,
`report._pool_map`; a rank's lines parsed by one `json.loads` and folded at once,
`trace._parse_all`) were compared with 45402de on a-p13 (CPUs 16-19,56-59, in
stretto-exp:24.04, `STRETTO_COMMIT` fixed for both), every mode, on the 603 corpus, idiom and
golden traces of the gate of 3 Dec: 1 809 comparisons with one worker and 1 809 with four
(`STRETTO_WORKERS=4`), none differing; the scaling traces' text reports are compared in
`experiments/perf` (README.md). A worker count is always given explicitly: the analysis shares
its machine.

## Shared-host protocol on the development host

Jobs that may exceed 20 GiB or use 8 sustained cores run one at a time through
`scripts/heavy.sh <cap> <cmd>`, which takes the machine lock and a MemoryMax scope (never
MemoryHigh: the host has no swap) and pins to the processors outside the benchmark and
operating-system sets. Nothing runs during an announced timed benchmark leg.

## Notes

- The NPB Fortran kernels are traced only when built with the MPICH wrappers: Open MPI's
  Fortran bindings call `PMPI_*` directly. A tree first built against Open MPI must be
  cleaned completely (`make veryclean` also removes `config/make.def`, which then has to be
  rewritten).
- Busy-polling loops (`MPI_Iprobe`, `MPI_Test` until a flag is set) are summarised by the
  tracer; before that, single MPI-BugBench programs produced 3 GB traces.
- Open MPI's `mpirun` merges the ranks' stderr in chunks, so a pin's report line can be split
  by another rank's line, and a replay then counts a pin as not taken that was. Of the deal.II
  replays of ten further traces made with their stderr kept (21 Oct), five had pins counted
  as not taken; all nine of those reports were in the output, cut apart by another rank's
  line. A replay under the tracer (`run_checked`, since 22 Oct) also counts a pin as taken
  when its own trace shows the pinned receive completed from the pinned source
  (`trace_matches`).
- ld.so ignores an `LD_PRELOAD` library it cannot open ("cannot be preloaded ... ignored") and
  the program runs unperturbed, which a stress or replay row would record as a plain run. The
  replay library therefore prints `[stretto-pin] rank 0: loaded (replay library)` at
  `MPI_Init` (the tracer does too when it applies pins or delays), and every driver that
  preloads it checks that the file exists before the run and that the line is in the run's
  output after it (`stretto.confirm.run_pinned`, `experiments/harness.sh`); without the line
  the step stops with a harness error. NINJA's library prints no such line:
  `experiments/ninja/run.py` has to check it by other means.
