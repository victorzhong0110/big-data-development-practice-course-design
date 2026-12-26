#!/usr/bin/env bash
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="research:adaptive:roles:stability${PYTHONPATH:+:$PYTHONPATH}"
export SELECT_DIR=work/select EXACT_ROOT=work/select
mkdir "$SELECT_DIR"
for name in stream select100; do
  g++ -shared -fPIC -O3 -std=c++17 -ffp-contract=off -fno-fast-math "stability/$name.cpp" -o "$SELECT_DIR/$name.so"
done
bash stability/select_meta.sh "$SELECT_DIR"
python3 -u stability/verify_select.py "$SELECT_DIR" > "$SELECT_DIR/verify.log"
python3 -u stability/time_select.py "$SELECT_DIR" > "$SELECT_DIR/time.log"
python3 -u stability/select_load.py "$SELECT_DIR" > "$SELECT_DIR/load.log"
python3 -u stability/select_micro.py "$SELECT_DIR" > "$SELECT_DIR/micro.log"
