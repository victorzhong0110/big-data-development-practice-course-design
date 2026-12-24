#!/bin/bash
# Run in repo root after research/run.sh and research/controls.sh.
set -euo pipefail
: "${ML32:?Set ML32 to the same extracted ml-32m directory}"
export PYTHONPATH="$PWD/research${PYTHONPATH:+:$PYTHONPATH}"
export OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3
python3 -u studio2/export.py work "$ML32" work/p4.json
python3 studio2/build.py work/p4.json work/MovieLab-P4.html
if [[ -n "${CHROMIUM:-}" ]]; then
  python3 studio2/check.py work/MovieLab-P4.html "$CHROMIUM"
fi
