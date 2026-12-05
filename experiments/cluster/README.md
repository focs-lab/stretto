# Multi-node runs on the cluster

What the runs must show, and what the SoC cluster offers (probed 28 Nov 2026):
[docs/cluster.md](../../docs/cluster.md). The cluster runs Slurm; users reach only its login
nodes, and the compute nodes take no ssh, so every rank starts through Slurm: `srun`, or an
`mpirun` that uses `srun` itself. The launcher and the container runtime are parameters
(`LAUNCHER`, `PMI`, `RUNTIME`), since neither the MPI modules nor Apptainer are known yet.

| file | what it does |
|---|---|
| [probe.sh](probe.sh) | a compute node's software and hardware in a few minutes on one node: containers, modules, MPIs, Slurm's MPI plugins, compilers, network, CPUs, memory, node-local disk |
| [mpich.sh](mpich.sh) | the image's MPICH (Ubuntu 4.2.0-5build3) without containers or root: its packages from the image's Ubuntu snapshot, checked against their SHA256, unpacked under `~/opt/mpich-4.2.0-ubuntu`, with compiler wrappers that point there |
| [submit-scale.sh](submit-scale.sh) | the next submission from a login node: the scale series (build, then runs, analysis and replays per application) and step 3 on four nodes as plain batch jobs chained by dependencies, ending in `collect.sh` (docs/cluster.md, "Runs") |
| [submit-protocol.sh](submit-protocol.sh) | the uniform campaign's protocol on the bug subjects across nodes, from a login node, to compare cell by cell with the campaign on one machine: tools and missing subject builds, then per subject and process count the calibration, 40 runs per tool and version and the replays, ending in `collect.sh`; from a worktree pinned at the submitted commit (docs/cluster.md, "The protocol across nodes") |
| [scale.sh](scale.sh) | the scale series' steps for `job.sh`: `scalebuild`, `scaleruns`, `scaleanalyse`, `scalereplays` |
| [submit-overhead.sh](submit-overhead.sh) | series S1 and S2 of 5 Dec 2026, the tracer's cost across nodes: a build job, OSU micro-benchmarks plain and traced on 2 x 64 threads (S1), and NPB LU, MG, CG, HYPRE's `ij` and AMG plain and traced at 16 to 128 ranks on 4 x 32 threads (S2), ending in `collect.sh` (docs/cluster.md, "The series of 5 Dec 2026") |
| [overhead.sh](overhead.sh) | S1's and S2's steps for `job.sh`: `osubuild`, `osuruns`, `ovbuild`, `ovruns`; every traced run's trace measured on the nodes and removed |
| [osu_table.py](osu_table.py) | an OSU case's runs as one CSV, a row per run and message size |
| [scaled.py](scaled.py) | series S4: the campaign's subjects at 64, 128 and 256 ranks, configurations added at run time beside the frozen `subjects.py` (`submit-protocol.sh` with `SCALED=1`) |
| [pin.sh](pin.sh) | the worktree pinned at the submitted commit, for `submit-scale.sh` and `submit-overhead.sh` as `submit-protocol.sh` makes it |
| [collect.sh](collect.sh) | `keep.sh` for finished jobs, one commit, a push to the branch `cluster-runs` |
| [keep.sh](keep.sh) | a finished job's CSVs and `job.json` into `experiments/results/cluster/<job>/`, home paths removed |
| [launch-matrix.sbatch](launch-matrix.sbatch) | which launches start a two-node program with either library: `srun --mpi=pmix` and `pmi2` with the settings tried, Open MPI's `mpirun` with and without a subnet, hydra |
| [sif.sh](sif.sh) | the experiment images as Apptainer images (`build/sif/*.sif`, `manifest.tsv` with the Docker image id and the .sif's sha256), built on this machine with Apptainer in a container from `docker save` archives; checks that every package of the image is in the .sif at its version |
| [modules.sh](modules.sh) | the fallback without containers: tracer, replay library, re-execution shim and idioms built against the cluster's MPI module (`MPICC`), a trace of idiom 04 analysed on the cluster's Python |
| [slurm.sbatch](slurm.sbatch) | the job script: loads `MODULES`, prints Slurm's MPI plugins, runs `job.sh` |
| [job.sh](job.sh) | the job's steps (`build buildtools buildsubjects scaledbuild setup bimpl idioms prereq calibrate subjects`, and those of `scale.sh` and `overhead.sh`) under `LAUNCHER` (srun, mpirun), `PMI` (pmix, pmi2) and `RUNTIME` (apptainer, native); `DEFER=1` analyses the traced runs after the counted ones, in parallel on the job's nodes |
| [job.py](job.py) | the steps: `setup` (`job.json`, `mpi.env`, a probe of every node), `bimpl` (eager limits across nodes and on one), `run` (plain, traced, delays; traces from node-local disks collected), `analyse`, `replay` (stretto.confirm on the same nodes), `protocol-calibrate` (the campaign's timeout calibration on the nodes, `calibrate.py derive`), `protocol` and `protocol-replays` (the campaign's `run.py` and `replays.py` on the nodes at the calibrated T, their files unchanged, the ranks in blocks over every node) |
| [srun-mpirun](srun-mpirun) | the harness's mpirun under `LAUNCHER=srun`: the Open MPI `mpirun` syntax the harness writes (`-np`, `-x`, `--mca`, `--map-by`) as an `srun --mpi=...` step, with the ranks' variables set by `env` inside the image's prefix |
| [emulate/](emulate/) | a two-node Slurm cluster in two containers on one machine, and the test that submits the jobs to it |

**Two ranks a CPU (declared 5 Dec 2026).** The user's QOS allows 256 CPUs over every running job,
and another lane of the same user holds some of them, so no job of the scale series (S3) or of
the scaled protocol (S4) asks for more than 224 (`MAX_CPUS`). Where a node's ranks exceed the
threads the job holds there, Open MPI places two on each hardware thread (`job.py`: binding
`overload`, `STRETTO_RANKS_PER_CPU`): the scale series' 256 ranks on 2 x 64 threads, the
protocol's 256-rank cells on 4 x 32. Every row says so in its `ranks_per_cpu` column (1 or 2);
such rows measure the trace, the analysis and the predictions, not the programs' speed.

## On the cluster, the first day

On the SoC cluster (no Apptainer, no modules: docs/cluster.md, "The SoC cluster"):

```bash
experiments/cluster/mpich.sh          # once: the image's MPICH under ~/opt (seconds; no build)
MACHINE=soc-cluster RUNTIME=native LAUNCHER=mpirun STEPS="build setup bimpl idioms" \
  sbatch --nodes 2 experiments/cluster/slurm.sbatch      # normal, xcni, NET=192.168.48.0/21
```

Elsewhere, with Apptainer or with the cluster's MPI modules:

```bash
# here: the images, then the repository and build/sif/ to the cluster's shared home
experiments/cluster/sif.sh
# there, on a login node: submit only; builds and runs go into jobs
MACHINE=<cluster> MODULES="apptainer python/3.12" STEPS="build setup bimpl idioms" \
  sbatch -p <partition> --nodes 2 experiments/cluster/slurm.sbatch
# without Apptainer: the cluster's MPI, mpirun inside the allocation (or srun with LAUNCHER=srun)
MACHINE=<cluster> MODULES="gcc openmpi python" RUNTIME=native LAUNCHER=mpirun STEPS="build setup bimpl idioms" \
  sbatch -p <partition> --nodes 2 experiments/cluster/slurm.sbatch
```

The first job's `setup` step records which launch works (`job.json`, `probe`); `bimpl` measures
the eager limits between nodes; `idioms` runs three idioms traced, analysed and replayed across
nodes. Then the campaign's subjects, once their builds exist on the shared home
(`experiments/protocol/build_subjects.sh` in a job): `STEPS="setup calibrate subjects" SUBJECTS="npbmg:np16 hypre:np8 ..."`,
the timeouts calibrated on the job's nodes first, as the campaign's rule asks; or the whole
series at once with `experiments/cluster/submit-protocol.sh`.

Results land in `OUT` (default `build/cluster/<job id>/`): `job.json`, `b_impl-<mpi>-{nodes,node}.csv`,
per program `runs.csv`, `analyses.csv`, `replays.csv` and every run's output and trace, and for
the subjects `protocol/results/<subject>/<tool>[-<setting>].csv` in the campaign's columns plus
the job's. The shared home has no backup: copy `OUT` off the cluster after each job.

PBS Pro, if another cluster needs it: the same `job.sh` runs from a PBS script once
`PBS_NODEFILE`'s distinct hosts are passed as `job.py setup --hosts` and the launcher is the
MPI's own `mpirun` (PBS's TM interface, which the image's Open MPI lacks; ssh where allowed).

## The two-node emulation

```bash
experiments/cluster/emulate/run.sh up       # builds stretto-slurm:24.04 if needed, starts node1 and node2
experiments/cluster/emulate/run.sh test     # build matrix srun mpirun: sbatch jobs on the two nodes
experiments/cluster/emulate/run.sh down
```

Each node is a container with its own host name, network, IPC namespace, `/tmp` and a tmpfs
`/scratch` (its node-local disk); the repository is mounted at `/w` in both (the shared home).
Slurm 23.11 runs in them (slurmctld on node1, slurmd on both, munge), and jobs go in with
`sbatch` as on the cluster. `apptainer` in the image is a stand-in that runs its command as it
is (the nodes already are the image), so that `RUNTIME=apptainer` runs with its prefix.
Results of 26 Nov 2026: [docs/cluster.md](../../docs/cluster.md), last section.
