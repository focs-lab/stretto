#!/usr/bin/env bash
# Where an untraced run of a StarPU MPI test waits when Open MPI's eager limit is forced to EAGER
# payload bytes (TCP on the loopback, as eager.sh): each of the 4 ranks runs under gdb (the host
# allows ptrace of children only); after WAIT seconds every rank is interrupted and gdb prints
# the stacks of its threads, of which the MPI and StarPU-MPI frames are kept. Run inside a
# container of the image built from Dockerfile here, ptrace allowed, after build.sh:
#   docker run --rm --cap-add SYS_PTRACE --cpuset-cpus 0-9,40-49 --memory 8g \
#     --user "$(id -u):$(id -g)" -e HOME=/tmp -v ~/bscan/spu:/h -w /h spu-exp:24.04 \
#     /h/repo/experiments/starpu/backtrace.sh early_request > backtrace.txt
# Settings: TREE (spu-openmpi-plain), EAGER (16), WAIT (25), NCPU (2).
set -u
t=${1:?usage: backtrace.sh TEST}
TREE=${TREE:-spu-openmpi-plain}; EAGER=${EAGER:-16}; WAIT=${WAIT:-25}; NCPU=${NCPU:-2}
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
B=/h/build/$TREE; L=$B/src/.libs:$B/mpi/src/.libs
r=$(mktemp -d); mkdir -p "$r/out" "$r/cwd"
(cd "$r/cwd" && timeout -k 5 $((WAIT + 60)) mpirun --bind-to none -np 4 --mca btl self,tcp \
   --mca btl_tcp_if_include lo --mca btl_tcp_eager_limit $((EAGER + 56)) --mca btl_self_eager_limit $((EAGER + 56)) \
   -x LD_LIBRARY_PATH="$L" -x STARPU_NCPU="$NCPU" -x STARPU_MPI_NOBIND=1 -x STARPU_WORKERS_NOBIND=1 \
   -x STARPU_SILENT=1 -x STARPU_HOME="$r/cwd" --output-filename "$r/out" \
   gdb -q -batch -ex run -ex "thread apply all bt" --args "$B/mpi/tests/.libs/$t") > /dev/null 2>&1 &
sleep "$WAIT"
pkill -INT -f "tests/.libs/$t\$"; sleep 30   # gdb prints the stacks, mpirun forwards them
for f in "$r"/out/1/rank.*/stdout; do
  echo "== $(basename "$(dirname "$f")")"
  grep -E '^#|^Thread' "$f" | grep -E 'Thread .*"MPI"|PMPI_Wait|_starpu_mpi' | sed 's/0x[0-9a-f]\{16\} in //'
done
pkill -9 -f "tests/.libs/$t\$"; pkill -9 -x gdb; wait; rm -rf "$r"
