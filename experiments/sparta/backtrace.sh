#!/usr/bin/env bash
# Where an untraced run of a shipped example waits when Open MPI buffers nothing: the example runs
# with the eager limit forced to 0 payload bytes (as eager.sh), each rank under gdb (the host
# allows ptrace of children only); after WAIT seconds every rank is interrupted, gdb prints its
# stack, and the frames of the code and of MPI are kept. Run inside a container of the image of
# experiments/container/Dockerfile.scan with ptrace allowed, after build.sh:
#   docker run --rm --cap-add SYS_PTRACE --cpuset-cpus 4-11,36-43 --memory 8g \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/sparta/backtrace.sh ablation ablation.3d 4 > backtrace.txt
# Arguments: example directory, input name, ranks. Settings: CODE (sparta), VARIANT (plain),
# WAIT (20), EDIT (a sed -E script applied to the input, as scan.sh).
set -u
ex=${1:?usage: backtrace.sh DIR INPUT NP}; n=${2:?}; np=${3:?}
CODE=${CODE:-sparta}; VARIANT=${VARIANT:-plain}; WAIT=${WAIT:-20}
case $CODE in sparta) S=/h/src/sparta/examples;; spparks) S=/h/src/spparks/examples;;
              liggghts) S=/h/src/LIGGGHTS-PUBLIC/examples/LIGGGHTS/Tutorials_public;; esac
SCREEN=none; [ "$CODE" = liggghts ] && SCREEN=/dev/null   # as eager.sh
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
r=$(mktemp -d); mkdir -p "$r/out"; cp -r "$S/$ex" "$r/$ex"
[ -n "${EDIT:-}" ] && sed -i -E -e "$EDIT" "$r/$ex/in.$n"
exe=$(readlink -f "/h/build/$CODE-$VARIANT/exe")
(cd "$r/$ex" && timeout -k 5 $((WAIT + 60)) /usr/bin/mpirun --bind-to none -np "$np" --mca btl self,tcp \
   --mca btl_tcp_if_include lo --mca btl_tcp_eager_limit 56 --mca btl_self_eager_limit 56 \
   --output-filename "$r/out" gdb -q -batch -ex run -ex bt \
   --args "$exe" -in "in.$n" -log none -screen "$SCREEN") > /dev/null 2>&1 < /dev/null &
sleep "$WAIT"
pkill -INT -f "^$exe -in in.$n"; sleep 20   # gdb prints the stacks, mpirun forwards them
for f in "$r"/out/1/rank.*/stdout; do
  echo "== $(basename "$(dirname "$f")")"
  grep -E '^#' "$f" | grep -E 'PMPI_|MPI_|_NS::' | head -5 | sed 's/0x[0-9a-f]\{16\} in //'
done
pkill -9 -f "^$exe -in"; pkill -9 -x gdb; wait; rm -rf "$r"
