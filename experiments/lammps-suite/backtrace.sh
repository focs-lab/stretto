#!/usr/bin/env bash
# Where an untraced run waits when Open MPI buffers nothing: the example runs with the eager
# limit forced to 0 payload bytes (as eager.sh), each rank under gdb (the host allows ptrace of
# children only); after WAIT seconds every rank is interrupted and gdb prints its stack, then
# the run is stopped. Run inside a container of the image of
# experiments/container/Dockerfile.scan with ptrace allowed, after build.sh:
#   docker run --rm --name bscan-gdb --cap-add SYS_PTRACE --cpuset-cpus 4-11,36-43 --memory 8g \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan:/h -w /h bscan-exp:24.04 \
#     /h/repo/experiments/lammps-suite/backtrace.sh balance balance 2 > backtrace.txt
# Arguments: example directory, input name, ranks. Settings: VARIANT (plain), WAIT (10).
set -u
ex=${1:?usage: backtrace.sh DIR INPUT NP}; n=${2:?}; np=${3:?}
VARIANT=${VARIANT:-plain}; WAIT=${WAIT:-10}
S=/h/src/lammps
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none OMP_NUM_THREADS=1
r=$(mktemp -d); mkdir -p "$r/x" "$r/out"; cp -r "$S/examples/$ex" "$r/x/$ex"; ln -s "$S/potentials" "$r/potentials"
(cd "$r/x/$ex" && timeout -k 5 $((WAIT + 60)) /usr/bin/mpirun --bind-to none -np "$np" --mca btl self,tcp \
   --mca btl_tcp_if_include lo --mca btl_tcp_eager_limit 56 --mca btl_self_eager_limit 56 \
   --output-filename "$r/out" gdb -q -batch -ex run -ex bt \
   --args "/h/build/lammps-$VARIANT/lmp" -in "in.$n" -log none -screen none) > /dev/null 2>&1 < /dev/null &
sleep "$WAIT"
pkill -INT -x lmp; sleep 5
for f in "$r"/out/1/rank.*/stdout; do
  echo "== $(basename "$(dirname "$f")")"
  grep -E '^#' "$f" | grep -E 'RCB|Balance|Grid|main|PMPI|MPI_' | head -6
done
pkill -x lmp; pkill -x gdb; wait; rm -rf "$r"
