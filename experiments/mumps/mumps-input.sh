#!/bin/sh
# Run a MUMPS example driver on an input file given as standard input:
#   mumps-input.sh INPUT DRIVER
exec "$2" < "$1"
