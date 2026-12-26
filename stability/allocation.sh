#!/usr/bin/env bash
# From project root after roles/primary.sh. All individual times stay private.
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="research:adaptive:roles${PYTHONPATH:+:$PYTHONPATH}"
out=work/allocation
mkdir "$out"
python3 stability/test_allocation.py
python3 -u stability/measure.py "$out" > "$out/measure.log"
python3 -u stability/allocation.py "$out" > "$out/allocation-time.log"
python3 -u stability/check_allocation.py "$out" > "$out/allocation.log"
python3 stability/frontier.py "$out" > "$out/frontier.log"
python3 stability/noise.py "$out" > "$out/noise.log"
python3 stability/direction.py "$out" > "$out/direction.log"
