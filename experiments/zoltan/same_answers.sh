#!/usr/bin/env bash
# Does the fix change any answer? Zoltan's harness, untraced, at the default eager limit, in the
# given test directories with the plain and the fixed zdrive; the harness's verdict per input,
# and whether the two builds' output files (the partitions) are identical. Run inside a container
# of the DOLFINx image after build.sh for both variants:
#   experiments/zoltan/same_answers.sh OUT.csv
# Settings: DIRS (ch_drake ch_bug ch_degenerate hg_simple), PKG (Zoltan).
set -u
OUT=${1:?usage: same_answers.sh OUT.csv}
DIRS=${DIRS:-ch_drake ch_bug ch_degenerate hg_simple}; PKG=${PKG:-Zoltan}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
COMMIT=$(python3 "$REPO/experiments/provenance.py")
S=/h/src/zoltan/test
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_btl_vader_single_copy_mechanism=none
echo "dir,input,plain,fix,outputs,commit" > "$OUT"
w=$(mktemp -d)
for t in $DIRS; do
  np=$(sed -n 's/^ *SET(ZOLTANNUMPROCS \([0-9]*\)).*/\1/p' "$S/$t/CMakeLists.txt" | head -1)
  for v in plain fix; do
    mkdir -p "$w/$v"; rm -rf "${w:?}/$v/$t"; cp -r "$S/$t" "$w/$v/$t"
    (cd "$w/$v/$t" && perl "$S/ctest_zoltan.pl" --np "$np" --pkg "$PKG" --debug 0 --mpiexec mpirun \
       --mpiexecarg "--bind-to none -n" --zdrive "/h/build/zoltan-$v/src/driver/zdrive.exe") > "$w/$v/$t.log" 2>&1 < /dev/null
  done
  for inp in $(sed -n 's/^Test [^:]*:\([^ ]*\) \(PASSED\|FAILED\).*/\1/p' "$w/plain/$t.log"); do
    p=$(grep -m1 "^Test [^:]*:$inp " "$w/plain/$t.log" | awk '{print $3}')
    f=$(grep -m1 "^Test [^:]*:$inp " "$w/fix/$t.log" | awk '{print $3}')
    same=identical
    for o in "$w/plain/$t/output/"*".$inp."*; do
      [ -e "$o" ] || continue
      case $o in *.outerr) continue ;; esac   # zdrive's own output, with its timings
      cmp -s "$o" "$w/fix/$t/output/$(basename "$o")" || same=different
    done
    echo "$t,$inp,$p,$f,$same,$COMMIT" >> "$OUT"
  done
done
rm -rf "$w"
