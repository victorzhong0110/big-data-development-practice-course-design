#!/bin/bash
set -eu
source "$(dirname "$0")/env.sh"
export MPLCONFIGDIR="$TMPDIR/mpl-route" PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=3
[[ $# == 2 && "$1" =~ ^[a-zA-Z0-9_-]+$ && "$2" =~ ^[a-zA-Z0-9_-]+$ ]] || exit 2
for k in 50 60 70 80; do
  for d in pool users; do test -f "$LAB_ROOT/$1/$k/$d/_SUCCESS"; done
done
exec python3 -B -u ops/route.py "$LAB_ROOT/$1" "$LAB_ROOT/$2"
