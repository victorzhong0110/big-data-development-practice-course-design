#!/usr/bin/env bash
# Run allocation.sh first to obtain the historical baseline on a fresh checkout.
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="research:adaptive:roles${PYTHONPATH:+:$PYTHONPATH}"
out=work/workload
for w in 70 80; do test -s "work/allocation/private-$w.npz"; done
mkdir "$out"
python3 stability/test_work.py
python3 -u stability/work_probe.py "$out" > "$out/probe.log"
python3 -u stability/work_rank.py "$out" > "$out/bench.log"
python3 -u stability/work_check.py "$out" > "$out/check.log"
python3 -u stability/work_cross.py "$out" > "$out/cross.log"
python3 stability/headroom.py "$out" > "$out/headroom.log"
