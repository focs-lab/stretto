# Multi-node runs

Every result so far ran on one node, in the experiment image (Open MPI 4.1.6, MPICH 4.2.0, gcc 13)
or the MUST image built from it. This file says what runs on several nodes of the cluster must
show, how they are run, and what is still open. The cluster runs Slurm; users log in only to its
login nodes, the compute nodes take no ssh, and the one home directory, shared by every node, has
no backup. The tools are in [`experiments/cluster/`](../experiments/cluster/README.md); a
two-node Slurm emulation on one machine checked them (last section).

## What the runs must show

1. **The predictions do not depend on one node.** A trace from a multi-node run predicts the
   same bug as one from a single node, at the same level (L1, L1+SP, L1+L), and forced replays
   across nodes confirm it by the same criterion (every pin matched, the predicted outcome, the
   control correct). The analysis reads ranks, not hosts; what changes is the schedule: messages
   from another node arrive later, and the observed run is another one.
2. **The buffering threshold B is the transport's.** A finding realisable only below an eager
   limit (LAMMPS's deadlock below 4 bytes; HYPRE 3.2.0's 1 340-byte reply, which must be
   buffered; deal.II 13206 below 40-248 bytes) is judged against the limit of the path its
   messages take: shared memory inside a node, the network between nodes. The runs measure both
   limits (`job.py bimpl`), and every alternative is marked by whether its message crosses nodes
   (the trace's `node` field; `analyses.csv` and `replays.csv`, column `cross_node`).
3. **The comparison holds where testing changes.** Plain runs, random delays (D50) and NINJA
   reveal schedule-dependent bugs at rates that move with latency and placement. The one-node
   table is repeated per configuration across nodes, with the same N and with timeouts
   calibrated on the cluster (RULE.md, Section 2.1), as a block of its own, not an amendment of
   the frozen campaign.

## Subjects

The 11 MPI bugs of the campaign (RULE.md, Section 4) and the 4 thread bugs. "Across nodes" is the
configuration to run, nodes x ranks per node. All run first at the campaign's process counts
spread over 2 nodes by node (every rank's neighbours remote), then larger where the input allows.

| bug | campaign | across nodes | input for more ranks | buffering |
|---|---|---|---|---|
| HYPRE 2.10.1 ParaSails, tag 222 (MPICH) | `ij -solver 8`, np 4, 8 | 2x4; 4x8, 8x8 | `ij -n` grows the grid; more ranks, more neighbours with requests in flight | no |
| HYPRE 3.2.0 `ex5`, two levels (Open MPI) | np 4, 8 | 2x4; 4x8 | `-n` per rank stays 33; the race is per level and neighbour | 1 340 B reply must be buffered: below every default limit |
| PETSc `ex2` on HYPRE 3.2.0 | np 4, 8 | 2x4; 4x8 | `-m -n` (48x48) to 200x200 at 32 ranks | as above |
| NPB MG 2.4.1, wrong-k message (MPICH) | class S, np 16, 32 | 2x8, 4x8; class A at 64, 128 | power-of-two ranks; class A or B keeps every rank busy | no |
| deal.II 9.3.0-rc1 `RemotePointEvaluation` (MPICH) | `mapping_01`, np 4 | 2x2 only | the expected output exists for 4 ranks; more need a new one | no |
| deal.II NBX, issue 8929 (Open MPI) | `nbx_calls 3`, np 4, 8 | 2x4; 4x8 | the driver checks its own answers at any np | no |
| Cabana before PR 835 (Open MPI) | `Test10NoTopo`, np 3, 4 | 2x2 (3 ranks: 2+1) | a unit test; more ranks add nothing | deadlock at L1+SP; no limit |
| stempy 3.3.5 `gatherEvents` (Open MPI) | `256 12 5`, np 4, 8 | 2x4; 4x8 | every rank but 0 is a worker; scan positions (first argument) to 1 024 at 32 ranks | no |
| MFEM 3.3.2 group rows (Open MPI) | two-mesh driver, np 4, 8 | 2x4; 4x8 | the meshes' sizes `nx1 ny1 nx2 ny2` (16 16 30 7) grow with the ranks | the truncation abort is a symptom |
| LAMMPS before March 2017 (Open MPI) | `in.displace`, np 4, 8; eager 0 | 2x4; 4x8 | `in.displace`'s box | deadlock below 4 B: never at a default limit; the eager-0 row needs the network's interface (below) |
| SuperLU_DIST 9.3.1 3D solve (both) | 4 matrices, np 3 (1x3x1), 6 (2x3x1) | 3x1, 2x3 | grids `-r -c -d` up to 2x3x2; the matrices are small | no |
| Quantum ESPRESSO `elph_prt` (MPICH) | Ni LSDA, `-nk 3`, np 3 | 3x1 (one pool per node) | `-nk 3`, 2 ranks per pool: 3x2 | no |
| Uintah + hypre, concurrent collectives (threads) | `sus -nthreads 2, 4`, 4 ranks | 2x2 | patches per rank | no |
| SLATE CALU tags, `getrf` (threads) | 4 ranks x 4 threads, 2x2 and 4x1 grids | 2x2 | p x q grids up to 4x4 | no |
| DLA-Future `matrix::copy` tags (threads) | 2-6 ranks | 2x1, 2x2 | grid rows P > 1; both tiles between the same two ranks | no |
| PaRSEC reshapes, two virtual processes (threads) | 1, 4 ranks, synthetic two-socket topology | 2x1, 2x2 | a real two-socket node gives the two virtual processes (`runtime_vpmap hwloc`) | no |

PaRSEC's racing messages stay inside a rank (`MPI_COMM_SELF`): it gains nothing from the network
and runs to check that a real two-socket node reproduces what the synthetic topology did. The
MPICH subjects need a launch that starts the image's MPICH across nodes (below).

## What changes across nodes

- **Transport.** Inside a node Open MPI uses `vader` (shared memory), MPICH its ch4 shared-memory
  module. Between nodes Open MPI uses `ob1` with `btl tcp` on Ethernet, or `pml ucx` once UCX
  finds an InfiniBand or RoCE device; the image's MPICH (ch4:ucx) uses UCX's choice of transport.
- **Eager limits, hence B.** Open MPI 4.1.6, measured (`b_impl.py`): 4 040 bytes on one node
  (vader; 256 bytes inline on `MPI_Send`/`MPI_Isend` whatever the limit), 65 480 bytes between
  two nodes over TCP (`btl_tcp_eager_limit` 65 536 less its header), 8 bytes with the TCP limit
  forced to 64. MPICH: 650 633 bytes on one node (`b_impl_mpich.csv`), more than 1 MiB between
  two nodes over UCX's TCP transport (the emulation). Under `pml ucx` the
  `btl_*_eager_limit` parameters do nothing: UCX's `UCX_RNDV_THRESH` decides, and forcing the
  limit down needs `--mca pml ob1 --mca btl self,tcp` or `UCX_RNDV_THRESH`. The campaign's LAMMPS
  eager-0 configuration (`subjects.py` EAGER0) names the loopback interface, which carries
  nothing between nodes: `job.py protocol` sets it to the job's interface (`NET`) before
  `run.py` runs, without editing the frozen file.
- **Timing.** Latency between nodes is microseconds instead of hundreds of nanoseconds, and a
  rank's neighbours are remote in a by-node placement: the observed matchings change, and so do
  the rates of plain and delayed runs. The tracer records no time, the replay library's gates
  measure only local intervals, and no part of the analysis compares two nodes' clocks.
- **Placement.** The campaign binds every rank to its own hardware thread of one node
  (`run.py launcher_env`). Across nodes the job places ranks by node (rank r on node r mod n) or
  by slot (PPN ranks per node in turn; `run.py` under `job.py protocol`), binds each to its own
  core, and records which (`map` column).

## How the runs are made

- **Launch: through Slurm only.** Two launchers, a parameter of the job (`LAUNCHER`):
  `srun --mpi=pmix|pmi2` for every rank (`srun-mpirun`, which takes the harness's Open MPI
  `mpirun` lines, so that `stretto.confirm`, `b_impl.py` and `run.py` launch unchanged), or the
  MPI's own `mpirun` inside the allocation, which starts its daemons with `srun`. With the image
  (`RUNTIME=apptainer`) only `srun` can work: an `mpirun` inside the image has no `srun` to start
  daemons with and may not ssh, so each rank is `srun ... apptainer exec <sif> env <vars> program`,
  and the harness (Python 3.10+, standard library only) runs outside the image. Natively
  (`RUNTIME=native`, `modules.sh`) both work. The ranks' variables (`LD_PRELOAD` of the tracer,
  pins) are set by `env` in front of the program, never in `srun`'s own environment.
- **Files.** The repository, the builds and the job's output are on the shared home, at the same
  path on every node. Traces of the job's own traced runs go to a node-local directory (`LOCAL`)
  and are collected after the run (one copy step per node; trace files are `rank-<r>.jsonl`,
  unique by world rank, so the nodes' parts never collide; the tracer creates the directory with
  its parents on every node). The harness's own temporary files (pin files of long horizons,
  replay traces, `run.py`'s run and trace directories, `b_impl.py`'s program) must be visible
  on every node: the steps run with `TMPDIR` on the shared home and Open MPI's session directory
  node-local (`orte_tmpdir_base=/tmp`, it holds sockets).
- **Replays.** A pin names the sender by world rank and the operation by communicator, tag and
  call-site offset in its object, none of which depends on the node; a pin file reaches the
  ranks that cannot read it from one that can. Replays and controls run on the same nodes in the
  same placement as the traced run (`job.py replay`, `job.py protocol-replays`).
- **Rows.** Every row has the campaign's columns (`host` from `MACHINE`, `commit`, ...) and the
  job's (`nodes, ppn, map, scheduler, job`); `job.json` has the node names, launcher, runtime,
  versions of both MPIs, srun and Python, and the image's path and sha256.

## Tools

| tool | across nodes | expected difference from one node |
|---|---|---|
| Stretto (trace, analysis, replay) | as on one node; traces collected from the nodes | other observed runs, the same predicted bug; B judged per path |
| MUST 1.11.2 | `mustrun --must:mpiexec <launcher>`; its tool processes need task slots beside the ranks: `job.py` maps the ranks and MUST's tool processes together in blocks over the nodes (`plan.must_procs`), and the submission asks for their slots | `run.py must_layout` still decides the layout by the 36 run threads of one node, so a configuration takes the layout it took on a-p13 (distributed at fan-in 4, centralised at 32 ranks); `mustrun` under `srun-mpirun` is untried |
| NINJA (random, system, app) | preloaded on every rank; the learning run's files are in the run's directory, on the shared home | its noise adds to a larger latency: rates may rise or fall |
| random delays (D50) | unchanged | the same |

## The SoC cluster

Probed 28 Nov 2026 (`experiments/cluster/probe.sh`, jobs 1216684 on xcnf0 and 1216685 on xcni0,
one node each), with the limits read from `sinfo` and `sacctmgr` on a login node and from SoC's
guides (dochub.comp.nus.edu.sg, cf/guides/compute-cluster/): slurm-info (last modified
2025/07/12: partitions, priorities, MAXJOBS), slurm-quick (2026/07/29: batch jobs preferred, idle
allocations count against fairshare), hardware (2026/11/24) and access (2026/07/21: nothing heavy
on the login nodes). The usage policy (compute-cluster/policy) governs how the cluster may be
used; jobs here are plain batch jobs submitted by hand.

| question | answer | what follows |
|---|---|---|
| Apptainer or Singularity on the compute nodes? | neither (nor Docker, Podman, Charliecloud, Enroot); no `module` command, `MODULEPATH` empty | `RUNTIME=native`, `MODULES` empty; `sif.sh`'s image does not run here |
| Slurm's MPI plugins, its PMIx | Slurm 26.05.2; `srun --mpi=list`: none, pmi2, pmix (pmix_v5), cray_shasta; `NamespaceType=job_container/tmpfs` (a private `/tmp` per job, from `/temp`) | `srun --mpi=pmix` starts neither library (table below): `LAUNCHER=mpirun` |
| MPI on the nodes | the system's Open MPI 4.1.6 (Ubuntu 4.1.6-7ubuntu2, the image's version), with `plm slurm`, `ess slurm`, `pmix ext3x` on PMIx 5.0.1, `btl tcp, vader, self, ofi, openib`, UCX 1.16 runtime; no MPICH | Open MPI: the system's; MPICH: the image's own packages (Ubuntu 4.2.0-5build3, ch4:ucx, PMIx client only), unpacked without root by `experiments/cluster/mpich.sh` from the image's snapshot, on the system's UCX and PMIx (the image's versions) |
| compilers, Python | gcc/g++/gfortran 13.3.0, clang 18.1.3, CMake 3.28.3, Python 3.12.3, git 2.43: the image's versions; no Spack | the system toolchain, as in the image |
| OS | Ubuntu 24.04 (24.04.5 on xcnf, 24.04.4 on xcni), kernel 6.8.0, glibc 2.39; `ptrace_scope` 2, ASLR on | the image's distribution |
| interconnect | Ethernet only: two 10 GbE ports up per node (192.168.48.0/21 and 192.168.56.0/21, both on both families), MTU 1500; no InfiniBand, RoCE or Omni-Path device | Open MPI `pml ob1`, `btl tcp`; MPICH over TCP; `NET` one of the two subnets, the same on every node of a job |
| nodes | `normal` (3 h, default 15 min), `long` (3 days, default 5 h); families xcnc/xcnd (24 threads, 2x6x2, 63 GB, 1 GbE), xcne (80, 2x20x2), xcnf (AMD EPYC 7763, 128 threads, 1x64x2, one NUMA node, 1 TB), xcni (2x AMD EPYC 9355, 128 threads, 2x32x2, two NUMA nodes, 256 GB), xcnh (512); a family is chosen with `-C` | one family per job (`-C xcnf` or `-C xcni`), never a node list; xcni has the two sockets PaRSEC's virtual processes need |
| jobs per user | QOS `normal`: 256 CPUs (hardware threads) per user over all running jobs; 16 running, 32 submitted | `--exclusive` is refused ("Exclusive node access is not permited", 28 Nov 2026); all 128 threads of 2 nodes, `--ntasks-per-node 128` with an explicit `--mem`, are the whole QOS, so no other job shares their processors; not 4 nodes: 4-node jobs take at most 64 threads per node and share the nodes; one job at a time at that size |
| node-local scratch | `/tmp` (`TMPDIR=/tmp`), XFS on NVMe, 3.2 TB free on both families; wiped from time to time | `LOCAL=/tmp/...`, copied off within the job |
| the shared home | NFS (`cfs`), 24 TB free of 192 TB; no `quota` command, no backup | builds and traces fit; results leave by git |

**Which launch starts a two-node program** (`experiments/cluster/launch-matrix.sbatch`, 4 ranks
by node on xcni0 and xcni1, an `MPI_Allreduce`; jobs 1216780, 1216833, 1216871 on 28 Nov 2026):

| launch | Open MPI 4.1.6 | MPICH 4.2.0 |
|---|---|---|
| `srun --mpi=pmix` | segfault in `MPI_Init`: `PMIX_ERR_FILE_OPEN_FAILURE` in `pmix_shmem.c` | the same |
| `srun --mpi=pmix`, `PMIX_MCA_gds=hash` | `MPI_Init` fails: the ORTE session directory cannot be made | hangs: Slurm's server refuses the client's request for rank -1 (`pmixp_dmdx.c: ... asked for -1`) |
| `srun --mpi=pmix`, `SLURM_PMIX_TMPDIR` on the shared home (with or without the hash store and direct connections) | `task launch failed` | the same |
| `srun --mpi=pmi2` | `MPI_Init` fails (no PMI-2 client in Ubuntu's build) | every rank a singleton (PMIx client only) |
| hydra `mpiexec -launcher slurm` | | every rank a singleton (hydra serves PMI-1/2, the package's MPICH speaks PMIx only) |
| Open MPI's `mpirun`, no network setting | hangs (no output): the daemons try both subnets | hangs after `pmix_server_fence ... Not found` |
| Open MPI's `mpirun`, TCP on 192.168.48.0/21 | **works** | hangs |
| the same, MPICH's UCX on that subnet's interface (`UCX_NET_DEVICES`, optionally `UCX_TLS=tcp,self,sm`) | | **works** |
| Open MPI's `mpirun` on one node | | works |

So both libraries start across nodes as in the image: Open MPI's `mpirun` inside the allocation,
its daemons started with `srun`, with Open MPI's TCP traffic on one subnet and UCX on that
subnet's interface. `slurm.sbatch` sets `NET=192.168.48.0/21`, and `job.py setup` resolves it to
the node's interface for UCX (the same name on every node of one family: `enp225s0f0np0` on
xcni, `enp131s0f0` on xcnf). Direct launch with `srun` stays open: the private `/tmp` of
`job_container/tmpfs` hides the PMIx server's files from its clients, and only the cluster's
administrators can move them; nothing here needs it.

**Build and idioms** (job 1216902, `RUNTIME=native LAUNCHER=mpirun`, 2 nodes, 3 runs each): the
tracer, replay library and idioms build against both libraries inside the job; idioms 01, 04
and 05 at 3 ranks by node (ranks 0 and 2 on xcni0, rank 1 on xcni1, as every init record says)
report what they report on one node and in the emulation. Idiom 04's deadlock is confirmed by
every replay under both libraries, each control finishing; idiom 05's truncation by every
replay under Open MPI, and under MPICH not confirmed for the reason known from one node (exit
status 14, not read as `MPI_ERR_TRUNCATE`). The alternatives of the three idioms take their
message from rank 2, on rank 0's node: none crosses nodes.

## Runs

Step 3, correctness on two nodes, at commit ca5b216 (`RUNTIME=native LAUNCHER=mpirun`, xcni,
shared nodes, no timing claims). Each job's CSVs are kept in `experiments/results/cluster/<job>/`
(`experiments/cluster/keep.sh <job>`); traces and outputs stay in `build/cluster/<job>/`.

| job | what | layout | state |
|---|---|---|---|
| 1218019 | `bimpl`: eager limits of both libraries across the nodes and on one | 2x2 | done, kept |
| 1218020 | idioms 01, 04, 05 (5 runs each, both libraries); NPB MG np16 through the campaign's `run.py` and `replays.py` | 2x8 | done, kept |
| 1218021 | NPB MG np32 | 2x16 | done, kept; its replays did not run (amendment 40) |
| 1218022 | HYPRE 2.10.1 `ij` np8 (MPICH), HYPRE 3.2.0 `ex5` two levels np8 (Open MPI) | 2x4 | done, kept |

**NPB MG 2.4.1, 16 ranks, 8 per node** (job 1218020, 5 runs per tool and version):

| | bug (2.4.1) | fix (3.3.1) |
|---|---|---|
| plain runs with a wrong residual | 0 of 5 | 0 of 5 |
| D50 runs with a wrong residual | 0 of 5 | 0 of 5 |
| traced runs that predict the bug | 5 of 5 (160 alternatives each, all 1f at L1; 21 792 records) | 0 of 5 |
| replays (10 of 40 sampled distinct alternatives) | 6 confirmed (another residual, every pin matched, control correct), 4 not confirmed (the residual unchanged) | |

The ten replayed alternatives pin receives of ranks 4 and 5 (on the first node) to senders 12
and 13 (on the second): every one crosses nodes. The rate of confirmed replays (6 of 10) is
that of the emulation (4 of 6) and of one node (384 of 480). The idioms give the verdicts of job
1216902 above, now at a clean commit.

**What follows, as one submission.** From a login node, in the checkout on the branch
`cluster-runs`:

```bash
git pull -q --ff-only && experiments/cluster/submit-scale.sh
```

`submit-scale.sh` submits plain batch jobs, chained by dependencies, and returns; nothing of it
stays on the login node. `DRY=1` prints the `sbatch` commands instead.

| job | partition, nodes | what |
|---|---|---|
| build | normal, 1 xcni, 4 tasks of 8 CPUs, 1.5 h | `scalebuild`: the tracer and replay library at the checkout's commit, HYPRE 2.10.1, AMG (`third_party/fetch.sh amg`), NPB LU class A (`third_party/fetch.sh npb` with `mpich.sh`'s wrappers), NPB MG 2.4.1 and 3.3.1 class A at 16 to 256 ranks |
| runs, per application | long, all 128 threads of 2 xcni nodes, 200 GB each, 4 h | `scaleruns`: 5 plain and 5 traced runs at 16, 32, 64, 128 and 256 ranks, np / 2 consecutive ranks per node, timed; the first traced run that every rank traced kept (a run that failed while MPI started is not; a failed copy of the traces off the nodes is tried twice more) |
| analyse, per application | long, 1 xcnf node (1 TB), memory by application (AMG 500 GB, LU 160 GB, the others 32 GB; ANALYSE_MEM overrides), 1 day | `scaleanalyse`: each trace analysed in one process under `/usr/bin/time` (`--no-sp`, E11's measure), a sample of 10 alternatives drawn (`replay_sample.py --plan-only`) |
| replays, per application | long, 2 xcni nodes, 12 h | `scalereplays`: the sample replayed with its horizon's pins and a control (`replay_sample.py --from-csv`), each run limited to ten times the plain runs' median, at least 120 s |
| step 3 on four nodes | 4x8 NPB MG np32 (normal, 2.5 h); 4x2 HYPRE 2.10.1 and 3.2.0 np8 (long, 8 h) | the campaign's protocol, as job 1218020 |
| collect | normal, 1 CPU, 30 min, after all others | `experiments/cluster/collect.sh`: `keep.sh` for every job, step 3's 1218019, 1218021 and 1218022 too, one commit, a push to `cluster-runs` |

The applications are E11's (HYPRE 2.10.1's ParaSails in `ij`, MPICH; AMG with 16^3 points per
process and one OpenMP thread per rank, Open MPI; NPB LU class A, MPICH) and NPB MG's documented
bug with its fix (2.4.1 and 3.3.1, class A, MPICH): 5 applications, 18 jobs and the collect
job, within the QOS's 32 submitted. `--exclusive` is refused, but all the threads of two xcni
nodes are the QOS's 256 CPUs, so no other job gets a processor on those nodes; the switch
between them is shared with the cluster. The runs and replay jobs run one at a time. Up to 128 ranks each rank has a core of its own (64 per node), and
the times are timing claims; at 256 ranks two ranks share a core (bound to hardware threads), and
those rows measure the trace and the analysis only, as E11's oversubscribed rows. The analysis
runs on another node than the runs, since one process analyses a trace: at 64 ranks LU took
499 s and 23.7 GB, AMG 365 s and 9.6 GB (E11), and both grow faster than the trace.

Results land per job in `build/cluster/<job>/`: `<app>-np<N>/runs.csv` (every run's time and
outcome), `scale.csv` (E11's columns, with the runs job, the analysis job and node), and
`samples/<app>-np<N>.csv` (replay_sample.py's rows); `collect.sh` copies them to
`experiments/results/cluster/<job>/`. The two-node emulation runs the same chain at 4 and 8 ranks
on class S (`experiments/cluster/emulate/run.sh test scale`).

**The series' results** (jobs 1218791 to 1218809, 28 and 29 Nov 2026, commit 4eda63f; every job
ended with status 0, which hides the gaps below): `docs/results.md`, E11b, from
`experiments/tables.py`.

- Every sampled replay (109) matched its pins and finished, and so did its control; NPB MG's
  bug was predicted by every traced run at 16 to 64 ranks and on four nodes, where 1 of 5 plain
  runs showed it and 9 of 10 replays confirmed it.
- 13 of 245 runs died as MPI started, all at 128 or 256 ranks: MPICH's UCX timed out connections
  between the nodes (status 15), Open MPI's TCP connections were reset (`MPI_ERR_OTHER`). The
  series kept each application's first traced run, so AMG at 128 ranks kept one of those and NPB
  MG 2.4.1 at 256 kept none, and a failed copy of AMG's traces off the nodes at 256 ranks ended
  its traced runs. `scaleruns` now keeps the first run that every rank traced and tries a copy
  again.
- NPB MG 2.4.1's analysis grows with its alternatives times its trace (each receive is a
  nonblocking `MPI_ANY_SOURCE`, judged by the generic check at every threshold): 179 s at 16
  ranks, 1 297 s at 32, 12 470 s at 64, over the 6 h limit at 128. Commit 01be866 cuts it 2 to
  2.5-fold with the same reports; it stays quadratic.
- Eager limits between the nodes (job 1218019, `b_impl.py`): Open MPI 65 480 bytes, as in the
  emulation; MPICH (UCX) buffered every exchange up to 1 MiB on every path, and 650 633 bytes on
  one node.
- Not measured: AMG at 128 and 256 ranks, NPB MG 2.4.1 at 128 and 256, one of HYPRE's replays at
  256 (the forced run died as MPI started).

## The protocol across nodes

The question is whether the cluster's cells match the campaign's on a-p13, cell by cell: the
same configurations, judges and outcome categories (RULE.md, Sections 3 and 4), N = 40 runs per
tool and version, T calibrated by Section 2.1's rule on the cluster's own nodes, the replays of
Section 6. `experiments/cluster/submit-protocol.sh`, run once from a login node, submits the
chain as plain batch jobs:

| job | partition, shape | what |
|---|---|---|
| tools | normal, 1 xcni, 4 tasks of 8 CPUs, 1 h | the tracer and replay library for both libraries at the submitted commit (`modules.sh`) |
| build-<subject> | long, 1 xcni, 16 CPUs, 64 GB, 8 h | only for a subject some program of which is missing: the campaign's own fetch and build steps (`build_subjects.sh`), MPICH from `mpich.sh` |
| <subject>-np<N>[-<mpi>] | long, xcni, nodes x ranks per node = N, 4 GB per rank | every configuration of that count and library, supplementary rows too: `calibrate` (10 runs of the fixed version per tool setting, `calibrate.py derive`), `subjects` (40 runs per tool and version at that T, then every distinct alternative's replay and control, replays.py's sample of 40 where there are more) |
| collect | normal, 1 CPU, after all others | `collect.sh`, one commit, a push to `cluster-runs` |

- **Tools.** By default plain runs, random delays (D50) and Stretto's traced runs and replays:
  the ones that need no build of their own. NINJA's and MUST's columns are a series of their own
  (below, "NINJA and MUST without the image").
- **Placement.** `run.py` maps by hardware thread, which fills the first node's slots before the
  next: a program of fewer ranks than the job's slots would not leave the first node. `job.py
  protocol` maps instead in blocks of ceil(N / nodes) consecutive ranks per node, each rank still
  on a hardware thread of its own, and refuses a run that would leave a node without ranks or
  oversubscribe one; the submission asks for N = nodes x ranks per node, on 2 nodes where 2
  divides N, else on 3 (N = 3: one rank per node).
- **Timeouts.** The `calibrate` step runs the campaign's calibration on the job's nodes (at most
  1 800 s a run, none after 3 that reached it: amendments 5 and 34); every counted run, and every
  replay at the traced runs' T, reads its T from the job's `timeouts.csv`, and a setting that
  cannot run gets the rows that say so.
- **Code.** The jobs run from a worktree pinned at the submitted commit,
  `build/cluster/src/<commit>`, which shares the checkout's subject builds and job directories:
  a `git pull` while jobs are pending does not change their code. `setup` checks that the code is
  that commit and records it in `job.json` (`pinned`, `checkout`). Builds made from the worktree
  go to their real paths under `third_party/apps`, so they outlive it.

**Which subjects build without the image.** The cluster's gcc, gfortran and CMake are the
image's versions, Open MPI is the system's and MPICH `mpich.sh`'s; every driver downloads what
else it needs (CMake 3.28.3, p4est, Kokkos, googletest, METIS, HYPRE, f2cblaslapack, cereal,
BigMPI) and checks its sha256, and the compute nodes reach GitHub (job 1218791).

| subject | MPI | natively | series |
|---|---|---|---|
| NPB MG, HYPRE 2.10.1, HYPRE 3.2.0 | MPICH, MPICH, Open MPI | built (ca5b216, jobs 1218020 to 1218022) | |
| stempy, MFEM 3.3.2, LAMMPS, Cabana | Open MPI | self-contained builds | first series |
| SuperLU_DIST | both | internal BLAS; MPICH's wrappers from `MPICH_BIN` (89802b8) | first series |
| deal.II NBX (8929), PETSc on HYPRE 3.2.0 | Open MPI | self-contained, long builds (deal.II, PETSc with its downloads) | second series |
| deal.II 9.3.0 `RemotePointEvaluation` | MPICH | `MPICH_BIN`; the judge runs deal.II's `normalize.pl` (perl) | second series |
| Quantum ESPRESSO `elph_prt` | MPICH | `MPICH_BIN`; needs the reference BLAS and LAPACK (`libblas.so.3`, `liblapack.so.3`, Ubuntu's libblas3 and liblapack3 3.12.0 in the image), which the probe did not look for | once a node is seen to have them, or with `BLAS_LIBRARIES`/`LAPACK_LIBRARIES` naming copies and their directory on the runtime path |

None of the twelve needs the image to build; NINJA and MUST are built natively too (below).

**In the emulation** (`experiments/cluster/emulate/test.sh protocol`, 29 Nov 2026, from a clone,
the chain pinned at its commit; HYPRE 2.10.1 and 3.2.0 at 4 ranks, SuperLU_DIST's blk12x6 under
MPICH at 3, 2 runs per tool and version, 3 calibration runs, 4 replays): every job ended; the
subjects built from the pinned worktree into the shared `third_party/apps` (SuperLU_DIST's MPICH
build with `MPICH_BIN`'s wrappers); the calibration gave T = 30 s for plain and traced runs and
64 s (HYPRE 2.10.1), 82 s and 128 s for D50; HYPRE's ranks ran 2 + 2 and SuperLU_DIST's 2 + 1 on
the two nodes, as the traces' init records say; both traced runs of each bug predicted it, no
fixed version's did; every replay (3, 3, 4) was confirmed with its control correct; SuperLU's
two D50 runs of the bug hung past T (the symptom); `collect.sh` kept every job, `job.json` with
`pinned` and `checkout`.

**The first series.** The subjects already built and those whose builds are self-contained:
NPB MG, HYPRE 2.10.1 and 3.2.0, stempy, MFEM 3.3.2, LAMMPS, Cabana and SuperLU_DIST, 18 jobs of
3 to 32 ranks (133 in all), and 5 build jobs; deal.II (both bugs), PETSc and, with BLAS, Quantum
ESPRESSO follow as a second. Cabana's two jobs ran out of their 8 h (1228897, 1228898): each
traced run's analysis takes 4 to 14 min, 80 of them a configuration, one after another; their
limits now add the analyses (`traced_hours`: 24 h at 3 ranks, 40 h at 4), and they are submitted
again with `SUBJECTS=cabana`. The partial rows of the first two stay in E12b as smaller samples.
From a login node, in the checkout on `cluster-runs`:

```bash
git pull -q --ff-only && DRY=1 experiments/cluster/submit-protocol.sh     # the sbatch lines only
experiments/cluster/submit-protocol.sh
```

## NINJA and MUST without the image

The cluster has no container runtime, and NINJA's library and MUST 1.11.2 were built only inside
the experiment image. `job.sh buildtools` builds both natively, in a job of its own (long, 1 xcni,
16 CPUs, 64 GB, 8 h), as the image builds them:

- **NINJA.** `experiments/ninja/build.sh` itself, at the same commit (v1.0.2) with every repair
  and the campaign's `libninja-fixed-all.so`, against the system's Open MPI and `mpich.sh`'s MPICH
  (`OPENMPI_BIN`, `MPICH_BIN`), into the pinned worktree's `third_party/ninja/<mpi>/`, where
  `run.py` loads it.
- **MUST.** `experiments/cluster/must.sh` runs the image's `configure-must.sh` unchanged (clang 18,
  Release, TypeART, ThreadSanitizer support, Fortran, the prebuilt layouts) against the same two
  libraries, into `MUST_PREFIX/<mpi>` (default `$HOME/opt/must-1.11.2`), which `job.py` gives
  `run.py` (`STRETTO_MUST_ROOT`, the image's `/opt/must` otherwise). The nodes' clang 18.1.3, LLVM
  18 with its CMake files, CMake 3.28.3 and libxml2 2.9.14 are the image's versions; the script
  checks for them first and names what is missing. The nodes have no elfutils headers: those of
  the image (libdw-dev, libelf-dev 0.190-1.1ubuntu0.1) are unpacked without root from the image's
  Ubuntu snapshot, checked by SHA256, as `mpich.sh` does for MPICH, and so are the development
  files LLVM's CMake files ask for (zstd, libffi, ncurses, zlib) where a node lacks them: a node
  with `llvm-18-dev` need not have `libzstd-dev`, which the image gets with elfutils'. MUST's stack traces read the
  call sites' files and lines through libdw, and `run.py` judges a report by them, so the build
  stops if CMake did not find libdw. ThreadSanitizer's runtime (libclang-rt-18-dev) serves only
  MUST's ThreadSanitizer mode, which no application cell uses; the script reports its absence.

Each configuration's job then runs, before its calibration, NINJA's learning run of each version
(the application-centric mode starts from its files) and MUST's warm-up (its layout), each at the
calibration's cap (`job.py protocol-prereq`, as `schedule.py` orders them on one machine); then the
calibration and 40 runs per setting and version, NINJA's no-noise check 10 times (RULE.md 2.4).
MUST's tool processes run beside the ranks in the same blocks over the nodes. On a-p13 these
columns took 0.2 to 3.6 h per configuration; each job's limit is the configuration's estimate plus
2 h (4 h for HYPRE 2.10.1, whose appendix row `ninja:random-1.2s` takes minutes a run). From a
login node, in the checkout on `cluster-runs`:

```bash
TOOLS="ninja:random ninja:system ninja:app ninja:nonoise must:1.11.2" DRY=1 experiments/cluster/submit-protocol.sh
TOOLS="ninja:random ninja:system ninja:app ninja:nonoise must:1.11.2" experiments/cluster/submit-protocol.sh
```

The jobs are named `stretto-pt-*` and run no replays (no traced runs); the subjects' builds of the
first series are reused. Without `TOOLS` the submission is the first series' as before (its DRY
output unchanged, 30 Nov 2026).

**Tested** (30 Nov 2026, on a-p13, in containers of the emulation's image, whose nodes have the
cluster's compilers and no elfutils headers; the two-node emulation itself needs a cgroup tree
that a-p13's container host does not give, so `test.sh tools` runs where `run.sh` does):

- `ninja/build.sh` with `mpich.sh`-style wrappers built every library for both MPIs.
- `must.sh` unpacked elfutils' and zstd's development packages from the snapshot (the node's
  `llvm-18-dev` came without `libzstd-dev`, which LLVM's CMake files ask for), and built and
  installed MUST for both MPIs with libdw, 7 prebuilt layouts each, as many as the image has.
  - In a fresh build tree the parallel `install-prebuilds` failed for every layout, twice. Run
    again from a clean prebuild directory, it passed; `must.sh` does that, one layout at a time,
    and checks the count.
  - A two-rank type mismatch's report names `exchange` at `mm.c:5` and `main` at `mm.c:7`.
- On one node, outside Slurm (`job.py setup --hosts`), HYPRE 2.10.1 at 4 ranks:
  - `protocol-prereq` ran both versions' learning runs and MUST's warm-up;
  - `protocol-calibrate` derived T for the four NINJA settings and MUST;
  - one run of each setting and version finished.
  - MUST took the campaign's layout (distributed, fan-in 4) and wrote the warnings of every
    campaign run of that cell on a-p13, by call and count, in 6.7 s against 6.9 s there.
- Not tested here: the chain under Slurm across two nodes, the slots MUST's tool processes take
  there (`job.py`'s unit test covers the mapping), and `srun-mpirun` with `mustrun`.

## The series of 5 Dec 2026

A systems audit of 5 Dec 2026 asked for four series, approved the same day to load the cluster
with every series the paper needs. They are declared additions: none changes a campaign cell or
rule, and their rows are kept apart from the campaign's (E11b, E12b). Every job is a plain batch
job of at most 4 nodes, chained by dependencies, from a worktree pinned at the submitted commit
(`pin.sh`; every row names that clean commit), and no job asks for more than the QOS's 256
CPUs.

| series | script | jobs | what it answers |
|---|---|---|---|
| S1 tracer microcost | `submit-overhead.sh` (`SERIES=s1`) | build; 1 job on 64 threads of each of 2 xcni nodes | the tracer's cost per MPI call, by message size, inside a node and across nodes, and with many pairs and a collective at 64 and 128 ranks: OSU 7.5.3 (release tarball, sha256 checked) `osu_latency`, `osu_bw`, `osu_mbw_mr`, `osu_allreduce`, plain and traced, 10 repetitions, interleaved |
| S2 overhead at scale | `submit-overhead.sh` (`SERIES=s2`) | build; 1 job per application, 4 xcni nodes x 32 threads | the slowdown of whole runs and of the programs' own timed sections, and the trace's MB per rank per second: NPB LU, MG, CG class C at 16 to 128 ranks (strong scaling) and class D at 128; HYPRE 2.10.1 `ij` (BoomerAMG-PCG, 40^3 points a rank) and AMG (48^3 a rank), weak scaling; 5 plain and 5 traced runs each, interleaved; no trace kept (each measured on its nodes and removed) |
| S3 analysis at scale, one commit | `submit-scale.sh` (`STEP3=0 EARLIER= CLEAN=1`) | a build where needed; one runs job (every application in turn, 2 xcni nodes x 64 threads), two analyse jobs (AMG's; the others'), one replays job | the appendix scale table (E11b) again at one commit, so that no row comes from another: the traces of LU.A, NPB MG 2.4.1 and 3.3.1 class A, AMG and HYPRE 2.10.1 at 16 to 256 ranks, each analysed in one process on one xcnf node (1 TB, the most memory the probe found; xcnh's was not recorded), AMG's limit raised to 24 h an analysis; each trace removed once its analysis or its replays no longer need it |
| S4 prediction at scale | `submit-protocol.sh` (`SCALED=1`, one count at a time) | per configuration, 4 xcni nodes x N / 4 | whether the campaign's comparison holds at 64, 128 and 256 ranks: its protocol unchanged (N = 40 on the bug and 40 on the fix per tool, T calibrated on the nodes, the replays of Section 6), every tool (Stretto traced, plain, D50, NINJA random with its no-noise check, MUST 1.11.2), on the subjects whose inputs grow with the ranks (`scaled.py`) |

**S1's and S2's shape.** Since 5 Dec each job asks for 128 CPUs (S1 2 x 64 threads, S2 4 x 32),
within `MAX_CPUS` (224, below), so that one runs beside S3's and S4's jobs. A job may not take
whole nodes, so its nodes are shared with other users' jobs; `cpusets.csv` records the processors
each node gave the job and how many whole cores they make. S2's ranks are in blocks of np / 4 a
node, a core each up to 16 a node (`OV_CORES`), a hardware thread each beyond. Both stop at 128
ranks: 256 would need two ranks a thread, and a cost per call measured so means nothing (the
tracer's measurements of 5 Dec, `experiments/perf/README.md`, found the same on 8 CPUs). Plain and
traced runs alternate, so that drift on shared nodes spreads over both. The pinned commit must
contain the tracer's mapped writer (13e09a6); the cost before it is the a-p13 measurement.

**S4's configurations** (`scaled.py`; `python3 experiments/cluster/scaled.py` lists them): each
keeps its subject's campaign density at 8 ranks. HYPRE 2.10.1 `ij` on a 3D process grid with 5^3
points a rank; HYPRE 3.2.0 `ex5` (two levels) with an n x n grid of 136 rows a rank; PETSc `ex2`
with 288 rows a rank; NPB MG 2.4.1 / 3.3.1 at classes A and B, each judged by its class's
verification norm; SuperLU_DIST on `blk48x64` (the campaign's generator, `blkdiag.py 48 64`, 64
independent 48 x 48 operators, 147 456 rows, sha256 checked) on an R x C x 1 grid, Open MPI;
stempy with 32 scan positions a rank; MFEM 3.3.2 with both meshes' sides times sqrt(N / 8).
Configurations are named `s64`, `A-s64`, `blk48x64-s64-openmpi`, so no campaign cell's name is
reused. What changes from the campaign's runs:

- Each job holds 4 nodes, N / 4 hardware threads each at 64 and 128 ranks (68 and 132 CPUs with
  a slot for MUST's one tool process). At 256 ranks a job may not ask for 256 CPUs (below): it
  holds 4 x 32 threads and places two ranks on each (`STRETTO_RANKS_PER_CPU`, each row's
  `ranks_per_cpu` 2), with 6 GB a thread, so that a rank keeps its 3 GB; MUST's tool process then
  takes one more place on a node (`MUST_OVERLOAD`, `job.py protocol_map`), and only MUST's.
- The traced runs' analyses run after the counted runs, all of them in parallel on the job's
  nodes (`job.py protocol-analyses`), each within the campaign's 3 600 s: one analysis at a time
  would leave the job's other threads idle for hours (NPB MG's analysis took 1.6 h at 256 ranks,
  class A, at commit 7069be4). The replays follow, as in the campaign.
- MUST takes the centralised layout at every count, as `run.py` decides beyond 36 threads.
- NINJA's appendix rows (system, application, HYPRE's 1.2 s) are left out.

**Submission order.** The QOS lets 256 CPUs run at once and 32 jobs be submitted; Slurm holds
what does not fit as pending, so nothing is oversubscribed, but a series must wait for room in
the 32. Another lane of the same user holds 20 to 40 CPUs most of the time (until about 8 Dec
2026), so a job asking for all 256 would stay pending: since 5 Dec no job of S3 or S4 asks for
more than 224 (`MAX_CPUS`). S3's runs and replays take 2 x 64 threads (a rank a thread up to 128
ranks, two at 256, as each row's `ranks_per_cpu` says; at 128 ranks no rank has a core of its
own, which would take 256 threads), S4's 256-rank cells 4 x 32 (above). S1 and S2 take 128 CPUs a
job (above) and are submitted once the tracer's change of 5 Dec is on the branch. S3 is 5 or 6 jobs
(build only where a binary is missing); S4 is submitted one count at a time (about 14 jobs at 64
ranks with its builds, then 10, then 10), its 64-rank cells first so that they finish first,
each later count once the queue has room. Every turn pins the same commit (`PIN_COMMIT`), though
each turn's `collect` job adds a result commit to the branch. S3's runs (128 CPUs), S3's analyses
(one xcnf node, CPUs by memory) and S4's jobs (68, 132 and 128 CPUs) run side by side as far as
the QOS allows. From a login node, in the checkout on `cluster-runs`:

```bash
git pull -q --ff-only && C=$(git rev-parse HEAD)          # the series' one commit
PIN_COMMIT=$C experiments/cluster/submit-overhead.sh                        # S1, S2: 8 jobs
PIN_COMMIT=$C STEP3=0 EARLIER= CLEAN=1 experiments/cluster/submit-scale.sh  # S3: 5 or 6 jobs
# S4, one count at a time, each once `squeue -u $USER -h | wc -l` leaves room for it (at most 32)
PIN_COMMIT=$C SCALED=1 SCALED_NPS=64 experiments/cluster/submit-protocol.sh
PIN_COMMIT=$C SCALED=1 SCALED_NPS=128 experiments/cluster/submit-protocol.sh
PIN_COMMIT=$C SCALED=1 SCALED_NPS=256 experiments/cluster/submit-protocol.sh
```

`DRY=1` in front of any of them prints its `sbatch` lines and submits nothing.

**Expected cost** (guesses from the earlier series' run times, about a factor of two either way;
node-hours as allocated, a 4-node job's nodes being shared; CPU-hours are what the QOS counts):

| series | jobs | wall time | node-hours | CPU-hours |
|---|---|---|---|---|
| S1 | 1 (+ build) | 2-3 h | 4-6 (2 whole nodes) | 500-800 |
| S2 | 5 (+ build) | 0.3-2 h each, LU the longest (class C took 446 s at 4 ranks on a-p13) | 15-40 (4 half nodes) | 1 000-2 500 |
| S3 | 4 (+ build) | runs 3-6 h; analyses 4 h (LU, MG, HYPRE in turn) and 13 h (AMG); replays 3-10 h | 15-30 | 1 500-3 000 |
| S4 | 24 (+ builds) | 2-4 h at 64 ranks, 4-6 h at 128, 8-15 h at 256 (two ranks a CPU); NPB MG class B up to 20 h at 256 (its analyses at the 3 600 s budget, 8 at once) | 500-800 | 15 000-25 000 |

At 256 CPUs at once S4 alone needs about 4 days of the QOS, S1 to S3 about one more.

**In the emulation** (5 Dec 2026, on a-p13: two nodes of 4 hardware threads, 16-17,56-57 and
18-19,58-59; `emulate/test.sh overhead scale3 scaled`, each chain submitted as from a login node
and pinned at its commit; no timing claims):

- S1 and S2 (`EMULATE=1`: 2 ranks, 4 and 8 for the larger counts, NPB classes S and W, small
  grids, 2 repetitions): every job ended; OSU built from its tarball (sha256 checked) and gave a
  table per case (`osu/<case>.csv`, a row per run and message size); every traced run's trace
  was measured on its nodes and removed (`osu_latency` to 64 KiB at 2 ranks: 148 MB, 1.16 million
  records); NPB's "Time in seconds" and hypre's four wall clock times were read as timed sections;
  `cpusets.csv` named each node's 4 threads as 2 whole cores.
- S3 (`EMULATE=1`, 4 and 8 ranks, class S): all 15 jobs ended, pinned at their commit
  (`job.json`'s `pinned`); the five applications were built, run, analysed (every row at that
  commit, AMG's with the 24 h limit) and HYPRE's and AMG's samples replayed (4 each, every pin
  matched); every one of the 10 kept traces was removed once its replays, or its analysis where
  there was nothing to replay, were done.
- S4 (`EMULATE=1`, `SCALED_NPS=4`: HYPRE 2.10.1 `ij` at `s4` and NPB MG at `A-s4`, plain, D50 and
  traced, 2 runs per tool and version): the build job made NPB MG's class A and B binaries; the
  calibration ran on the nodes; every traced run's analysis was deferred and run after the
  counted runs, two on each node at once; HYPRE's two bug traces predicted the bug (no fixed
  trace did), and the 4 replays sampled from its 11 distinct alternatives were confirmed (the
  hang, every pin matched, the control correct). NPB MG class A passed its class's norm on every
  run of both versions and gave no alternative at 4 ranks (the campaign and E11b run it from 16).
- Not run in the emulation: MUST and NINJA (not built there; MUST's overload at 256 ranks is
  covered by `job.py`'s unit test only), any count above 8, and any timing.

**Within 224 CPUs, in the emulation** (5 Dec 2026, later the same day; the same two nodes):

- S4 with `SCALED_NPS=8` and `MAX_CPUS_EMU=4`, so that each job holds 2 x 2 threads for 8 ranks,
  two a CPU, as a 256-rank cell holds 4 x 32: HYPRE 2.10.1 at `s8` and NPB MG at `A-s8`. Every
  row has `ranks_per_cpu` 2; HYPRE's two bug traces predicted the bug, no fixed trace did, and the
  first 4 replays of its sample of 40 (of 97 distinct alternatives) were confirmed; NPB MG
  class A gave no alternative at 8 ranks, as at 4.
- S3 as now submitted (runs and replays on 2 x 2 threads, so that 8 ranks go two a CPU): 6 jobs
  (a build, one runs job for the five applications, AMG's analyse job, the others', one replays
  job, collect) all ended; the rows at 8 ranks have `ranks_per_cpu` 2 and binding `overload`, at
  4 ranks 1; every analysis ran with its application's limit; HYPRE's and AMG's samples (4 each
  at 4 and 8 ranks) were replayed after both analyses, and all 10 kept traces were removed. A dry
  run of a second submission found every binary built and asked for no build job.
- The emulation's nodes confine no job to its CPUs, so Open MPI there saw each node's 4 threads.
  On one node of 4 threads (a container of the experiment image), the binding `job.py` gives
  such runs (`ppr:8:node`, `hwthread:overload-allowed`, oversubscription) put 8 ranks two on
  each thread, ranks r and r + 4 together.

## The two-node emulation

`experiments/cluster/emulate/run.sh up test down`: two containers of the experiment image with
Slurm 23.11 (slurmctld, slurmd, munge, PMIx 5), each with its own host name, network, IPC
namespace, `/tmp` and node-local `/scratch`, sharing only the repository; jobs go in with
`sbatch`. Run on 26 Nov 2026, 8 CPUs per node, MPI over TCP between the containers.

**Which launch starts a two-node program** (`test.sh matrix`, 4 ranks, an `MPI_Allreduce`):

| library | `srun --mpi=pmix` | `srun --mpi=pmi2` | Open MPI's `mpirun` in the allocation |
|---|---|---|---|
| Open MPI 4.1.6 | works | fails in `MPI_Init` (no PMI-2 client in the image's build) | works |
| MPICH 4.2.0 (ch4:ucx, PMIx) | hangs in `MPI_Init` across nodes (works on one node) | every rank a singleton | works (prints harmless `ORTE_ERROR_LOG ... pmix_server_fence` lines) |

So in the image Open MPI programs run under `srun --mpi=pmix`, and MPICH programs need Open MPI's
`mpirun` with Slurm's launcher, which an `mpirun` inside the image cannot use. Whether the
cluster's Slurm (another PMIx) starts the image's MPICH is the first thing its setup step
checks; if it does not, the MPICH subjects run natively against the cluster's MPICH, or with
the host's `srun` bound into the image.

**Eager limits** (`b_impl.py`, two ranks): Open MPI 4 040 bytes on one node, 65 480 bytes between
the two nodes (TCP, every send path), 8 bytes with the TCP limit forced to 64; the same under
ssh and under `srun`. MPICH between the nodes (UCX over TCP): no exchange hung up to 1 MiB on
any path, as on one node with UCX restricted to TCP (650 633 bytes through shared memory).

**Jobs.** `LAUNCHER=srun PMI=pmix RUNTIME=apptainer` (the stand-in) with Open MPI, and
`LAUNCHER=mpirun RUNTIME=native` with both libraries, idioms 01, 04 and 05 at 3 ranks by node
(ranks 0 and 2 on one node, 1 on the other), 2 plain and 2 traced runs each:

- every run finished; every traced run's three rank files were collected from the two nodes'
  `/scratch`, and each init record names its node;
- the reports equal those of the one-node traces (idiom 01: 1f at L1, 1c and 1d at L1+SP at
  B = 0, the latter not confirmed at the default limit, as on one node);
- idiom 04's deadlock (1d, 1c at L1+SP) is confirmed by every replay across the nodes under both
  launchers and both libraries, each control finishing; idiom 05's truncation (1a) by every
  replay under Open MPI, each replay's own trace judged a run of the program (strict verdict).
  Under MPICH the truncation ends the replay with exit status 14 and the message "Message
  truncated" (MPICH's error handler then crashes in UCX), which `classify_rc` does not read as
  `MPI_ERR_TRUNCATE`: not confirmed, exactly as on one node (checked the same day), so a
  harness gap of its own, not a multi-node one.

**A documented bug across nodes**: NPB MG 2.4.1 class S at 16 ranks, 8 per node, MPICH, through
the campaign's `run.py` and `replays.py` (files unchanged), `LAUNCHER=mpirun`:

| | bug (2.4.1) | fix (3.3.1) |
|---|---|---|
| plain runs with a wrong residual | 0 of 2 | 0 of 2 |
| D50 runs with a wrong residual | 0 of 2 | 0 of 2 |
| traced runs that predict the bug | 2 of 2 (160 alternatives each, all 160 taking a message from the other node) | 0 of 2 |
| replays (6 of a sample of 40 of 160 distinct) | 4 confirmed (another residual, every pin matched, control correct), 2 not confirmed (the residual unchanged; in one the control computed another residual) | |

On one node 384 of 480 replays changed the residual: the rate is alike. The rows carry the job's
columns (`nodes 2, ppn 8, host emulation`).

**What broke across nodes, and what was done**

| what | where | done |
|---|---|---|
| the tracer made only the last directory of `STRETTO_TRACE_DIR`: a node-local path prepared on one node left the other node's ranks without a trace | tracer | fixed: parents created (test `NodeLocalFiles`) |
| a pin file (`NAME=@file`, horizons over 16 KiB) written in the harness's temporary directory could not be read on the other node: every rank there aborted | replay library | fixed: the lowest rank that reads it broadcasts it (test with two working directories in one run) |
| the harness's temporary files (replay traces, `run.py`'s run and trace directories, `b_impl.py`'s program) live in `/tmp`, which is per node | harness | `TMPDIR` on the shared home in every step; Open MPI's session directory kept in `/tmp` |
| `b_impl.py`'s TCP setting named the loopback; its compiler and launcher were the image's paths | experiments | fixed: `STRETTO_TCP_IF`, `STRETTO_MPICC_<MPI>`, `STRETTO_MPIRUN`, `--settings` (tests `EagerTcp`) |
| the campaign's eager-0 configuration (`subjects.py` EAGER0) names the loopback; `run.py`'s launcher is a constant | frozen protocol | not edited: `job.py protocol` sets both before `run.py` runs |
| which ranks share a node was not in the trace | tracer | added: `node` in the init record, `Trace.node` |
| the ranks' `LD_PRELOAD` and pins would reach `srun` itself through its environment, and pins hold commas, which `srun --export` splits | launch | `srun-mpirun` sets them with `env` in front of the program (test `ClusterJob`) |
| MPICH under `srun --mpi=pmix`, and both libraries under `pmi2` | image and Slurm | open (table above) |
| Open MPI's ssh launcher (an earlier variant of the emulation) prefixes its remote command with a shell line, which an `apptainer exec` prefix breaks | launch | moot: the cluster allows no ssh; noted for clusters that do |

Not run in the emulation: MUST and NINJA across nodes, the thread bugs, `sif.sh`'s image under a
real Apptainer (only its packages were checked), and any timing (8 CPUs per node on one host).
