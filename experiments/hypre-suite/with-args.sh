#!/bin/sh
# Run a program with the arguments in RUN_ARGS (replay_sample.py would take some of the
# program's own options for its own):  RUN_ARGS="-solver 1 -n 30 30 30" with-args.sh PROGRAM
# shellcheck disable=SC2086
exec "$1" $RUN_ARGS
