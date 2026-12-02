#!/usr/bin/env bash
# Whether the fix changes what a run computes: for each run of eager.sh at the default eager
# limit, the thermodynamic output of the fixed build (every line from a "Step" header to the
# following "Loop time", timing columns excluded by keeping only those blocks) is compared with
# the plain build's of the same case and run number. One row per case and run: identical or not.
#   bash same_answers.sh EAGERWORK OUT.csv     (on the host or in any container)
set -u
W=${1:?usage: same_answers.sh EAGERWORK OUT.csv}; OUT=${2:?}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
COMMIT=$(python3 "$REPO/experiments/provenance.py" 2>/dev/null || cat "$REPO/COMMIT")
thermo() { awk '/^ *Step /{on=1} on{print} /^Loop time/{on=0}' "$1" | grep -v '^Loop time'; }
echo "case,run,plain_lines,identical,commit" > "$OUT"
for p in "$W"/plain-*-edefault-*.log; do
  f=${p/\/plain-/\/fix-}
  b=$(basename "$p" .log); b=${b#plain-}; c=${b%-edefault-*}; i=${b##*-}
  [ -f "$f" ] || continue
  n=$(thermo "$p" | wc -l)
  same=no; cmp -s <(thermo "$p") <(thermo "$f") && same=yes
  echo "$c,$i,$n,$same,$COMMIT" >> "$OUT"
done
