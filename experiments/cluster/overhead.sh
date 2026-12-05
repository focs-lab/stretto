# The tracer's cost across nodes (series S1 and S2 of 5 Dec 2026), sourced by
# experiments/cluster/job.sh, whose steps these are; submitted by experiments/cluster/
# submit-overhead.sh. Every traced run's trace is written to the nodes' local disks, measured
# there (bytes and records) and removed: these series keep no trace.
#
# S1, the tracer's cost per call: OSU micro-benchmarks 7.5.3 (from the release tarball, its sha256
# checked), plain and traced, interleaved run by run:
#   osubuild   OSU for each library of OSU_MPIS (default openmpi) under third_party/apps/osu/<mpi>
#   osuruns    osu_latency, osu_bw, osu_mbw_mr and osu_allreduce at 2 ranks on one node and on two,
#              osu_mbw_mr (multi-pair bandwidth and message rate, each pair across the nodes) and
#              osu_allreduce at 128 and 256 ranks, OSU_REPS (10) repetitions of each, messages up
#              to OSU_MAX (1 MiB); the tables of every run in OUT/osu/<case>.csv (osu_table.py)
# S2, the overhead on applications, weak and strong scaling:
#   ovbuild    NPB 3.4.3 LU, MG and CG at the classes of OV_CLASSES (C) and OV_BIG_CLASS (D) with
#              the MPICH wrappers, HYPRE 2.10.1 (ij) and AMG, unless built
#   ovruns     per application of OV_APP and count of NPS (16 32 64 128 256): RUNS (5) plain and
#              RUNS traced runs, interleaved, in blocks of np / nodes ranks per node, each rank
#              on a core of its own up to OV_CORES ranks a node (the job's whole cores), on a
#              hardware thread beyond; the wall time, the program's own timed sections (NPB's
#              "Time in seconds", hypre's "wall clock time" of setup and solve) and the trace's
#              size (OUT/<app>-np<N>[-<class>]/runs.csv), and the cores each node gave the job
#              (OUT/cpusets.csv)
#   OV_APP     npb-lu, npb-mg, npb-cg (strong scaling: one problem, class C at every count, class
#              D at OV_BIG_NPS too), ij (HYPRE 2.10.1's ij driver, BoomerAMG-PCG, OV_IJ^3 points a
#              rank: weak scaling), amg (AMG, OV_AMG^3 points a rank, one OpenMP thread: weak)

OSU_VERSION=7.5.3
OSU_SHA256=ab7f970659e14c9246f3eac43828573f519eabf34fff9734e6f831a862caea6b   # the archive of 3 Nov 2026
OSU_URL="https://mvapich.cse.ohio-state.edu/download/mvapich/osu-micro-benchmarks-$OSU_VERSION.tar.gz"

osu_dir() { echo "$R/third_party/apps/osu/$1/osu-micro-benchmarks-$OSU_VERSION"; }

step_osubuild() {
    local m d cc
    mkdir -p "$R/third_party/apps/osu"
    (cd "$R/third_party/apps/osu" \
        && { [ -f "osu-micro-benchmarks-$OSU_VERSION.tar.gz" ] || curl -sSfL -o "osu-micro-benchmarks-$OSU_VERSION.tar.gz" "$OSU_URL"; } \
        && echo "$OSU_SHA256  osu-micro-benchmarks-$OSU_VERSION.tar.gz" | sha256sum -c -)
    for m in ${OSU_MPIS:-openmpi}; do
        d=$(osu_dir "$m")
        [ -x "$d/c/mpi/collective/blocking/osu_allreduce" ] && { echo "OSU built in $d"; continue; }
        mkdir -p "$(dirname "$d")"
        tar xzf "$R/third_party/apps/osu/osu-micro-benchmarks-$OSU_VERSION.tar.gz" -C "$(dirname "$d")"
        cc=/usr/bin/mpicc.openmpi; [ "$m" = mpich ] && cc="$MPICH_PREFIX/bin/mpicc.mpich"
        (cd "$d" && ./configure -q CC="$cc" CXX="${cc/mpicc/mpicxx}" > build.log 2>&1 \
            && make -s -j"$MAKE_JOBS" >> build.log 2>&1) || { tail -20 "$d/build.log"; return 1; }
        ls "$d/c/mpi/pt2pt/standard/osu_latency" "$d/c/mpi/collective/blocking/osu_allreduce"
    done
}

osu_case() {   # osu_case <mpi> <bench> <np> <map> <bind>: OSU_REPS plain and traced runs, interleaved
    local m=$1 b=$2 np=$3 map=$4 bind=$5 exe sub where i
    case $b in allreduce) sub=collective/blocking;; *) sub=pt2pt/standard;; esac
    exe="$(osu_dir "$m")/c/mpi/$sub/osu_$b"
    where=$map; [ "$np" = 2 ] && { [ "$map" = slot ] && where=node1 || where=nodes2; }
    local name="osu-$b-np$np-$where-$m"
    for i in $(seq 1 "${OSU_REPS:-10}"); do
        for tool in plain traced; do
            "${J[@]}" run --out "$OUT" --name "$name" --tool $tool --np "$np" --mpi "$m" --runs 1 --first "$i" \
                --timeout "${TIMEOUT:-1200}" --map "$map" --bind "$bind" --keep-traces -1 \
                --ok '(?m)^ *[0-9]+ +[0-9.]+' -- "$exe" -m "1:${OSU_MAX:-1048576}" || true
        done
    done
    "$PYTHON" "$R/experiments/cluster/osu_table.py" --out "$OUT/osu/$name.csv" --case "$name" --bench "$b" \
        --where "$where" "$OUT/$name" || true
}

step_osuruns() {
    local m b np bind
    for m in ${OSU_MPIS:-openmpi}; do
        for b in latency bw mbw_mr allreduce; do
            osu_case "$m" "$b" 2 slot core          # both ranks on the first node
            osu_case "$m" "$b" 2 node core          # one on each of two nodes
        done
        for np in ${OSU_NPS:-128 256}; do
            bind=$(scale_bind "$OUT" "$np")
            for b in mbw_mr allreduce; do osu_case "$m" "$b" "$np" block "$bind"; done
        done
    done
}

ov_app() {   # ov_app <app> <np> <class>: sets MPI, CWD, CMD, OK and TIMED
    local p
    p=$("$PYTHON" -c 'import sys; sys.path.insert(0, sys.argv[1]); import scaled; print(*scaled.grid3(int(sys.argv[2])))' \
        "$R/experiments/cluster" "$2") || return 1
    local px py pz; read -r px py pz <<< "$p"
    TIMED='wall clock time *= *([0-9.eE+-]+) *seconds'; OK='Final Relative Residual Norm'
    case $1 in
        npb-*) MPI=mpich; CWD="$R/third_party/apps/NPB-mpich/NPB3.4-MPI/bin"; CMD=("$CWD/${1#npb-}.$3.x")
               TIMED='Time in seconds *= *([0-9.eE+-]+)'; OK='Verification *= *SUCCESSFUL';;
        ij) local hypre="$R/third_party/apps/hypre/hypre-2.10.1" n="${OV_IJ:-40}"
            [ -f "$hypre/configure" ] || hypre="$hypre/src"
            MPI=mpich; CWD="$hypre/test"
            CMD=("$CWD/ij" -solver 1 -P "$px" "$py" "$pz" -n $((n * px)) $((n * py)) $((n * pz)));;
        amg) local n="${OV_AMG:-48}"
             MPI=openmpi; CWD="$R/study/apps/AMG/test"; CMD=("$CWD/amg" -P "$px" "$py" "$pz" -n "$n" "$n" "$n" -problem 1);;
        *) echo "overhead.sh: unknown application $1" >&2; return 1;;
    esac
    [ -x "${CMD[0]}" ] || { echo "overhead.sh: ${CMD[0]} is not built (STEPS=ovbuild)" >&2; return 1; }
}

ov_classes() {   # ov_classes <app> <np>: the NPB classes of that count, "-" for the others
    case $1 in
        npb-*) echo "${OV_CLASSES:-C}"; case " ${OV_BIG_NPS:-256} " in *" $2 "*) echo "${OV_BIG_CLASS:-D}";; esac;;
        *) echo -;;
    esac
}

step_ovbuild() {
    [ -x "$MPICH_PREFIX/bin/mpicc.mpich" ] || PREFIX="$MPICH_PREFIX" experiments/cluster/mpich.sh
    step_build
    local hypre="$R/third_party/apps/hypre/hypre-2.10.1" c b need=""
    [ -x "$hypre/test/ij" ] || [ -x "$hypre/src/test/ij" ] || (SUBJECTS="hypre:np8"; step_buildsubjects)
    [ -x "$R/study/apps/AMG/test/amg" ] || third_party/fetch.sh amg
    for c in ${OV_CLASSES:-C} ${OV_BIG_CLASS:-D}; do
        for b in lu mg cg; do
            [ -x "$R/third_party/apps/NPB-mpich/NPB3.4-MPI/bin/$b.$c.x" ] || need="$need $c"
        done
    done
    need=$(echo $need | tr ' ' '\n' | sort -u | tr '\n' ' ')
    [ -z "${need// }" ] || NPB_MPIS=mpich NPB_BENCHES="lu mg cg" NPB_CLASSES="$need" MPICH_BIN="$MPICH_PREFIX/bin" third_party/fetch.sh npb
    local app np cls
    for app in npb-lu npb-mg npb-cg ij amg; do
        for np in ${NPS:-16 32 64 128 256}; do
            for cls in $(ov_classes "$app" "$np"); do ov_app "$app" "$np" "$cls"; done
        done
    done
    echo "overhead.sh: every application is built"
}

ov_cpusets() {   # the processors each node gave the job: cpus, whole cores, the list (OUT/cpusets.csv)
    (eval "$("${J[@]}" env --out "$OUT")" && /usr/bin/timeout 300 "$STRETTO_MPIRUN" -np "$(job_nodes)" --map-by node \
        --bind-to none "$PYTHON" -c '
import glob, os, socket
cpus = sorted(os.sched_getaffinity(0))
core = {}
for c in cpus:
    t = "/sys/devices/system/cpu/cpu%d/topology/" % c
    key = (open(t + "physical_package_id").read().strip(), open(t + "core_id").read().strip())
    core.setdefault(key, []).append(c)
def threads(c):
    n = 0
    for part in open("/sys/devices/system/cpu/cpu%d/topology/thread_siblings_list" % c).read().strip().split(","):
        lo, _, hi = part.partition("-")
        n += int(hi or lo) - int(lo) + 1
    return n
whole = sum(1 for v in core.values() if len(v) == threads(v[0]))
print("%s,%d,%d,%d,%s" % (socket.gethostname().split(".")[0], len(cpus), len(core), whole, " ".join(map(str, cpus))))
') > "$OUT/cpusets.part" 2>&1 && { echo "node,cpus,cores,whole_cores,list"; sort "$OUT/cpusets.part"; } > "$OUT/cpusets.csv"
    rm -f "$OUT/cpusets.part"
    cat "$OUT/cpusets.csv" 2> /dev/null || echo "overhead.sh: the nodes' processors were not read"
}

job_nodes() { "$PYTHON" -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["nodes"]))' "$OUT/job.json"; }

step_ovruns() {
    local np cls name bind i ppn
    ov_cpusets
    for np in ${NPS:-16 32 64 128 256}; do
        ppn=$(( (np + $(job_nodes) - 1) / $(job_nodes) ))
        bind=core; [ "$ppn" -gt "${OV_CORES:-32}" ] && bind=hwthread
        for cls in $(ov_classes "$OV_APP" "$np"); do
            ov_app "$OV_APP" "$np" "$cls" || continue
            name="$OV_APP-np$np"; [ "$cls" = - ] || name="$name-$cls"
            for i in $(seq 1 "${RUNS:-5}"); do
                for tool in plain traced; do
                    "${J[@]}" run --out "$OUT" --name "$name" --tool $tool --np "$np" --mpi "$MPI" --runs 1 --first "$i" \
                        --timeout "${TIMEOUT:-1800}" --map block --bind "$bind" --cwd "$CWD" --keep-traces -1 \
                        --ok "$OK" --timed "$TIMED" --env OMP_NUM_THREADS=1 -- "${CMD[@]}" || true
                done
            done
        done
    done
}
