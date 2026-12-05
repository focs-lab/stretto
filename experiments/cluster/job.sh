#!/usr/bin/env bash
# The steps of one multi-node job, on the first node of a Slurm allocation (slurm.sbatch). Every
# step is experiments/cluster/job.py; ranks start through Slurm only (the compute nodes take no
# ssh). The unknowns of the cluster are parameters:
#   LAUNCHER srun (default): srun --mpi=$PMI for every rank (experiments/cluster/srun-mpirun);
#            mpirun: the MPI's own mpirun inside the allocation, which starts its daemons with
#            srun (RUNTIME=native only: an mpirun inside the image has no srun)
#   PMI      pmix (default) or pmi2: srun's --mpi (srun --mpi=list shows the cluster's). The
#            image's MPICH speaks PMIx only, so with pmi2 its steps are left out; its Open MPI
#            did not start under pmi2 either in the emulation (docs/cluster.md)
#   MPIS     the libraries of the bimpl and idioms steps (default "openmpi mpich")
#   RUNTIME  apptainer (default): every rank runs inside SIF (apptainer exec; Singularity's
#            singularity exec takes the same options: APPTAINER=singularity); native: the system's
#            Open MPI and the image's MPICH unpacked by experiments/cluster/mpich.sh (MPICH_PREFIX),
#            built by experiments/cluster/modules.sh
#   MPICH_PREFIX  native: mpich.sh's PREFIX (default ~/opt/mpich-4.2.0-ubuntu)
#   SIF      the image (default build/sif/stretto-exp_24.04.sif)
#   BINDS    what the image needs bound besides $HOME and the working directory, comma-separated
#            (default: the repository, OUT and LOCAL)
#   PYTHON   the harness's Python, outside the image: 3.10 or later (default python3; a module)
#   OUT      the job's output directory on the shared file system (default build/cluster/<job id>);
#            the shared home has no backup: copy OUT out after the job
#   LOCAL    a node-local directory for the traces (default: TMPDIR as the job started, else /tmp)
#   NET      the network interface or subnet of MPI's traffic between the nodes, if any (ib0, eth0,
#            192.168.48.0/21: slurm.sbatch's default on the SoC cluster)
#   MACHINE  the cluster's name, written into every row (rows.py host)
#   STEPS    the steps (default "setup bimpl idioms"): build (tracer, replay library, idioms, both
#            libraries, inside the image or with the modules), buildtools (natively, both libraries:
#            NINJA's libraries, experiments/ninja/build.sh, into the tree's third_party/ninja, and
#            MUST 1.11.2, experiments/cluster/must.sh, into MUST_PREFIX; each only when missing),
#            buildsubjects (the subjects of
#            SUBJECTS, experiments/protocol/build_subjects.sh), setup, bimpl, idioms (three idioms,
#            both libraries: plain, traced, analysed, replayed), prereq (NINJA's learning runs and
#            MUST's warm-up of each configuration of SUBJECTS that TOOLS needs, job.py
#            protocol-prereq), calibrate (the campaign's timeout
#            calibration of each configuration of SUBJECTS: CAL_RUNS runs of the fixed version per
#            tool setting, RULE.md Section 2.1), subjects (the campaign's subjects of SUBJECTS
#            through experiments/protocol/run.py and replays.py at the calibrated T; their builds
#            must exist), scaleruns, scaleanalyse, scalereplays (the scale series of APP,
#            experiments/cluster/scale.sh), osubuild, osuruns, ovbuild, ovruns (the tracer's cost,
#            experiments/cluster/overhead.sh), scaledbuild (what the configurations of
#            experiments/cluster/scaled.py need: STRETTO_SCALED)
#   DEFER    1: the subjects step leaves every traced run's analysis for later (run.py
#            --defer-analysis) and runs them all, in parallel on every node of the job, before the
#            replays (job.py protocol-analyses; ANALYSIS_WEIGHT tasks' memory each, default 1)
#   SUBJECTS "subject:config ..." for the buildsubjects, calibrate and subjects steps (default
#            "npbmg:np16 hypre:np8")
#   TOOLS    the protocol's tool settings, tool:setting (default "plain:- delays:D50 stretto:traced",
#            the ones that need no build of their own); NINJA's and MUST's (ninja:random, ninja:system,
#            ninja:app, ninja:nonoise, ninja:random-1.2s, must:1.11.2) after the buildtools step.
#            NINJA's no-noise check runs NONOISE_RUNS times (RULE.md 2.4, default 10), the others
#            RUNS; the replays run only with stretto:traced among TOOLS
#   MUST_PREFIX  MUST's native installs, MUST_PREFIX/<mpi> (default $HOME/opt/must-1.11.2)
#   RUNS     runs per tool and configuration (default 5); REPLAYS replays per configuration (default
#            10; 0: every alternative replays.py enumerates, a sample of at most 40)
#   CAL_RUNS calibration runs per tool setting (default 10); CAL_CAP a calibration run's limit
#            (default calibrate.py's 1 800 s); both less only for a smoke test
#   TIMEOUT  a fixed T for every run of the subjects step instead of the calibration's (a smoke test)
#   MAKE_JOBS  the builds' make jobs (default: the job's CPUs per task, else 8)
#   STRETTO_PINNED  the commit the submission pinned (submit-protocol.sh): setup checks that the
#            code that runs is that commit and records it in job.json
# usage: experiments/cluster/job.sh        (from the repository root, inside the allocation)
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$R"
LAUNCHER="${LAUNCHER:-srun}"; PMI="${PMI:-pmix}"; RUNTIME="${RUNTIME:-apptainer}"
APPTAINER="${APPTAINER:-apptainer}"
JOBID="${SLURM_JOB_ID:-$$}"
OUT="${OUT:-$R/build/cluster/$JOBID}"
LOCAL="${LOCAL:-${TMPDIR:-/tmp}}"
SIF="${SIF:-$R/build/sif/stretto-exp_24.04.sif}"
BINDS="${BINDS:-$R,$(dirname "$OUT"),$LOCAL}"
PYTHON="${PYTHON:-python3}"
export MPICH_PREFIX="${MPICH_PREFIX:-$HOME/opt/mpich-4.2.0-ubuntu}"
export MUST_PREFIX="${MUST_PREFIX:-$HOME/opt/must-1.11.2}"
# run.py's MUST (job.py sets run.MUST_ROOT): the native installs, as the image's /opt/must
export STRETTO_MUST_ROOT="$MUST_PREFIX"
RUNS="${RUNS:-5}"; REPLAYS="${REPLAYS:-10}"
SUBJECTS="${SUBJECTS:-npbmg:np16 hypre:np8}"
TOOLS="${TOOLS:-plain:- delays:D50 stretto:traced}"
export MAKE_JOBS="${MAKE_JOBS:-${SLURM_CPUS_PER_TASK:-8}}"
export MACHINE="${MACHINE:-cluster}" PYTHONPATH="$R/analysis"
export STRETTO_COMMIT="${STRETTO_COMMIT:-$("$PYTHON" experiments/provenance.py 2> /dev/null || git rev-parse --short=12 HEAD)}"
mkdir -p "$OUT"
IN=()
if [ "$RUNTIME" = apptainer ]; then
    command -v "$APPTAINER" > /dev/null || { echo "job.sh: no $APPTAINER on this node (module load apptainer?)" >&2; exit 1; }
    IN=("$APPTAINER" exec --bind "$BINDS" "$SIF")
fi
"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10))' \
    || { echo "job.sh: $PYTHON is older than 3.10 (module load python?)" >&2; exit 1; }
J=("$PYTHON" "$R/experiments/cluster/job.py")
MPIS="${MPIS:-openmpi mpich}"; [ "$LAUNCHER" = srun ] && [ "$PMI" = pmi2 ] && MPIS=openmpi

step_build() {
    if [ "$RUNTIME" = apptainer ]; then
        "${IN[@]}" bash -c 'for m in openmpi mpich; do make -s -j8 -C tracer MPI=$m && make -s -j8 -C replay MPI=$m && make -s -j8 -C idioms MPI=$m || exit 1; done'
    else
        # the system's Open MPI, and the image's MPICH from experiments/cluster/mpich.sh
        [ -x "$MPICH_PREFIX/bin/mpicc.mpich" ] || PREFIX="$MPICH_PREFIX" experiments/cluster/mpich.sh
        MPI=openmpi MPICC=/usr/bin/mpicc.openmpi experiments/cluster/modules.sh
        MPI=mpich MPICC="$MPICH_PREFIX/bin/mpicc.mpich" experiments/cluster/modules.sh
    fi
}
step_buildtools() {
    # NINJA and MUST against the system's Open MPI and mpich.sh's MPICH, as the image builds them
    # (docs/cluster.md, "NINJA and MUST without the image"); a container runtime has the image's
    [ "$RUNTIME" = native ] || { echo "job.sh: buildtools is for RUNTIME=native; the image has NINJA's and MUST's builds" >&2; return 1; }
    [ -x "$MPICH_PREFIX/bin/mpicc.mpich" ] || PREFIX="$MPICH_PREFIX" experiments/cluster/mpich.sh
    local m have=1
    for m in openmpi mpich; do [ -f "third_party/ninja/$m/libninja-fixed-all.so" ] || have=0; done
    if [ "$have" = 1 ]; then
        echo "NINJA built in $R/third_party/ninja"
    else
        OPENMPI_BIN=/usr/bin MPICH_BIN="$MPICH_PREFIX/bin" experiments/ninja/build.sh all
    fi
    have=1
    for m in openmpi mpich; do [ -x "$MUST_PREFIX/$m/bin/mustrun" ] || have=0; done
    if [ "$have" = 1 ]; then
        echo "MUST built in $MUST_PREFIX"
    else
        # 8 make jobs, as the image's build: MUST's prebuilt layouts compile large generated sources,
        # and 16 at once outgrew 40 GB in a test
        PREFIX="$MUST_PREFIX" JOBS=8 experiments/cluster/must.sh
    fi
}
step_buildsubjects() {
    # the subjects of SUBJECTS by the campaign's own fetch and build steps, into third_party/apps/
    local names
    names="$(for sc in $SUBJECTS; do echo "${sc%%:*}"; done | sort -u | tr '\n' ' ')"
    # (build_subjects.sh reads SUBJECTS and STEPS, which here hold this job's pairs and steps)
    if [ -L third_party/apps ]; then
        # a pinned worktree (submit-protocol.sh) shares the checkout's builds: they are made at
        # their real paths, which outlive the worktree they were made from
        local apps
        apps="$(cd third_party/apps && pwd -P)"
        export HYPRE_DIR="$apps/hypre" HYPRE3_DIR="$apps/hypre3" PETSC_SRC_DIR="$apps/petsc" NPB_MG_DIR="$apps/npb-mg" \
            DEALII_DIR="$apps/dealii" DEALII8929_DIR="$apps/dealii8929" CABANA_DIR="$apps/cabana" STEMPY_DIR="$apps/stempy" \
            MFEM332_DIR="$apps/mfem332" LAMMPS_DIR="$apps/lammps" SLU_DIR="$apps/superlu3d" QE_DIR="$apps/qeelph"
    fi
    if [ "$RUNTIME" = apptainer ]; then
        "${IN[@]}" env SUBJECTS="$names" STEPS="fetch build" experiments/protocol/build_subjects.sh
    else
        PATH="$MPICH_PREFIX/bin:$PATH" MPICH_BIN="$MPICH_PREFIX/bin" \
            SUBJECTS="$names" STEPS="fetch build" experiments/protocol/build_subjects.sh
    fi
}
step_prereq() {
    local sc
    for sc in $SUBJECTS; do
        # shellcheck disable=SC2086
        "${J[@]}" protocol-prereq --out "$OUT" --subject "${sc%%:*}" --config "${sc#*:}" ${CAL_CAP:+--cap "$CAL_CAP"} \
            --tools $TOOLS
    done
}
step_calibrate() {
    local sc
    for sc in $SUBJECTS; do
        # shellcheck disable=SC2086
        "${J[@]}" protocol-calibrate --out "$OUT" --subject "${sc%%:*}" --config "${sc#*:}" --runs "${CAL_RUNS:-10}" \
            ${CAL_CAP:+--cap "$CAL_CAP"} --tools $TOOLS
    done
}
step_setup() {
    "${J[@]}" setup --out "$OUT" --launcher "$LAUNCHER" --pmi "$PMI" --runtime "$RUNTIME" --local "$LOCAL" \
        --mpich-prefix "$MPICH_PREFIX" \
        ${NET:+--net "$NET"} $( [ "$RUNTIME" = apptainer ] && echo --sif "$SIF" --binds "$BINDS")
}
step_bimpl() {
    local m
    for m in $MPIS; do "${J[@]}" bimpl --out "$OUT" --mpi "$m"; done
}
step_idioms() {
    local m n d exe name
    for m in $MPIS; do
        for n in 01 04 05; do
            d="$(ls -d "$R"/idioms/"$n"_*)"; exe="$d/bin/$m/main"; name="idiom$n-$m"
            "${J[@]}" run --out "$OUT" --name "$name" --tool plain --np 3 --mpi "$m" --runs "$RUNS" --timeout 60 -- "$exe"
            "${J[@]}" run --out "$OUT" --name "$name" --tool traced --np 3 --mpi "$m" --runs "$RUNS" --timeout 60 -- "$exe"
            # with the single-path explorer, as scripts/run_idiom.sh: idiom 04's deadlock is an L1+SP finding
            "${J[@]}" analyse --out "$OUT" --name "$name" --sp
            "${J[@]}" replay --out "$OUT" --name "$name" --mpi "$m" --timeout 30 --all --sp -- "$exe"
        done
    done
}
step_subjects() {
    # every tool setting at the T of the calibrate step (job.py protocol reads it), or TIMEOUT
    local sc s c v i ts
    for sc in $SUBJECTS; do
        s="${sc%%:*}"; c="${sc#*:}"
        for v in bug fix; do
            for i in $(seq 1 "$RUNS"); do
                for ts in $TOOLS; do
                    # NINJA's no-noise check: its own count (RULE.md 2.4)
                    [ "$ts" = ninja:nonoise ] && [ "$i" -gt "${NONOISE_RUNS:-10}" ] && continue
                    "${J[@]}" protocol --out "$OUT" -- --subject "$s" --config "$c" --version $v --tool "${ts%%:*}" \
                        --setting "${ts#*:}" --run "$i" ${TIMEOUT:+--timeout "$TIMEOUT"} \
                        $( [ "${DEFER:-0}" = 1 ] && [ "$ts" = stretto:traced ] && echo --defer-analysis)
                done
            done
        done
        case " $TOOLS " in
            *" stretto:traced "*)
                # deferred analyses (DEFER=1): every traced run's, in parallel on the job's nodes,
                # before the replays need their alternatives
                if [ "${DEFER:-0}" = 1 ]; then
                    "${J[@]}" protocol-analyses --out "$OUT" --subject "$s" --config "$c" --weight "${ANALYSIS_WEIGHT:-1}" \
                        || echo "job.sh: some analyses of $s $c did not complete"
                fi
                "${J[@]}" protocol-replays --out "$OUT" --subject "$s" --config "$c" --max "$REPLAYS" \
                    ${TIMEOUT:+--timeout "$TIMEOUT"};;
        esac
    done
}
step_scaledbuild() {
    # what experiments/cluster/scaled.py's configurations of the subjects in SUBJECTS need beyond
    # the campaign's builds: NPB MG 2.4.1 and 3.3.1 at its classes and counts; SuperLU_DIST's
    # larger matrix, by the campaign's generator, its sha256 checked
    local apps cls m k sha f
    apps="$(mkdir -p third_party/apps && cd third_party/apps && pwd -P)"
    eval "$("$PYTHON" experiments/cluster/scaled.py --build)"
    case " $SUBJECTS " in *" npbmg:"*)
        for cls in $MG_CLASSES; do
            NPB_MG_DIR="$apps/npb-mg" MPICH_BIN="$MPICH_PREFIX/bin" CLASS="$cls" NPS="$SCALED_NPS" \
                experiments/npbmg/run.sh fetch build || return 1
        done;;
    esac
    case " $SUBJECTS " in *" superlu3d:"*)
        read -r f m k sha <<< "$SLU_MATRIX"
        mkdir -p "$apps/superlu3d/mats"
        [ -f "$apps/superlu3d/mats/$f.mtx" ] || "$PYTHON" -I experiments/superlu3d/blkdiag.py "$m" "$k" "$apps/superlu3d/mats/$f.mtx"
        echo "$sha  $apps/superlu3d/mats/$f.mtx" | sha256sum -c - || return 1;;
    esac
}
# the scale series' steps (scaleruns, scaleanalyse, scalereplays) and their parameters
source "$R/experiments/cluster/scale.sh"
# the tracer's cost: OSU micro-benchmarks (osubuild, osuruns) and the applications (ovbuild, ovruns)
source "$R/experiments/cluster/overhead.sh"
for s in ${STEPS:-setup bimpl idioms}; do
    echo "== $s ($(date -u +%FT%TZ))"
    "step_$s"
done
