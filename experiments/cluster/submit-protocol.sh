#!/usr/bin/env bash
# Submit the uniform campaign's protocol (experiments/protocol/RULE.md) on its bug subjects across
# nodes, as plain batch jobs, from a login node of the SoC cluster in the repository's checkout,
# and return: nothing of it stays on the login node, and no job submits another. Its rows compare
# cell by cell with the campaign's on one machine: the same configurations and judges, N runs per
# tool and version, T calibrated by the same rule on the cluster's nodes (Section 2.1), the same
# replays (Section 6). The jobs, chained by dependencies:
#   tools       the tracer and the replay library for both libraries at the submitted commit
#               (experiments/cluster/modules.sh; partition normal, one node)
#   build-<s>   a subject's builds by the campaign's own steps (build_subjects.sh), only if some
#               program of it is missing (partition long, one node)
#   <s>-np<N>[-<mpi>]  per subject, process count and MPI library: every configuration of that
#               count (supplementary rows too) on JOB_NODES nodes of N / JOB_NODES ranks each,
#               ranks in blocks per node, each on a hardware thread of its own: calibrate (10 runs of the
#               fixed version per tool setting, T), then RUNS counted runs per tool and version at
#               that T, then the replays of the alternatives the traced runs predicted (replays.py:
#               every distinct one, a sample of 40 if there are more; none when there are none)
#   collect     after all of them: experiments/cluster/collect.sh keeps every job's CSVs in
#               experiments/results/cluster/ and pushes them to the branch cluster-runs
# The tools are by default those that need no build of their own: plain runs, random delays
# (D50) and Stretto's traced runs and replays. TOOLS adds NINJA's and MUST's columns instead, at
# the same configurations, as a series of its own: the cluster has no container runtime, so a
# job buildtools first builds NINJA's libraries and MUST 1.11.2 natively, as the image builds them
# (experiments/ninja/build.sh, experiments/cluster/must.sh; docs/cluster.md), unless they are
# built; each configuration's job then runs NINJA's learning runs and MUST's warm-up (prereq)
# before its calibration, and its MUST runs place MUST's tool processes beside the ranks, for
# which the job asks for slots.
# The jobs run from a worktree of the checkout pinned at its HEAD, build/cluster/src/<commit>
# (PIN=1), made here: a git pull while jobs are pending does not change their code. The worktree
# shares the checkout's subject builds (third_party/apps) and job outputs (build/cluster); each
# job's job.json records the commit (pinned) and the worktree (checkout). Remove a worktree
# (git worktree remove) only when no job of its chain is pending or running.
#   SUBJECTS   the subjects (default: those that build natively and whose builds are tried or
#              self-contained, "npbmg hypre hypre3 stempy mfem332 lammps cabana superlu3d")
#   CONFIGS    a regular expression the configurations must match (default: all of them,
#              supplementary ones included)
#   JOB_NODES  nodes per job (default 2, at most 4); a count that JOB_NODES does not divide runs on
#              the fewest of 2 to 4 nodes that divide it (np 3: 3 nodes of 1 rank)
#   RUNS       counted runs per tool and version (default 40, RULE.md 1.2)
#   TOOLS      the tool settings (default: job.sh's, "plain:- delays:D50 stretto:traced"); for
#              NINJA's and MUST's columns "ninja:random ninja:system ninja:app ninja:nonoise
#              must:1.11.2" (HYPRE 2.10.1's jobs add ninja:random-1.2s, its appendix row, with
#              ninja:random). Jobs are then named stretto-pt-..., and replays run only with
#              stretto:traced among TOOLS
#   MUST_PREFIX  MUST's native installs (default $HOME/opt/must-1.11.2, experiments/cluster/must.sh)
#   PIN        1 (default): from the pinned worktree; 0: from the checkout itself
#   DRY        1: print the sbatch commands, submit nothing and make no worktree (no --test-only
#              checks either)
#   EMULATE    1: the same chain on the two-node emulation (experiments/cluster/emulate/): small
#              jobs, hypre and hypre3 at 4 ranks and SuperLU_DIST's blk12x6 under MPICH (3 ranks
#              on 2 nodes, 2 + 1), 2 runs per tool and version, 3 calibration runs, 4 replays, the
#              image's MPICH, collect without git
# usage: experiments/cluster/submit-protocol.sh        (from the repository root on xlogin)
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$R"
EMU="${EMULATE:-0}"
SUBJECTS="${SUBJECTS:-npbmg hypre hypre3 stempy mfem332 lammps cabana superlu3d}"
CONFIGS="${CONFIGS:-.}"
JOB_NODES="${JOB_NODES:-2}"; MAXN=4
export RUNS="${RUNS:-40}" REPLAYS=0 CAL_RUNS=10
TOOLS="${TOOLS:-}"
export MUST_PREFIX="${MUST_PREFIX:-$HOME/opt/must-1.11.2}"
needs_tools=0; case " $TOOLS " in *" ninja:"*|*" must:"*) needs_tools=1;; esac
with_must=0; case " $TOOLS " in *" must:"*) with_must=1;; esac
with_traced=1; [ -z "$TOOLS" ] || case " $TOOLS " in *" stretto:traced "*) ;; *) with_traced=0;; esac
P=stretto-p CN=stretto-collect; [ -n "$TOOLS" ] && P=stretto-pt CN=stretto-pt-collect
export MACHINE=soc-cluster RUNTIME=native LAUNCHER=mpirun
# every job names the commit of the code it runs (experiments/provenance.py in its tree), not one
# handed down from here
unset STRETTO_COMMIT
PIN="${PIN:-1}"
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "submit-protocol.sh: the checkout has changes; commit or stash them" >&2; exit 1; }
[ "$EMU" = 1 ] || [ "$(git rev-parse --abbrev-ref HEAD)" = cluster-runs ] \
    || { echo "submit-protocol.sh: check out the branch cluster-runs first (collect.sh pushes there)" >&2; exit 1; }
[ "$JOB_NODES" -ge 2 ] && [ "$JOB_NODES" -le "$MAXN" ] || { echo "submit-protocol.sh: JOB_NODES is 2 to $MAXN" >&2; exit 1; }
# the jobs' shapes; every one is checked with sbatch --test-only before anything is submitted
O_TOOLS=(-p normal -C xcni -N 1 --ntasks-per-node 4 -c 8 --mem 32G -t 01:00:00)     # modules.sh runs a 3-rank check
O_BUILD=(-p long -C xcni -N 1 --ntasks-per-node 1 -c 16 --mem 64G -t 08:00:00)   # deal.II's two versions
O_RUN=(-p long -C xcni --mem-per-cpu 4G)                                             # nodes, ranks and time per job
O_COLLECT=(-p normal -N 1 -n 1 -c 1 --mem 4G -t 00:30:00)
O_TOOLBUILD=(-p long -C xcni -N 1 --ntasks-per-node 1 -c 16 --mem 64G -t 08:00:00)   # MUST twice, from source
if [ "$EMU" = 1 ]; then
    SUBJECTS="${EMU_SUBJECTS:-hypre hypre3 superlu3d}"; CONFIGS="${EMU_CONFIGS:-^(np4|blk12x6-mpich)$}"
    JOB_NODES=2; MAXN=2
    pre="$R/build/cluster-emulate/mpich-prefix"; mkdir -p "$pre/bin"
    for w in mpicc.mpich mpicxx.mpich mpifort.mpich mpif77.mpich mpif90.mpich mpichversion mpiexec.hydra; do
        ln -sf "/usr/bin/${w/mpif[79]?.mpich/mpifort.mpich}" "$pre/bin/$w"
    done
    export RUNS="${EMU_RUNS:-2}" REPLAYS=4 CAL_RUNS=3 CAL_CAP=300 MPICH_PREFIX="$pre" NET=eth0 LOCAL=/scratch \
        MACHINE=emulation COLLECT_NO_GIT=1
    # each node has 8 CPUs and no memory configured: no --mem, and 4 make jobs per build, so that
    # the two nodes' builds together run at most 8
    export MAKE_JOBS=4 JOBS=4
    O_TOOLS=(-p normal -C xcni -N 1 --ntasks-per-node 4 -c 2 -t 00:30:00)
    O_BUILD=(-p long -C xcni -N 1 --ntasks-per-node 1 -c 8 -t 02:00:00)
    O_RUN=(-p long -C xcni)
    O_COLLECT=(-p normal -N 1 -n 1 -t 00:10:00)
    O_TOOLBUILD=(-p long -C xcni -N 1 --ntasks-per-node 1 -c 8 -t 04:00:00)
    export MUST_PREFIX="${EMU_MUST_PREFIX:-$R/build/cluster-emulate/must-1.11.2}"
fi

# the jobs: one per subject, process count and library; "subject np mpi nconfigs config,..." and
# whether every program, input and reference of the subject is built
groups=$(python3 - "$CONFIGS" $SUBJECTS <<'PY'
import os, re, sys
sys.path.insert(0, "experiments/protocol")
import subjects
S = subjects.subjects()
want, names = sys.argv[1], sys.argv[2:]
for name in names:
    if name not in S:
        sys.exit("submit-protocol.sh: no subject %s (experiments/protocol/subjects.py)" % name)
    s, built, by = S[name], True, {}
    for config, c in s["configs"].items():
        if not re.search(want, config):
            continue
        by.setdefault((c["np"], c["mpi"]), []).append(config)
        for version in ("bug", "fix"):
            exe, _ = subjects.program(s, config, version)
            built = built and os.access(exe, os.X_OK)
    # inputs a run copies or a judge reads (Quantum ESPRESSO's run directory and reference table)
    need = [s["base"]] if s.get("base") else []
    if isinstance(s.get("judge"), tuple):
        need += [x for x in s["judge"][1] if isinstance(x, str) and x.startswith("/")]
    built = built and all(os.path.exists(x) for x in need)
    mpis = set(m for _, m in by)
    import plan
    for (np, mpi), configs in sorted(by.items()):
        # the processes of a MUST run (MUST's tool processes beside the ranks, plan.must_procs)
        print(name, np, mpi, len(configs), ",".join(configs), int(built), int(len(mpis) > 1), plan.must_procs(np))
PY
)
[ -n "$groups" ] || { echo "submit-protocol.sh: no configuration of $SUBJECTS matches $CONFIGS" >&2; exit 1; }

shape() {   # shape <np>: "nodes ranks-per-node", nodes x ranks = np where some 2 to MAXN nodes divide np
    local np=$1 n
    for n in "$JOB_NODES" 2 3 4; do
        if [ "$n" -le "$MAXN" ] && [ "$np" -ge "$n" ] && [ $((np % n)) = 0 ]; then echo "$n $((np / n))"; return; fi
    done
    # none (the emulation's 2 nodes and 3 ranks): every node gets ranks, the last fewer (job.py protocol_map)
    n=$(( np < MAXN ? np : MAXN )); echo "$n $(( (np + n - 1) / n ))"
}
hours_of() {   # hours_of <subject> <np>: the time limit of one configuration's chain (estimates, docs/cluster.md)
    case "$1:$2" in
        npbmg:32) echo 12;;          # each traced run's analysis takes minutes at 32 ranks
        npbmg:*|dealii:*|dealii8929:*|petsc:*) echo 6;;
        superlu3d:*) echo 10;;       # random delays slow NOS2 and mhd3200b to minutes a run
        qeelph:*) echo 16;;
        *) echo 4;;
    esac
}
traced_hours() {   # traced_hours <subject> <np>: the hours the traced runs' analyses add to a
    # configuration's chain, run one after another in the job (40 traces a version); Cabana's
    # take 4 to 14 min a trace on the nodes (jobs 1228897 and 1228898 ran out at 8 h) and 33 s
    # to 25 min on average per configuration on a-p13
    case "$1:$2" in
        cabana:3) echo 8;;
        cabana:4) echo 16;;
        *) echo 0;;
    esac
}
limit() {   # limit <hours>: Slurm's D-HH:MM:SS, at most partition long's 3 days
    local h=$(( $1 < 72 ? $1 : 72 ))
    printf '%d-%02d:00:00' $((h / 24)) $((h % 24))
}

# the code the jobs run: a worktree pinned at HEAD (light: a checkout of the repository's files)
sha=$(git rev-parse HEAD); W="$R"
if [ "$PIN" = 1 ]; then
    W="$R/build/cluster/src/${sha:0:12}"
    if [ "${DRY:-0}" != 1 ]; then
        [ -e "$W/.git" ] || git worktree add -q --detach "$W" "$sha"
        [ "$(git -C "$W" rev-parse HEAD)" = "$sha" ] && [ -z "$(git -C "$W" status --porcelain --untracked-files=no)" ] \
            || { echo "submit-protocol.sh: the worktree $W is not a clean checkout of $sha" >&2; exit 1; }
        mkdir -p "$R/third_party/apps" "$R/build/cluster" "$W/build"
        [ -L "$W/third_party/apps" ] || ln -s "$R/third_party/apps" "$W/third_party/apps"
        [ -L "$W/build/cluster" ] || ln -s "$R/build/cluster" "$W/build/cluster"
    fi
    export STRETTO_PINNED="$sha"
fi
mkdir -p build/cluster
B="$W/experiments/cluster/slurm.sbatch"
ids=()
sub() {   # sub <name> <environment...> -- <sbatch options...>: submit from the worktree, print, remember the id
    local name=$1; shift
    local envs=()
    while [ "$1" != -- ]; do envs+=("$1"); shift; done; shift
    if [ "${DRY:-0}" = 1 ]; then
        echo "(cd $W && env $(printf '%q ' "${envs[@]}")sbatch -J $name $* $B)" >&2
        echo "<$name>"
    else
        # the job's directory is the worktree (slurm.sbatch runs the job.sh there); a job whose
        # dependency can no longer be met (its build failed) is cancelled, not left pending
        (cd "$W" && env "${envs[@]}" sbatch --parsable --kill-on-invalid-dep=yes -J "$name" "$@" "$B")
    fi
}
plan=()     # "name nodes ppn time build subject np configs"
while read -r s np mpi n configs built per_mpi procs; do
    read -r nodes ppn <<< "$(shape "$np")"
    # MUST's tool processes need slots beside the ranks: as many per node as the block mapping
    # gives them (job.py protocol_map at plan.must_procs)
    [ "$with_must" = 1 ] && ppn=$(( ppn > (procs + nodes - 1) / nodes ? ppn : (procs + nodes - 1) / nodes ))
    name="$P-$s-np$np"; [ "$per_mpi" = 1 ] && name="$name-$mpi"
    h=$(hours_of "$s" "$np")
    [ "$with_traced" = 1 ] && h=$(( h + $(traced_hours "$s" "$np") ))
    # NINJA's and MUST's columns: on the experiment machine they took 0.2 to 3.6 h per configuration
    # (HYPRE 2.10.1 at 8 ranks the longest, its 1.2 s noise included); the nodes add a launch to each
    [ "$needs_tools" = 1 ] && h=$(( h + 2 )) && [ "$s" = hypre ] && h=$(( h + 2 ))
    plan+=("$name $nodes $ppn $(limit $(( n * h ))) $built $s $np $mpi $configs")
done <<< "$groups"

check() {   # check <script> <sbatch options...>: whether the cluster would take a job of this shape
    local script=$1; shift
    sbatch --test-only "$@" "$script" > /dev/null 2>&1 \
        || { echo "submit-protocol.sh: the cluster refuses the options $*" >&2; sbatch --test-only "$@" "$script"; exit 1; }
}
if [ "${DRY:-0}" != 1 ]; then
    # with the job script, whose #SBATCH lines are defaults the options override (or not)
    check "$B" "${O_TOOLS[@]}"; check "$B" "${O_BUILD[@]}"; check "$R/experiments/cluster/collect.sh" "${O_COLLECT[@]}"
    [ "$needs_tools" = 0 ] || check "$B" "${O_TOOLBUILD[@]}"
    declare -A checked=()
    for p in "${plan[@]}"; do
        read -r name nodes ppn t _ <<< "$p"
        [ -n "${checked[$nodes:$ppn:$t]:-}" ] && continue
        check "$B" "${O_RUN[@]}" -N "$nodes" --ntasks-per-node "$ppn" -t "$t"; checked[$nodes:$ppn:$t]=1
    done
    # a refusal half-way cancels what was submitted before it
    trap '[ ${#ids[@]} -gt 0 ] && scancel "${ids[@]}"; echo "submit-protocol.sh: failed; cancelled ${ids[*]:-nothing}" >&2' ERR
fi

# the tracer and replay library at the pinned commit, unless that worktree has them already
if [ -f "$W/tracer/bin/openmpi/libstretto-trace.so" ] && [ -f "$W/tracer/bin/mpich/libstretto-trace.so" ] \
        && [ -f "$W/replay/bin/openmpi/libstretto-pin.so" ] && [ -f "$W/replay/bin/mpich/libstretto-pin.so" ]; then
    after=""; echo "tools      built in $W"
else
    tools=$(sub $P-tools STEPS="setup build" -- "${O_TOOLS[@]}")
    ids+=("$tools"); after=":$tools"; echo "tools      $tools"
fi
# NINJA's libraries in the worktree and MUST under MUST_PREFIX, natively, unless both are there
if [ "$needs_tools" = 1 ]; then
    have=1
    for m in openmpi mpich; do
        [ -f "$W/third_party/ninja/$m/libninja-fixed-all.so" ] && [ -x "$MUST_PREFIX/$m/bin/mustrun" ] || have=0
    done
    if [ "$have" = 1 ]; then
        echo "ninja+must built in $W/third_party/ninja and $MUST_PREFIX"
    else
        tb=$(sub $P-buildtools STEPS="setup buildtools" MUST_PREFIX="$MUST_PREFIX" -- "${O_TOOLBUILD[@]}")
        ids+=("$tb"); after="$after:$tb"; echo "buildtools $tb (NINJA, MUST 1.11.2)"
    fi
fi
declare -A built_by=()
total=0
for p in "${plan[@]}"; do
    read -r name nodes ppn t built s np mpi configs <<< "$p"
    dep="$after"
    if [ "$built" = 0 ]; then
        if [ -z "${built_by[$s]:-}" ]; then
            built_by[$s]=$(sub "$P-build-$s" STEPS="setup buildsubjects" SUBJECTS="$s:-" -- "${O_BUILD[@]}")
            ids+=("${built_by[$s]}"); echo "build      ${built_by[$s]} $s"
        fi
        dep="$dep:${built_by[$s]}"
    fi
    pairs=$(echo "$configs" | tr ',' '\n' | sed "s/^/$s:/" | tr '\n' ' ')
    if [ -n "$TOOLS" ]; then
        tl="$TOOLS"; [ "$s" = hypre ] && case " $TOOLS " in *" ninja:random "*) tl="$tl ninja:random-1.2s";; esac
        j=$(sub "$name" STEPS="setup prereq calibrate subjects" SUBJECTS="${pairs% }" TOOLS="$tl" MUST_PREFIX="$MUST_PREFIX" \
            -- "${O_RUN[@]}" -N "$nodes" --ntasks-per-node "$ppn" -t "$t" ${dep:+--dependency=afterok"$dep"})
    else
        j=$(sub "$name" STEPS="setup calibrate subjects" SUBJECTS="${pairs% }" \
            -- "${O_RUN[@]}" -N "$nodes" --ntasks-per-node "$ppn" -t "$t" ${dep:+--dependency=afterok"$dep"})
    fi
    ids+=("$j"); total=$((total + nodes * ppn))
    printf '%-10s %s %dx%d, %s: %s\n' "$j" "$name" "$nodes" "$ppn" "$t" "${pairs% }"
done
echo "ranks      $total over ${#plan[@]} jobs (at most 16 run at once)"
deps=$(IFS=:; echo "${ids[*]}")
if [ "${DRY:-0}" = 1 ]; then
    echo "sbatch -J $CN ${O_COLLECT[*]} --dependency=afterany:$deps experiments/cluster/collect.sh ${ids[*]}" >&2
else
    # collect runs in the checkout itself, whose branch it commits to and pushes
    col=$(sbatch --parsable --kill-on-invalid-dep=yes -J $CN "${O_COLLECT[@]}" --dependency=afterany:"$deps" \
          -o build/cluster/slurm-%j.out --wrap "experiments/cluster/collect.sh ${ids[*]}")
    trap - ERR      # everything is submitted: nothing after this cancels it
    echo "collect    $col (pushes the results to cluster-runs when every job above has ended)"
    squeue -u "$(id -un)" -o "%.10i %.28j %.9T %.10l %.6C %.20R" | head -40
fi
