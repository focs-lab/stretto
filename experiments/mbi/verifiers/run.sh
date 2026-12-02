#!/usr/bin/env bash
# ISP, CIVL and MPI-SV on MBI's programs of the campaign, each through MBI's own tool script
# (study/apps/MBI/scripts/tools/<tool>.py, MBI.py -c run) in a container of its own.
#
#   run.sh build <tool>              build the tool's image (Dockerfile.<tool>) after a disk check
#   run.sh run <tool> [batches]      run MBI.py on the programs, split into batches, one container each
#   run.sh all [batches]             run the three tools at once, each on its own cores
#   tool: isp | civl | mpisv | mopper | hermes | hermes16 | simian | dampi (the last five: after the campaign, experiments/competitors)
#
# The programs are MBI's selection of the campaign (experiments/selection.py, DEFAULT_SELECT["mbi"]:
# 115 programs), listed in programs.txt; MBI.py's timeout is its default, 300 s per program
# (TIMEOUT). MBI's own batching (-b N/M) leaves one file out of each batch, so every batch is a
# copy of MBI's scripts with its share of the programs, run with -b 1/1. A batch runs alone in its
# container (ISP's scheduler listens on a fixed port, CIVL's script kills every java process).
# Results: $WORK/<tool>/b<k>/logs/<tool>/ (MBI's cache files: <program>_0.txt, .elapsed,
# .timeout) and $WORK/<tool>/run.env (image, version, code commit, cores, timeout);
# collect.py turns them into experiments/results/mbi/verifiers.csv.
#
# Machine rules of the experiment host: cores 8-19 and their siblings 48-59 only, no core files,
# at most 8 build jobs, and the root file system never below MIN_FREE_GB (checked before a build
# and before a run).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
MBI_DIR="${MBI_DIR:-$ROOT/study/apps/MBI}"            # MBI at c065725 (third_party/fetch.sh corpora)
WORK="${WORK:-$ROOT/experiments/results/mbi/verifiers}"
TIMEOUT="${TIMEOUT:-300}"
MIN_FREE_GB="${MIN_FREE_GB:-10}"
JOBS="${JOBS:-8}"
BUILD_CPUS="${BUILD_CPUS:-8-15}"
SIBLING=40                                            # core c and core c+40 share a physical core
PYTHON_ARCHIVE=cpython-3.11.10+20241016-x86_64-unknown-linux-gnu-install_only.tar.gz
PYTHON_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20241016/$PYTHON_ARCHIVE"
PYTHON_SHA256=8b50a442b04724a24c1eebb65a36a0c0e833d35374dbdf9c9470d8a97b164cd9

image() { echo "stretto-mbi-$1:1"; }
need_gb() { case "$1" in isp) echo 2 ;; civl) echo 2 ;; mpisv) echo 1 ;; mopper) echo 2 ;; hermes) echo 4 ;; simian) echo 4 ;; hermes16) echo 3 ;; dampi) echo 3 ;; *) echo "unknown tool $1" >&2; exit 2 ;; esac; }
cores() {   # the physical cores of a tool when the three run at once
    case "$1" in isp) echo "${ISP_CORES:-8 9 10 11}" ;; civl) echo "${CIVL_CORES:-12 13 14 15}" ;;
                 mpisv) echo "${MPISV_CORES:-16 17 18 19}" ;; mopper) echo "${MOPPER_CORES:-10 11 12 13}" ;;
                 hermes) echo "${HERMES_CORES:-14 15 16 17}" ;; simian) echo "${SIMIAN_CORES:-14 15 16 17}" ;;
                 hermes16) echo "${HERMES16_CORES:-10 11 12 13}" ;; dampi) echo "${DAMPI_CORES:-14 15 16 17}" ;; esac
}
mem() { case "$1" in isp) echo 4g ;; civl) echo 8g ;; mpisv) echo 6g ;; mopper) echo 4g ;; hermes) echo 4g ;; simian) echo 4g ;; hermes16) echo 4g ;; dampi) echo 4g ;; esac; }
python_of() { case "$1" in mpisv) echo python3.11 ;; *) echo python3 ;; esac; }
# MPICH 3.2 (the MOPPER image) resolves the container's host name, which --network none leaves
# out of /etc/hosts: such a container is named localhost. MPICH 3.3 (the SIMIAN image) does not
# start without a network interface other than loopback at all ("gethostbyname failed,
# localhost", with MPIR_CVAR_CH3_INTERFACE_HOSTNAME=127.0.0.1 too): its containers get Docker's
# default bridge, and nothing in them reaches out
docker_args() { case "$1" in mopper|hermes|hermes16|dampi) echo "--network none --hostname localhost" ;; simian) echo "--network bridge" ;;
                             *) echo "--network none" ;; esac; }

free_gb() { df -P -BG / | awk 'NR == 2 { sub("G", "", $4); print $4 }'; }
check_disk() {   # check_disk <GB the next step may take>
    local f; f=$(free_gb)
    if [ $((f - $1)) -lt "$MIN_FREE_GB" ]; then
        echo "run.sh: $f GB free on /, and the next step may take $1 GB: below the floor of $MIN_FREE_GB GB" >&2
        exit 1
    fi
}

build() {
    local tool=$1 ctx
    check_disk "$(need_gb "$tool")"
    ctx=$(mktemp -d)
    trap 'rm -rf "$ctx"' RETURN
    cp "$HERE/Dockerfile.$tool" "$ctx/"
    if [ -d "$HERE/$tool" ]; then cp "$HERE/$tool"/* "$ctx/"; fi     # a tool's own files (dampi/)
    if [ "$tool" = mpisv ] || [ "$tool" = mopper ] || [ "$tool" = simian ] || [ "$tool" = hermes16 ] || [ "$tool" = dampi ]; then
        curl -sSfL -o "$ctx/$PYTHON_ARCHIVE" "$PYTHON_URL"
        echo "$PYTHON_SHA256  $ctx/$PYTHON_ARCHIVE" | sha256sum -c -
    fi
    if [ "$tool" = mpisv ]; then
        docker pull -q mpisv/mpi-sv@sha256:5065162d5bd6e92063c8037fe85f21107f72785d48375466f20ae3cf2c677c97
    fi
    # the classic builder honours --cpuset-cpus and --memory; --force-rm leaves no intermediate
    # container, and the one RUN of each Dockerfile no intermediate image
    local old
    old=$(docker image inspect --format '{{.Id}}' "$(image "$tool")" 2>/dev/null || true)
    DOCKER_BUILDKIT=0 docker build --force-rm --cpuset-cpus "$BUILD_CPUS" --memory 24g --build-arg JOBS="$JOBS" \
        -f "$ctx/Dockerfile.$tool" -t "$(image "$tool")" "$ctx"
    # a rebuild leaves its predecessor untagged: remove it (only that image, never another's)
    if [ -n "$old" ] && [ "$old" != "$(docker image inspect --format '{{.Id}}' "$(image "$tool")")" ]; then
        docker rmi "$old" >/dev/null || true
    fi
    df -h / | tail -1
}

stage() {   # stage <dir> <program>...: MBI's driver and scripts, and the given programs
    local dir=$1; shift
    mkdir -p "$dir/gencodes"
    cp "$MBI_DIR/MBI.py" "$dir/"
    cp -r "$MBI_DIR/scripts" "$dir/"
    rm -rf "$dir/scripts/__pycache__" "$dir/scripts/tools/__pycache__"
    # the scripts of the tools MBI does not wrap, registered in the copy of MBI.py the batch runs
    # (MBI.py names its tools in a dictionary; nothing else in it changes)
    local t
    for t in "$HERE"/tools/*.py; do
        t=$(basename "$t" .py)
        cp "$HERE/tools/$t.py" "$dir/scripts/tools/"
        sed -i -e "s/^import tools\.isp\$/import tools.isp\nimport tools.$t/" -e "s/^tools = {/tools = {'$t': tools.$t.Tool(), /" "$dir/MBI.py"
    done
    for p in "$@"; do cp "$MBI_DIR/gencodes/$p.c" "$dir/gencodes/"; done
}

run_tool() {
    local tool=$1 batches=${2:-4} img out k c pids=() progs=()
    img=$(image "$tool")
    check_disk 1
    mapfile -t progs < <(grep -v '^#' "$HERE/programs.txt")
    out="$WORK/$tool"
    if [ -e "$out" ]; then echo "run.sh: $out exists; move it away first" >&2; exit 1; fi
    mkdir -p "$out"
    local cs=($(cores "$tool"))
    if [ "$batches" -gt "${#cs[@]}" ]; then echo "run.sh: $batches batches but ${#cs[@]} cores for $tool" >&2; exit 1; fi
    {
        echo "tool=$tool"
        echo "image=$img $(docker image inspect --format '{{.Id}}' "$img")"
        echo "version=$(docker run --rm --ulimit core=0 --cpuset-cpus "${cs[0]},$((cs[0] + SIBLING))" "$img" cat /MBI-builds/VERSION)"
        echo "commit=$(cat "$ROOT/COMMIT" 2>/dev/null || python3 "$ROOT/experiments/provenance.py")"
        echo "mbi=$(cat "$MBI_DIR/COMMIT" 2>/dev/null || git -C "$MBI_DIR" rev-parse --short HEAD)"
        echo "timeout=$TIMEOUT"
        echo "host=${MACHINE:-$(hostname -s)}"
        echo "started=$(date -u +%FT%TZ)"
    } > "$out/run.env"
    for ((k = 0; k < batches; k++)); do
        local mine=()
        for ((i = k; i < ${#progs[@]}; i += batches)); do mine+=("${progs[$i]}"); done
        stage "$out/b$k" "${mine[@]}"
        c=${cs[$k]}
        echo "cpus=$c,$((c + SIBLING)) batch=b$k programs=${#mine[@]}" >> "$out/run.env"
        # root inside the container: ISP's setup selects MPICH with update-alternatives; the logs
        # are handed back to the caller's user at the end
        docker run --rm --log-driver none --name "mbi-$tool-b$k" --ulimit core=0 --cpuset-cpus "$c,$((c + SIBLING))" \
            --memory "$(mem "$tool")" --memory-swap "$(mem "$tool")" --shm-size 512m $(docker_args "$tool") \
            -v "$out/b$k:/MBI" "$img" bash -c "cd /MBI && $(python_of "$tool") MBI.py -x $tool -c run -t $TIMEOUT > /MBI/run.log 2>&1;
                                                 chown -R $(id -u):$(id -g) /MBI" &
        pids+=($!)
    done
    for p in "${pids[@]}"; do wait "$p" || true; done
    echo "finished=$(date -u +%FT%TZ)" >> "$out/run.env"
}

case "${1:-}" in
    build) build "$2" ;;
    run) run_tool "$2" "${3:-4}" ;;
    all) for t in isp civl mpisv; do run_tool "$t" "${2:-4}" & done; wait ;;
    *) sed -n '2,8p' "$0"; exit 2 ;;
esac
