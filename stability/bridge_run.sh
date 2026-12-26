#!/usr/bin/env bash
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="research:adaptive:roles:stability${PYTHONPATH:+:$PYTHONPATH}"
root=work/dispatch
test -s "$root/paired.log"
python3 -u stability/bridge_reference.py "$root" > "$root/reference.log"
python3 -u stability/bridge_check.py "$root" > "$root/bridge.log"
python3 -u stability/batch_probe.py "$root" > "$root/probe.log"
