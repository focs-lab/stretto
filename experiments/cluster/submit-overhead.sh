#!/usr/bin/env bash
# Submit the tracer's cost across nodes (series S1 and S2 of 5 Dec 2026; experiments/cluster/
# overhead.sh) as plain batch jobs, from a login node of the SoC cluster in the repository's
# checkout on the branch cluster-runs, and return: nothing of it stays on the login node, and no
# job submits another. The jobs, chained by dependencies, from a worktree pinned at HEAD (pin.sh):
#   build     the tracer and replay library at the pinned commit, OSU 7.5.3, NPB 3.4.3 LU, MG and CG
#             at classes C and D, HYPRE 2.10.1 and AMG where missing (normal partition, one node)
#   osu       S1: OSU micro-benchmarks plain and traced on OSU_TASKS (64) threads of two xcni nodes:
#             2 ranks on one node and on two, mbw_mr and allreduce at 64 ranks (a core each) and
#             128 (a hardware thread each)
#   ov-<app>  S2, per application: 5 plain and 5 traced runs, interleaved, at 16 to 128 ranks in
#             blocks over 4 xcni nodes of 32 threads each (a job may not take whole nodes, so
#             they are shared with other users' jobs)
#   collect   after all of them: experiments/cluster/collect.sh keeps every job's CSVs in
#             experiments/results/cluster/<job>/ and pushes them to the branch cluster-runs
# Since 5 Dec 2026 no job asks for more than MAX_CPUS (224: the QOS's 256 less what the user's other
# lane holds) and each of the osu and ov-* jobs for 128, so one of them runs beside S3's and S4's
# jobs; 256 ranks would need two a thread, which makes a cost per call meaningless, so S1 and S2
# stop at 128.
#   SERIES   "s1 s2" (default), or one of them
#   APPS     S2's applications (default "npb-lu npb-mg npb-cg ij amg")
#   NPS      S2's process counts (default "16 32 64 128")
#   S2_NODES S2's nodes per job (default 4: 32 threads each); 2: 64 threads each
#   OSU_TASKS  S1's threads per node (default 64)
#   MAX_CPUS no job asks for more CPUs (default 224)
#   DRY      1: print the sbatch commands, submit nothing, make no worktree
#   EMULATE  1: the same chain on the two-node emulation (experiments/cluster/emulate/): 2 ranks,
#            4 and 8 for the larger counts, NPB class S and W, small grids, 2 repetitions
# usage: experiments/cluster/submit-overhead.sh        (from the repository root on xlogin)
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$R"
SERIES="${SERIES:-s1 s2}"
APPS="${APPS:-npb-lu npb-mg npb-cg ij amg}"
export NPS="${NPS:-16 32 64 128}" OSU_NPS="${OSU_NPS:-64 128}" OV_BIG_NPS="${OV_BIG_NPS:-128}"
S2_NODES="${S2_NODES:-4}"; OSU_TASKS="${OSU_TASKS:-64}"; MAX_CPUS="${MAX_CPUS:-224}"
OV_TASKS=$(( 128 / S2_NODES ))
[ $(( 2 * OSU_TASKS )) -le "$MAX_CPUS" ] && [ $(( S2_NODES * OV_TASKS )) -le "$MAX_CPUS" ] \
    || { echo "submit-overhead.sh: a job would exceed MAX_CPUS=$MAX_CPUS" >&2; exit 1; }
export MACHINE=soc-cluster RUNTIME=native LAUNCHER=mpirun
unset STRETTO_COMMIT        # every job names the commit of the code it runs
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "submit-overhead.sh: the checkout has changes; commit or stash them" >&2; exit 1; }
[ "${EMULATE:-0}" = 1 ] || [ "${DRY:-0}" = 1 ] || [ "$(git rev-parse --abbrev-ref HEAD)" = cluster-runs ] \
    || { echo "submit-overhead.sh: check out the branch cluster-runs first (collect.sh pushes there)" >&2; exit 1; }
mkdir -p build/cluster
O_BUILD=(-p normal -C xcni -N 1 --ntasks-per-node 4 -c 8 --mem 64G -t 02:00:00)    # modules.sh runs a 3-rank check
# S1: OSU_TASKS threads of two xcni nodes (--exclusive is not permitted for users)
O_OSU=(-p long -C xcni -N 2 --ntasks-per-node "$OSU_TASKS" --mem 200G -t 06:00:00)
# S2: 4 nodes of 32 threads; NPB class D at 128 ranks needs about 30 GB in all (MG), AMG's 48^3 points
# a rank about 0.5 GB a rank
O_OV=(-p long -C xcni -N "$S2_NODES" --ntasks-per-node "$OV_TASKS" --mem 96G -t 10:00:00)
O_COLLECT=(-p normal -N 1 -n 1 -c 1 --mem 4G -t 00:30:00)
# the whole cores of an S2 job's node: its threads are half as many cores where Slurm allocates
# whole cores (job.json's cpusets.csv tells)
export OV_CORES="${OV_CORES:-$(( OV_TASKS / 2 ))}"
if [ "${EMULATE:-0}" = 1 ]; then
    pre="$R/build/cluster-emulate/mpich-prefix"; mkdir -p "$pre/bin"
    for w in mpicc.mpich mpicxx.mpich mpifort.mpich mpichversion; do ln -sf "/usr/bin/$w" "$pre/bin/$w"; done
    export NPS="4 8" OSU_NPS="4 8" OSU_REPS=2 OSU_MAX=65536 OV_CLASSES=S OV_BIG_CLASS=W OV_BIG_NPS=8 OV_IJ=10 OV_AMG=10 \
        OV_CORES=2 CORES=2 RUNS=2 MPICH_PREFIX="$pre" NET=eth0 LOCAL=/scratch MACHINE=emulation COLLECT_NO_GIT=1 MAKE_JOBS=4
    O_BUILD=(-N 1 --ntasks-per-node 4 -t 01:00:00); O_OSU=(-N 2 --ntasks-per-node 4 -t 01:00:00)
    O_OV=(-N 2 --ntasks-per-node 4 -t 01:00:00); O_COLLECT=(-N 1 -n 1 -t 00:10:00)
fi
source experiments/cluster/pin.sh
pin_worktree
B="$W/experiments/cluster/slurm.sbatch"
ids=()
sub() {   # sub <name> <environment...> -- <sbatch options...>: submit from the worktree, print, remember the id
    local name=$1; shift
    local envs=()
    while [ "$1" != -- ]; do envs+=("$1"); shift; done; shift
    if [ "${DRY:-0}" = 1 ]; then
        echo "(cd $W && env ${envs[*]} sbatch -J $name $* $B)" >&2
        echo "<$name>"
    else
        (cd "$W" && env "${envs[@]}" sbatch --parsable --kill-on-invalid-dep=yes -J "$name" "$@" "$B")
    fi
}
if [ "${DRY:-0}" != 1 ]; then
    for shape in O_BUILD O_OSU O_OV O_COLLECT; do
        declare -n o=$shape
        sbatch --test-only "${o[@]}" --wrap true > /dev/null 2>&1 \
            || { echo "submit-overhead.sh: the cluster refuses the $shape job's options: ${o[*]}" >&2
                 sbatch --test-only "${o[@]}" --wrap true; exit 1; }
    done
    trap '[ ${#ids[@]} -gt 0 ] && scancel "${ids[@]}"; echo "submit-overhead.sh: failed; cancelled ${ids[*]:-nothing}" >&2' ERR
fi
build=$(sub stretto-ov-build STEPS="setup ovbuild osubuild" -- "${O_BUILD[@]}")
ids+=("$build"); echo "build      $build"
case " $SERIES " in *" s1 "*)
    j=$(sub stretto-ov-osu STEPS="setup osuruns" -- "${O_OSU[@]}" --dependency=afterok:"$build")
    ids+=("$j"); echo "osu        $j (S1)";;
esac
case " $SERIES " in *" s2 "*)
    for app in $APPS; do
        j=$(sub "stretto-ov-$app" STEPS="setup ovruns" OV_APP="$app" -- "${O_OV[@]}" --dependency=afterok:"$build")
        ids+=("$j"); printf '%-10s %s (S2)\n' "ov-$app" "$j"
    done;;
esac
deps=$(IFS=:; echo "${ids[*]}")
if [ "${DRY:-0}" = 1 ]; then
    echo "sbatch -J stretto-ov-collect ${O_COLLECT[*]} --dependency=afterany:$deps experiments/cluster/collect.sh ${ids[*]}" >&2
else
    # collect runs in the checkout itself, whose branch it commits to and pushes
    col=$(sbatch --parsable --kill-on-invalid-dep=yes -J stretto-ov-collect "${O_COLLECT[@]}" --dependency=afterany:"$deps" \
          -o build/cluster/slurm-%j.out --wrap "experiments/cluster/collect.sh ${ids[*]}")
    trap - ERR
    echo "collect    $col (pushes the results to cluster-runs when every job above has ended)"
    squeue -u "$(id -un)" -o "%.10i %.28j %.9T %.10l %.6C %.20R" | head -40
fi
