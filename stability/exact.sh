#!/usr/bin/env bash
# Run in project root with the frozen roles snapshot on Linux.
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="research:adaptive:roles:stability${PYTHONPATH:+:$PYTHONPATH}"
export EXACT_ROOT=work/exact
mkdir "$EXACT_ROOT"
g++ -shared -fPIC -O3 -std=c++17 -ffp-contract=off -fno-fast-math stability/stream.cpp -o "$EXACT_ROOT/stream.so"
python3 stability/test_exact.py 2>&1 | tee "$EXACT_ROOT/unit.log"
python3 -u stability/exact_verify.py "$EXACT_ROOT" > "$EXACT_ROOT/verify.log"
python3 -u stability/exact_time.py "$EXACT_ROOT" > "$EXACT_ROOT/time.log"
python3 -u stability/short_check.py "$EXACT_ROOT" > "$EXACT_ROOT/short.log"
