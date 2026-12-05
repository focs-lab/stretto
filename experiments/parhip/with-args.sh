#!/bin/sh
# Run a KaHIP program with the arguments in KAHIP_ARGS (replay_sample.py takes the program's own
# options, such as --k, for its own):  KAHIP_ARGS="graph --k 4" with-args.sh PROGRAM
# shellcheck disable=SC2086
exec "$1" $KAHIP_ARGS
