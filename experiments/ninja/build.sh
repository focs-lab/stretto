#!/usr/bin/env bash
# NINJA, the noise-injection tool of "Noise Injection Techniques to Expose Subtle and Unintended
# Message Races" (PPoPP 2017; github.com/PRUNERS/NINJA, LGPL-2.1, Spack package pruners-ninja):
# an LD_PRELOAD library that delays sends from a helper thread, keeping the non-overtaking
# order per destination. Inside the experiment container, from the repository root:
#   fetch   clone NINJA at v1.0.2 (9 Feb 2026) into third_party/ninja/src and check the commit
#   build   libninja.so for MPICH and for Open MPI (third_party/ninja/<mpi>/libninja.so), from
#           the sources and flags of src/Makefile.am, with the system MPI C++ wrappers (no
#           autotools in the image), and libninja-fixed.so, the same with two repairs (random
#           noise, Fortran programs; below), and libninja-fixed-some.so, those two and a third
#           (MPI_Testsome and MPI_Waitsome; below), and libninja-fixed-some-testall.so, those three
#           and a fourth (MPI_Testall and MPI_Waitall; below), and libninja-fixed-any.so, the first two and
#           another third (MPI_Testany and MPI_Waitany; below), and libninja-fixed-all.so, all five
#           repairs in one library (the uniform campaign's); and NINJA's replica of the HYPRE ParaSails race
#           (test/ninja_test_hypre_parasails.c, MPICH), which as shipped exits unless it runs
#           on 64 processes: a copy with that check removed runs on 4 and 8, where its
#           destination lists keep the ranks below the communicator size
# Outside the image (a cluster without containers, experiments/cluster/job.sh buildtools), the MPI
# wrappers come from the environment; unset, they are the image's:
#   OPENMPI_BIN  the directory of mpicxx.openmpi (default /usr/bin)
#   MPICH_BIN    the directory of mpicxx.mpich and mpicc.mpich (default /usr/bin; experiments/cluster/
#                mpich.sh's PREFIX/bin on the cluster)
# usage: experiments/ninja/build.sh [fetch|build|all]
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"
N="${NINJA_DIR:-$R/third_party/ninja}"
OPENMPI_BIN="${OPENMPI_BIN:-/usr/bin}"; MPICH_BIN="${MPICH_BIN:-/usr/bin}"
COMMIT=09b21ffaab880fcb9b185bf8a320da57dda2995f   # tag v1.0.2
SOURCES="ninj.cpp ninj_fc.cpp ninj_thread.cpp nin_util.cpp nin_mpi_util.cpp mst_io.cpp"

step_fetch() {
    [ -d "$N/src/.git" ] || git clone -q https://github.com/PRUNERS/NINJA.git "$N/src"
    git -C "$N/src" checkout -q "$COMMIT"
    [ "$(git -C "$N/src" rev-parse HEAD)" = "$COMMIT" ] && echo "NINJA at $COMMIT (v1.0.2)"
}
step_build() {
    # libninja.so as shipped, and libninja-fixed.so with two repairs, which the runs use:
    #  - random noise as documented. As shipped, NIN_init_ndrand() reseeds before every random
    #    draw with (int)(time in microseconds + rank); the double is far beyond int, the
    #    conversion gives INT_MIN on x86-64, so every draw is the same number and NIN_PATTERN=1
    #    delays either no send (any NIN_RAND_RATIO below 100) or every send. The repair keeps
    #    the reseeding and takes the low bits of the time instead. The other modes draw only
    #    after seeding with the run's identifier, so they do not change.
    #  - Fortran programs. MPICH's Fortran MPI_INIT calls MPI_Init(NULL, NULL), and NINJA
    #    dereferences both to name its learning files after argv[0], so every Fortran run
    #    crashed in MPI_Init; the repair takes the program's name from the C library instead.
    rm -rf "$N/fixed-src" && cp -r "$N/src/src" "$N/fixed-src"
    sed -i 's|srand((int)(NIN_get_time() \* 1000000 + nin_my_rank));|srand((unsigned int)((long long)(NIN_get_time() * 1000000) + nin_my_rank));|' \
        "$N/fixed-src/nin_util.cpp"
    sed -i 's|^  ninj_fc_init(\*argc, \*argv);$|  static char *nin_argv[] = {program_invocation_name, NULL};\n  ninj_fc_init(argc ? *argc : 1, (argv \&\& *argv) ? *argv : nin_argv);|' \
        "$N/fixed-src/ninj.cpp"
    grep -q 'srand((unsigned int)((long long)' "$N/fixed-src/nin_util.cpp" && grep -q 'nin_argv);$' "$N/fixed-src/ninj.cpp"
    # libninja-fixed-some.so adds a third repair. NINJA's MPI_Testsome, which its MPI_Waitsome
    # calls until a request completes, stores the status of the k-th completed request at the
    # position of its request (statuses[i]) instead of at position k, and counts null requests
    # from an uninitialised counter. A program that reads statuses[0..outcount-1] after
    # MPI_Waitsome then reads statuses that belong to no completed request: p4est's balance
    # (p4est.c, MPI_Get_count after MPI_Waitsome) aborts with "Receive count mismatch" in every
    # run of deal.II's test, whatever the noise. The repair stores at position k and starts the
    # counter at zero. With it the runs of that test still abort, now in a "double free or
    # corruption" of the C library, noise or none (experiments/dealii/run.sh ninja-check). The
    # runs of the other campaigns used libninja-fixed.so.
    rm -rf "$N/fixed-some-src" && cp -r "$N/fixed-src" "$N/fixed-some-src"
    sed -i -e '/^_EXTERN_C_ int MPI_Testsome(/,/^}/{s|^    int request_null_count;$|    int request_null_count = 0;|;s|if (arg_4 != MPI_STATUS_IGNORE) arg_4\[i\] = stat;|if (arg_4 != MPI_STATUS_IGNORE) arg_4[index] = stat;|}' \
        "$N/fixed-some-src/ninj.cpp"
    [ "$(diff "$N/fixed-src/ninj.cpp" "$N/fixed-some-src/ninj.cpp" | grep -c '^>')" = 2 ]
    # libninja-fixed-any.so adds another third repair to libninja-fixed.so. NINJA's
    # MPI_Testany, which its MPI_Waitany calls until it reports a completion, reports one when
    # every request is null but leaves the index as it was, where the standard sets it to
    # MPI_UNDEFINED. A program that calls MPI_Waitany until the index is MPI_UNDEFINED then
    # never leaves its loop: MFEM's GroupTopology::Create (3.4) and GroupCommunicator spin in
    # every run with NINJA loaded, noise or none (experiments/mfem332/run.sh ninja-check). The
    # repair sets the index to MPI_UNDEFINED before the requests are tested, as the standard
    # does for no completion and for only null requests.
    rm -rf "$N/fixed-any-src" && cp -r "$N/fixed-src" "$N/fixed-any-src"
    sed -i '/^_EXTERN_C_ int MPI_Testany(/,/^}/{s|^    \*arg_3 = 0;$|    *arg_3 = 0;\n    *arg_2 = MPI_UNDEFINED;|}' "$N/fixed-any-src/ninj.cpp"
    [ "$(diff "$N/fixed-src/ninj.cpp" "$N/fixed-any-src/ninj.cpp" | grep -c '^>')" = 1 ]
    # libninja-fixed-some-testall.so adds a fourth repair to libninja-fixed-some.so. NINJA's
    # MPI_Testall, which its MPI_Waitall calls until every request completes, copies the
    # requests into a buffer allocated at MPI_Init with one entry per process of MPI_COMM_WORLD
    # (request_buffer), with no check of the count: a wait for more requests than there are
    # processes writes past the end of the buffer into the heap. deal.II 9.3.0-rc1's test waits
    # for more (experiments/dealii/run.sh ninja-check) and aborts in a "double free or
    # corruption" of the C library, noise or none, once the statuses of MPI_Waitsome are
    # repaired. The repair grows the buffer to the count before the copy. The library of the
    # other campaigns, libninja-fixed.so, has the buffer as shipped.
    rm -rf "$N/fixed-some-testall-src" && cp -r "$N/fixed-some-src" "$N/fixed-some-testall-src"
    sed -i '/^_EXTERN_C_ int MPI_Testall(/,/^}/{s|^    int is_started = nin_is_all_started(arg_0, arg_1);$|&\n    if (arg_0 > request_buffer_length) {\n      request_buffer_length = arg_0;\n      request_buffer = (MPI_Request*)realloc(request_buffer, sizeof(MPI_Request) * request_buffer_length);\n    }|}' \
        "$N/fixed-some-testall-src/ninj.cpp"
    [ "$(diff "$N/fixed-some-src/ninj.cpp" "$N/fixed-some-testall-src/ninj.cpp" | grep -c '^>')" = 4 ]
    # libninja-fixed-all.so carries every repair above at once: random noise, Fortran programs,
    # MPI_Testsome/MPI_Waitsome, MPI_Testall/MPI_Waitall and MPI_Testany/MPI_Waitany, i.e.
    # libninja-fixed-some-testall.so with the Waitany repair of libninja-fixed-any.so. It is the
    # one library of the uniform campaign (experiments/protocol/RULE.md, Section 2.4), loaded for
    # every subject; the libraries above stay for the earlier campaigns' tables.
    rm -rf "$N/fixed-all-src" && cp -r "$N/fixed-some-testall-src" "$N/fixed-all-src"
    sed -i '/^_EXTERN_C_ int MPI_Testany(/,/^}/{s|^    \*arg_3 = 0;$|    *arg_3 = 0;\n    *arg_2 = MPI_UNDEFINED;|}' "$N/fixed-all-src/ninj.cpp"
    [ "$(diff "$N/fixed-some-testall-src/ninj.cpp" "$N/fixed-all-src/ninj.cpp" | grep -c '^>')" = 1 ]
    [ "$(diff "$N/src/src/ninj.cpp" "$N/fixed-all-src/ninj.cpp" | grep -c '^>')" = 9 ]
    for mpi in mpich openmpi; do
        mkdir -p "$N/$mpi"
        local bin=$OPENMPI_BIN; [ "$mpi" = mpich ] && bin=$MPICH_BIN
        (cd "$N/src/src" && "$bin/mpicxx.$mpi" -O2 -g -fPIC -shared -std=c++0x -pthread -w -I. \
             -o "$N/$mpi/libninja.so" $SOURCES -lstdc++)
        (cd "$N/fixed-src" && "$bin/mpicxx.$mpi" -O2 -g -fPIC -shared -std=c++0x -pthread -w -I. \
             -o "$N/$mpi/libninja-fixed.so" $SOURCES -lstdc++)
        (cd "$N/fixed-some-src" && "$bin/mpicxx.$mpi" -O2 -g -fPIC -shared -std=c++0x -pthread -w -I. \
             -o "$N/$mpi/libninja-fixed-some.so" $SOURCES -lstdc++)
        (cd "$N/fixed-some-testall-src" && "$bin/mpicxx.$mpi" -O2 -g -fPIC -shared -std=c++0x -pthread -w -I. \
             -o "$N/$mpi/libninja-fixed-some-testall.so" $SOURCES -lstdc++)
        (cd "$N/fixed-any-src" && "$bin/mpicxx.$mpi" -O2 -g -fPIC -shared -std=c++0x -pthread -w -I. \
             -o "$N/$mpi/libninja-fixed-any.so" $SOURCES -lstdc++)
        (cd "$N/fixed-all-src" && "$bin/mpicxx.$mpi" -O2 -g -fPIC -shared -std=c++0x -pthread -w -I. \
             -o "$N/$mpi/libninja-fixed-all.so" $SOURCES -lstdc++)
        echo "built $N/$mpi/libninja.so, libninja-fixed.so, libninja-fixed-some.so, libninja-fixed-some-testall.so," \
             "libninja-fixed-any.so and libninja-fixed-all.so"
    done
    # the replica, with the 64-process check (main(), "comm_size != 64") turned off; and its
    # fixed variant, the same without ENABLE_HANG, whose stored-rows requests get their own tag
    # as in HYPRE 2.11.0 (the replica's control)
    local t="$N/src/test" out="$N/mpich/parasails"
    mkdir -p "$out"
    sed 's/if (comm_size != 64) {/if (0) {/' "$t/ninja_test_hypre_parasails.c" > "$out/parasails_anysize.c"
    sed 's|^#define ENABLE_HANG$|/* #define ENABLE_HANG */|' "$out/parasails_anysize.c" > "$out/parasails_anysize_fixed.c"
    grep -q 'if (0) {' "$out/parasails_anysize.c" && grep -q '^/\* #define ENABLE_HANG \*/$' "$out/parasails_anysize_fixed.c"
    for f in "$t/ninja_test_hypre_parasails.c" "$out/parasails_anysize.c" "$out/parasails_anysize_fixed.c"; do
        "$MPICH_BIN/mpicc.mpich" -O2 -g -I"$t" -o "$out/$(basename "$f" .c)" "$f" "$t/ninja_test_util.c" -lm
    done
    echo "built $out/ninja_test_hypre_parasails (as shipped), $out/parasails_anysize and $out/parasails_anysize_fixed"
}
for step in "${@:-all}"; do
    case "$step" in
        fetch) step_fetch;; build) step_build;; all) step_fetch && step_build;;
        *) echo "usage: $0 [fetch|build|all]" >&2; exit 2;;
    esac
done
