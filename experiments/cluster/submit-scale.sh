#!/usr/bin/env bash
# Submit the scale series (experiments/cluster/scale.sh) as plain batch jobs, from a login node of
# the SoC cluster in the repository's checkout, and return: nothing of it stays on the login
# node. The jobs, chained by dependencies (5 Dec 2026: few and long, within the user's 32 submitted
# jobs, and none asking for more than MAX_CPUS):
#   build                 every application at every count (normal partition, one node), only when
#                         some binary is missing and no build job (BUILD_JOB) is still queued
#   runs                  every application in turn on 2 xcni nodes of RUN_TASKS threads each (the
#                         tracer and replay library built first at the pinned commit)
#   analyse               AMG's on one xcnf node (1 TB), the others' in turn on another
#   replays               every sample in turn on 2 xcni nodes, after both analyses
#   step 3 on four nodes  NPB MG at 32 ranks and HYPRE at 8, the campaign's protocol (docs/cluster.md, "Runs")
#   collect               after all of them: experiments/cluster/collect.sh keeps every job's CSVs in
#                         experiments/results/cluster/ and pushes them to the branch cluster-runs
# Ranks are in blocks of np / 2 a node; a node with more ranks than the job's threads there places
# two on each (256 ranks on 2 x 64 threads), as each row's ranks_per_cpu says.
#   APPS     the applications (default "hypre amg lu mg-bug mg-fix")
#   NPS      process counts (default "16 32 64 128 256")
#   RUN_TASKS  threads per node of the runs and replays jobs (default 64: a rank a thread up to 128
#            ranks, two at 256; whole cores, as Slurm allocates them, CORES = RUN_TASKS / 2)
#   MAX_CPUS no job asks for more CPUs (default 224: the QOS's 256 less what the user's other lane holds)
#   BUILD_JOB  a build job submitted earlier: the runs wait for it while it is queued; once it has
#            ended and every binary is there, no build job is submitted
#   STEP3    1 (default): the step-3 runs on four nodes too; 0: not
#   EARLIER  finished jobs whose results collect keeps as well (default: step 3's last three)
#   ANALYSE_TIME  an analyse job's time limit (default 1-00:00:00; partition long allows 3 days)
#   RUNS_FROM  analyse (and replay) traces an earlier runs job kept, with no build and no runs:
#            "<runs job>:<counts>[:<replayed counts>] ...", e.g. "1218801:64,128:128 1225327:256";
#            each entry is one analyse job of APPS (one application) at those counts, and a replays
#            job at the replayed ones (default: all of them; "-": none). Implies STEP3=0, and
#            collect keeps no earlier jobs unless EARLIER_RUNS_FROM names them
#   PIN      1 (default): the jobs run from a worktree pinned at the checkout's HEAD (pin.sh), so
#            that every row of the series names one commit; 0: from the checkout itself
#   CLEAN    1: remove each kept trace once nothing of the series needs it (after its analysis
#            when it has no replays, after its replays otherwise); 0 (default): keep them
#   ANALYSE_FAMILY  the node family of the analyse jobs (default xcnf: 1 TB, the most memory the
#            probe of 28 Nov 2026 found)
#   DRY      1: print the sbatch commands, submit nothing (no --test-only checks either)
#   EMULATE  1: the same chain on the two-node emulation (experiments/cluster/emulate/), at 4 and 8
#            ranks on class S, with small jobs, the image's MPICH, and collect without git
# usage: experiments/cluster/submit-scale.sh        (from the repository root on xlogin)
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$R"
APPS="${APPS:-hypre amg lu mg-bug mg-fix}"
export NPS="${NPS:-16 32 64 128 256}"
STEP3="${STEP3:-1}"
EARLIER="${EARLIER-1218019 1218021 1218022}"      # (set and empty: none)
[ -z "${RUNS_FROM:-}" ] || { STEP3=0; EARLIER="${EARLIER_RUNS_FROM:-}"; }
export MACHINE=soc-cluster RUNTIME=native LAUNCHER=mpirun CLEAN="${CLEAN:-0}"
unset STRETTO_COMMIT        # every job names the commit of the code it runs
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "submit-scale.sh: the checkout has changes; commit or stash them" >&2; exit 1; }
[ "${EMULATE:-0}" = 1 ] || [ "${DRY:-0}" = 1 ] || [ "$(git rev-parse --abbrev-ref HEAD)" = cluster-runs ] \
    || { echo "submit-scale.sh: check out the branch cluster-runs first (collect.sh pushes there)" >&2; exit 1; }
mkdir -p build/cluster
source experiments/cluster/pin.sh
pin_worktree
B="$W/experiments/cluster/slurm.sbatch"
ids=()
sub() {   # sub <name> <environment...> -- <sbatch options...>: submit, print, remember the id
    local name=$1; shift
    local envs=()
    while [ "$1" != -- ]; do envs+=("$1"); shift; done; shift
    if [ "${DRY:-0}" = 1 ]; then
        echo "(cd $W && env ${envs[*]} sbatch -J $name $* $B)" >&2
        echo "<$name>"
    else
        # a job whose dependency can no longer be met (its build failed) is cancelled, not left
        # pending, so that collect, after all of them, still runs; the job's directory is the
        # pinned worktree, whose job.sh it runs
        (cd "$W" && env "${envs[@]}" sbatch --parsable --kill-on-invalid-dep=yes -J "$name" "$@" "$B")
    fi
}
# the jobs' shapes; every one is checked with sbatch --test-only before anything is submitted
O_BUILD=(-p normal -N 1 --ntasks-per-node 4 -c 8 --mem 64G -t 01:30:00)   # modules.sh runs a 3-rank check
# RUN_TASKS threads of two xcni nodes; --exclusive is not permitted for users, and DefMemPerCPU
# times the tasks may be less than a run needs, hence --mem
RUN_TASKS="${RUN_TASKS:-64}"; MAX_CPUS="${MAX_CPUS:-224}"; export CORES="${CORES:-$(( RUN_TASKS / 2 ))}"
[ $(( 2 * RUN_TASKS )) -le "$MAX_CPUS" ] || { echo "submit-scale.sh: 2 x $RUN_TASKS CPUs exceed MAX_CPUS=$MAX_CPUS" >&2; exit 1; }
O_RUNS=(-p long -N 2 --ntasks-per-node "$RUN_TASKS" --mem 200G -t 1-00:00:00)
O_ANALYSE=(-p long -C "${ANALYSE_FAMILY:-xcnf}" -N 1 --ntasks-per-node 1 -c 4)
# an analysis is one process: its memory by application, from E11b's peaks at 256 ranks (LU 102 GB,
# HYPRE 0.7 GB; MG 1.1 GB at 128; AMG 24.6 GB at 128, unmeasured above), with room to spare. The
# partition grants CPUs by memory, and --mem 500G held 64 of them for one process.
# AMG's 24 GB at 128 ranks grew about 2.6-fold a doubling from 32 ranks: 160 GB covers 256
analyse_mem() { [ "${EMULATE:-0}" = 1 ] && return; case $1 in lu|amg) echo 160G;; *) echo 32G;; esac; }
# an analyse job's limit and each analysis's (ANALYSE_TIME, ANALYSE_TIMEOUT override them): AMG's
# took 7 423 s at 128 ranks (commit 4a3e383) and grew about 5-fold a doubling, so about 10 h at
# 256; the others took at most 1.6 h at 256 (commit 7069be4)
analyse_time() { [ "${EMULATE:-0}" = 1 ] && echo 01:00:00 && return
                 case $1 in amg) echo "${ANALYSE_TIME:-2-12:00:00}";; *) echo "${ANALYSE_TIME:-1-00:00:00}";; esac; }
analyse_timeout() { case $1 in amg) echo "${ANALYSE_TIMEOUT:-86400}";; *) echo "${ANALYSE_TIMEOUT:-21600}";; esac; }
O_REPLAYS=(-p long -N 2 --ntasks-per-node "$RUN_TASKS" --mem 200G -t 2-12:00:00)   # each trace is loaded again
O_S3MG=(-N 4 --ntasks-per-node 8 --mem-per-cpu 2G -t 02:30:00)
O_S3HY=(-p long -N 4 --ntasks-per-node 2 --mem-per-cpu 2G -t 08:00:00)
O_COLLECT=(-p normal -N 1 -n 1 -c 1 --mem 4G -t 00:30:00)
if [ "${EMULATE:-0}" = 1 ]; then
    pre="$R/build/cluster-emulate/mpich-prefix"; mkdir -p "$pre/bin"
    for w in mpicc.mpich mpicxx.mpich mpifort.mpich mpichversion; do ln -sf "/usr/bin/$w" "$pre/bin/$w"; done
    export NPS="4 8" CLASS=S CORES=1 MPICH_PREFIX="$pre" NET=eth0 LOCAL=/scratch MACHINE=emulation SAMPLE=4 COLLECT_NO_GIT=1
    EARLIER=""; STEP3=0
    # (a node of the emulation has 8 CPUs by default, or what run.sh's NCPUS gave it; the runs take half
    # of them, as 64 of an xcni node's 128, so that 8 ranks go two to a CPU)
    ncpu=$(sinfo -h -o %c 2> /dev/null | sort -n | head -1); ncpu=${ncpu:-8}
    O_BUILD=(-N 1 --ntasks-per-node 4 -t 01:00:00); O_RUNS=(-N 2 --ntasks-per-node $(( ncpu / 2 )) -t 01:00:00)
    O_ANALYSE=(-N 1 --ntasks-per-node 1); O_REPLAYS=(-N 2 --ntasks-per-node $(( ncpu / 2 )) -t 01:00:00)
    O_COLLECT=(-N 1 -n 1 -t 00:10:00)
fi
if [ "${DRY:-0}" != 1 ]; then
    for shape in O_BUILD O_RUNS O_ANALYSE O_REPLAYS O_COLLECT $( [ "$STEP3" = 1 ] && echo O_S3MG O_S3HY); do
        declare -n o=$shape
        opts=("${o[@]}"); [ "$shape" = O_ANALYSE ] && opts+=(-t "$(analyse_time amg)")
        sbatch --test-only "${opts[@]}" --wrap true > /dev/null 2>&1 \
            || { echo "submit-scale.sh: the cluster refuses the $shape job's options: ${opts[*]}" >&2
                 sbatch --test-only "${opts[@]}" --wrap true; exit 1; }
    done
    # a refusal half-way cancels what was submitted before it
    trap '[ ${#ids[@]} -gt 0 ] && scancel "${ids[@]}"; echo "submit-scale.sh: failed; cancelled ${ids[*]:-nothing}" >&2' ERR
fi
if [ -n "${RUNS_FROM:-}" ]; then
    set -- $APPS
    [ $# = 1 ] || { echo "submit-scale.sh: RUNS_FROM takes one application in APPS" >&2; exit 1; }
    app=$1; mem="${ANALYSE_MEM:-$(analyse_mem "$app")}"
    for entry in $RUNS_FROM; do
        IFS=: read -r runs nps rnps <<< "$entry"
        nps=${nps//,/ }; rnps=${rnps:-$nps}; rnps=${rnps//,/ }
        [ -d "$R/build/cluster/$runs" ] || { echo "submit-scale.sh: no build/cluster/$runs to analyse" >&2; exit 1; }
        an=$(sub "stretto-scale-$app-analyse" APP="$app" NPS="$nps" STEPS="setup scaleanalyse" ANALYSE_TIMEOUT="$(analyse_timeout "$app")" \
             FROM="$R/build/cluster/$runs" -- "${O_ANALYSE[@]}" -t "$(analyse_time "$app")" ${mem:+--mem "$mem"})
        ids+=("$an")
        if [ "$rnps" = - ]; then printf '%-10s from %s at %s: analyse %s\n' "$app" "$runs" "$nps" "$an"; continue; fi
        rep=$(sub "stretto-scale-$app-replays" APP="$app" NPS="$rnps" STEPS="setup scalereplays" \
              FROM="$R/build/cluster/$runs" PLAN="$R/build/cluster/$an" -- "${O_REPLAYS[@]}" --dependency=afterany:"$an")
        ids+=("$rep"); printf '%-10s from %s at %s: analyse %s, replays %s at %s\n' "$app" "$runs" "$nps" "$an" "$rep" "$rnps"
    done
    APPS=""
else
    # the applications' binaries on the shared home: a build job only for what is missing
    source experiments/cluster/scale.sh
    built=1
    for app in $APPS; do for np in $NPS; do scale_app "$app" "$np" 2> /dev/null || built=0; done; done
    build=""; after=()
    if [ "$built" = 1 ]; then
        echo "build      none: every application is built"
    elif [ -n "${BUILD_JOB:-}" ] && [ -n "$(squeue -h -j "$BUILD_JOB" -o %i 2> /dev/null)" ]; then
        after=(--dependency=afterok:"$BUILD_JOB"); echo "build      $BUILD_JOB (queued already)"
    else
        build=$(sub stretto-scale-build STEPS="setup scalebuild" -- "${O_BUILD[@]}")
        ids+=("$build"); after=(--dependency=afterok:"$build"); echo "build      $build"
    fi
    # one runs job: the tracer and replay library at the pinned commit, then every application
    runs=$(sub stretto-scale-runs APPS="$APPS" STEPS="setup build scaleruns" RUNS=5 -- "${O_RUNS[@]}" "${after[@]}")
    ids+=("$runs"); echo "runs       $runs ($APPS)"
    # two analyse jobs: AMG's, the longest by far, on a node of its own; the others in turn
    big=""; rest=""
    for app in $APPS; do if [ "$app" = amg ]; then big=amg; else rest="$rest $app"; fi; done
    ans=()
    for group in "$big" "${rest# }"; do
        [ -n "$group" ] || continue
        mem=0; to=0
        for app in $group; do
            m=$(analyse_mem "$app"); m=${m%G}
            if [ "${m:-0}" -gt "$mem" ]; then mem=$m; fi
            if [ "$(analyse_timeout "$app")" -gt "$to" ]; then to=$(analyse_timeout "$app"); fi
        done
        t=$(analyse_time "$( [ "$group" = amg ] && echo amg || echo lu)")
        mem="${ANALYSE_MEM:-$( [ "$mem" -gt 0 ] && echo "${mem}G" || true)}"
        name=stretto-scale-analyse; [ "$group" = amg ] && name=stretto-scale-amg-analyse
        an=$(sub "$name" APPS="$group" STEPS="setup scaleanalyse" FROM="$R/build/cluster/$runs" ANALYSE_TIMEOUT="$to" \
             -- "${O_ANALYSE[@]}" -t "$t" ${mem:+--mem "$mem"} --dependency=afterany:"$runs")
        ids+=("$an"); ans+=("$an"); echo "analyse    $an ($group)"
    done
    # one replays job after both analyses; NPB LU and MG 3.3.1 have no alternatives to replay
    rapps=""
    for app in hypre mg-bug amg; do case " $APPS " in *" $app "*) rapps="$rapps $app";; esac; done
    if [ -n "$rapps" ]; then
        plans=""; for an in "${ans[@]}"; do plans="$plans $R/build/cluster/$an"; done
        rep=$(sub stretto-scale-replays APPS="${rapps# }" STEPS="setup scalereplays" FROM="$R/build/cluster/$runs" \
              PLAN="${plans# }" -- "${O_REPLAYS[@]}" --dependency=afterany:"$(IFS=:; echo "${ans[*]}")")
        ids+=("$rep"); echo "replays    $rep (${rapps# })"
    fi
fi
if [ "$STEP3" = 1 ]; then
    mg=$(sub stretto-s3-mg32x4 STEPS="setup calibrate subjects" SUBJECTS="npbmg:np32" RUNS=5 REPLAYS=10 \
         -- "${O_S3MG[@]}" ${build:+--dependency=afterok:"$build"})
    ids+=("$mg")
    hy=$(sub stretto-s3-hypre-x4 STEPS="setup calibrate subjects" SUBJECTS="hypre:np8 hypre3:np8" RUNS=5 REPLAYS=10 \
         -- "${O_S3HY[@]}" ${build:+--dependency=afterok:"$build"})
    ids+=("$hy"); echo "step 3     $mg $hy"
fi
deps=$(IFS=:; echo "${ids[*]}")
if [ "${DRY:-0}" = 1 ]; then
    echo "sbatch -J stretto-collect ${O_COLLECT[*]} --dependency=afterany:$deps experiments/cluster/collect.sh $EARLIER ${ids[*]}" >&2
else
    col=$(sbatch --parsable --kill-on-invalid-dep=yes -J stretto-collect "${O_COLLECT[@]}" --dependency=afterany:"$deps" \
          -o build/cluster/slurm-%j.out --wrap "experiments/cluster/collect.sh $EARLIER ${ids[*]}")
    trap - ERR      # everything is submitted: nothing after this cancels it
    echo "collect    $col (pushes the results to cluster-runs when every job above has ended)"
    squeue -u "$(id -un)" -o "%.10i %.28j %.9T %.10l %.20R" | head -40
fi
