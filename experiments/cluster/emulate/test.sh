#!/usr/bin/env bash
# The two-node test, on node1 of experiments/cluster/emulate/run.sh: the cluster's jobs, submitted
# with sbatch to the emulation's Slurm and waited for. Steps:
#   build    tracer, replay library and idioms for both MPI libraries (8 jobs); NPB MG 2.4.1 and
#            3.3.1 at 16 ranks if missing (experiments/npbmg/run.sh)
#   matrix   which launches start a two-node MPI program: srun --mpi=pmix and pmi2 with either
#            library, and Open MPI's mpirun inside the allocation (OUT/launch-matrix.txt)
#   srun     slurm.sbatch with LAUNCHER=srun PMI=pmix RUNTIME=apptainer (the emulation's stand-in,
#            emulate/apptainer): setup and idioms under Open MPI
#   mpirun   slurm.sbatch with LAUNCHER=mpirun RUNTIME=native: setup and idioms under both
#            libraries, and the documented bug NPB MG 2.4.1 at 16 ranks (8 per node, MPICH)
#            through the campaign's run.py and replays.py, at T calibrated on the nodes (3 runs
#            per tool setting)
#   bimpl    the eager limits across the nodes and on one (BIMPL_MPIS, default both libraries),
#            under LAUNCHER=mpirun; each bisection step that hangs waits 10 s, so this is the
#            longest step (about 5 minutes per send path and setting)
#   scale    the scale series (experiments/cluster/scale.sh) at 4 and 8 ranks, NPB class S, two
#            ranks' cores per node so that 8 ranks bind to hardware threads: its build, then per
#            application of APPS (default all) the runs, analysis and replay jobs, as submit-scale.sh
#            chains them; the image's MPICH stands in for mpich.sh's
#   protocol experiments/cluster/submit-protocol.sh's chain with EMULATE=1, as from a login node
#            (the repository must be a git checkout the nodes can read): tools, the subjects'
#            builds where missing, per subject and process count the calibration, counted runs
#            and replays, collect; then each job's tables (experiments/protocol/summary.py)
#   overhead experiments/cluster/submit-overhead.sh's chain (series S1 and S2) with EMULATE=1
#   scale3   experiments/cluster/submit-scale.sh's chain as series S3 submits it (pinned, CLEAN=1)
#   scaled   experiments/cluster/submit-protocol.sh's chain with SCALED=1 (series S4) at small counts
#   tools    the same chain with NINJA's and MUST's columns (TOOLS, default every NINJA mode and MUST
#            1.11.2) on HYPRE 2.10.1 at 4 ranks (EMU_SUBJECTS, EMU_CONFIGS): the native build of
#            NINJA and of MUST (experiments/cluster/must.sh, elfutils' headers from the snapshot, as
#            the nodes have none), the learning runs and MUST's warm-up, the calibration and runs
# Output: OUT (default build/cluster-emulate), under the repository.
# usage: experiments/cluster/emulate/test.sh [build matrix srun mpirun bimpl scale protocol tools]
#        (default: all but scale, protocol and tools)
set -euo pipefail
R="$(cd "$(dirname "$0")/../../.." && pwd)"; cd "$R"
OUT="${OUT:-$R/build/cluster-emulate}"
export STRETTO_COMMIT="${STRETTO_COMMIT:-unknown}" MACHINE="${MACHINE:-emulation}"
mkdir -p "$OUT"

step_build() {
    local m
    for m in openmpi mpich; do
        make -s -j8 -C tracer MPI=$m && make -s -j8 -C replay MPI=$m && make -s -j8 -C idioms MPI=$m
    done
    [ -x third_party/apps/npb-mg/NPB2.4.1/NPB2.4-MPI/bin/mg.S.16 ] || NPS=16 experiments/npbmg/run.sh fetch build
}
step_matrix() {
    local hello="$OUT/hello-mpich" src="$OUT/hello.c"
    cat > "$src" <<'EOF'
#include <mpi.h>
#include <stdio.h>
int main(int c, char **v) {
    int r, n, x;
    MPI_Init(&c, &v);
    MPI_Comm_rank(MPI_COMM_WORLD, &r); MPI_Comm_size(MPI_COMM_WORLD, &n);
    x = r; MPI_Allreduce(MPI_IN_PLACE, &x, 1, MPI_INT, MPI_SUM, MPI_COMM_WORLD);
    if (r == 0) printf("%d ranks, sum %d\n", n, x);
    MPI_Finalize();
    return 0;
}
EOF
    mpicc.mpich -o "$OUT/hello-mpich" "$src"; mpicc.openmpi -o "$OUT/hello-openmpi" "$src"
    sbatch --wait -N 2 --ntasks-per-node=8 -o "$OUT/launch-matrix.txt" --wrap "
        for m in openmpi mpich; do
            for how in 'srun --mpi=pmix' 'srun --mpi=pmi2' '/usr/bin/mpirun.openmpi --mca oob_tcp_if_include eth0 --mca btl_tcp_if_include eth0 -x UCX_NET_DEVICES=eth0'; do
                case \"\$how\" in srun*) where='-N 2 -n 4';; *) where='-np 4 --map-by node';; esac
                out=\$(UCX_NET_DEVICES=eth0 OMPI_MCA_btl_tcp_if_include=eth0 timeout 30 \$how \$where $OUT/hello-\$m 2>&1 | grep -v ORTE_ERROR_LOG | tail -1)
                echo \"\$m | \${how%% --mca*} | \${out:-no output}\"
            done
        done" || true
    cat "$OUT/launch-matrix.txt"
}
submit() {   # submit <name> VAR=VALUE ...: slurm.sbatch with those settings, waited for
    local name="$1"; shift
    env "$@" OUT="$OUT/$name" LOCAL=/scratch NET=eth0 RUNS="${RUNS:-2}" REPLAYS="${REPLAYS:-6}" \
        sbatch --wait -N 2 --ntasks-per-node=8 -o "$OUT/slurm-$name.out" experiments/cluster/slurm.sbatch \
        || echo "test.sh: job $name ended with status $?" >&2
    tail -3 "$OUT/slurm-$name.out"
}
step_srun() {
    : > "$OUT/stand-in.sif"        # the stand-in apptainer runs the command as it is
    submit srun LAUNCHER=srun PMI=pmix RUNTIME=apptainer SIF="$OUT/stand-in.sif" MPIS=openmpi STEPS="build setup idioms"
}
step_mpirun() {
    submit mpirun LAUNCHER=mpirun RUNTIME=native MPIS="openmpi mpich" STEPS="build setup idioms calibrate subjects" \
        SUBJECTS="npbmg:np16" CAL_RUNS=3 CAL_CAP=300
}
chain() {   # chain <submit script> <name>: the script's chain, as from a login node, waited for
    local ids j
    EMULATE=1 "$1" | tee "$OUT/$2-submit.txt"
    # every job id the script printed: "<what> <id>", "<id> <name>", and submit-scale.sh's "runs <id>, ..."
    ids=$( { grep -v '^ranks' "$OUT/$2-submit.txt" | grep -oE '^[a-z0-9-]* *[0-9]+' | grep -oE '[0-9]+$' || true
             grep -oE '(runs|analyse|replays) [0-9]+' "$OUT/$2-submit.txt" | grep -oE '[0-9]+$' || true; } | sort -un | paste -sd,)
    [ -n "$ids" ] || return 1
    echo "$ids" > "$OUT/$2-ids.txt"
    while [ -n "$(squeue -h -j "$ids" -o %i 2> /dev/null)" ]; do sleep 20; done
    for j in ${ids//,/ }; do
        # (the emulation keeps no accounting: each job's last line says how it ended)
        echo "job $j: $(tail -n 1 "build/cluster/slurm-$j.out" 2> /dev/null)"
    done
}
step_overhead() {
    # submit-overhead.sh's chain (S1 and S2 at 2, 4 and 8 ranks), then its tables
    local j
    chain experiments/cluster/submit-overhead.sh overhead
    for j in $(tr , ' ' < "$OUT/overhead-ids.txt"); do
        [ -d "build/cluster/$j" ] || continue
        for f in "build/cluster/$j"/*/runs.csv "build/cluster/$j"/osu/*.csv "build/cluster/$j"/cpusets.csv; do
            [ -f "$f" ] && { echo "== $f"; head -3 "$f"; }
        done
    done
}
step_scale3() {
    # submit-scale.sh's chain as series S3 submits it (pinned, traces removed when done)
    local j
    CLEAN=1 STEP3=0 chain experiments/cluster/submit-scale.sh scale3
    for j in $(tr , ' ' < "$OUT/scale3-ids.txt"); do
        [ -f "build/cluster/$j/scale.csv" ] && tail -n +2 "build/cluster/$j/scale.csv"
        [ -f "build/cluster/$j/job.json" ] && grep -h '"pinned"' "build/cluster/$j/job.json"
    done
    find build/cluster -path '*/traced/run*/trace' -type d | head
}
step_scaled() {
    # submit-protocol.sh's chain with SCALED=1 (series S4) at small counts, then every job's tables
    local j
    SCALED=1 chain experiments/cluster/submit-protocol.sh scaled
    for j in $(tr , ' ' < "$OUT/scaled-ids.txt"); do
        [ -d "build/cluster/$j/protocol/results" ] || continue
        echo "== job $j"; STRETTO_SCALED=1 python3 experiments/protocol/summary.py --results "build/cluster/$j/protocol/results" || true
    done
}
step_protocol() {
    # the chain of submit-protocol.sh, as from a login node, then every job's tables when the queue is empty
    local ids j
    EMULATE=1 experiments/cluster/submit-protocol.sh | tee "$OUT/protocol-submit.txt"
    ids=$(grep -oE '^((tools|buildtools|build|collect) +)?[0-9]+' "$OUT/protocol-submit.txt" | grep -oE '[0-9]+$' | paste -sd,)
    [ -n "$ids" ] || return 1
    while [ -n "$(squeue -h -j "$ids" -o %i 2> /dev/null)" ]; do sleep 20; done
    for j in ${ids//,/ }; do
        # (the emulation keeps no accounting: each job's last line says how it ended)
        echo "job $j: $(tail -n 1 "build/cluster/slurm-$j.out" 2> /dev/null)"
    done
    for j in ${ids//,/ }; do
        [ -d "build/cluster/$j/protocol/results" ] || continue
        echo "== job $j"; python3 experiments/protocol/summary.py --results "build/cluster/$j/protocol/results" || true
    done
}
step_tools() {
    EMU_SUBJECTS="${EMU_SUBJECTS:-hypre}" EMU_CONFIGS="${EMU_CONFIGS:-^np4$}" \
        TOOLS="${TOOLS:-ninja:random ninja:system ninja:app ninja:nonoise must:1.11.2}" step_protocol
}
step_bimpl() {
    submit bimpl LAUNCHER=mpirun RUNTIME=native MPIS="${BIMPL_MPIS:-openmpi mpich}" STEPS="setup bimpl"
}
step_scale() {
    local pre="$OUT/mpich-prefix" w app
    mkdir -p "$pre/bin"
    for w in mpicc.mpich mpicxx.mpich mpifort.mpich mpichversion; do ln -sf "/usr/bin/$w" "$pre/bin/$w"; done
    local c=(LAUNCHER=mpirun RUNTIME=native MPICH_PREFIX="$pre" NPS="4 8" CLASS=S CORES=2)
    submit scale-build "${c[@]}" STEPS="setup scalebuild"
    for app in ${APPS:-hypre amg lu mg-bug mg-fix}; do
        submit "scale-$app" "${c[@]}" APP="$app" STEPS="setup scaleruns"
        submit "scale-$app-analyse" "${c[@]}" APP="$app" STEPS="setup scaleanalyse" FROM="$OUT/scale-$app"
        submit "scale-$app-replays" "${c[@]}" APP="$app" STEPS="setup scalereplays" FROM="$OUT/scale-$app" \
            PLAN="$OUT/scale-$app-analyse" SAMPLE=4
        cat "$OUT/scale-$app-analyse/scale.csv" 2> /dev/null | tail -n +2
    done
}
for s in ${@:-build matrix srun mpirun bimpl}; do
    echo "== $s"
    "step_$s"
done
