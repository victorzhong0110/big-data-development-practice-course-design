#!/usr/bin/env bash
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="research:adaptive:roles:stability${PYTHONPATH:+:$PYTHONPATH}"
export SELECT_DIR=work/dispatch
mkdir "$SELECT_DIR"
{
    g++ --version | head -1
    uname -m
    grep -m1 'model name' /proc/cpuinfo || true
    python3 -c 'import sys,numpy,lightgbm; print(sys.version.split()[0],numpy.__version__,lightgbm.__version__)'
    for name in stream select100; do
        cmd=(g++ -shared -fPIC -O3 -std=c++17 -ffp-contract=off -fno-fast-math "stability/$name.cpp" -o "$SELECT_DIR/$name.so")
        echo "${cmd[@]}"
        "${cmd[@]}"
        sha256sum "stability/$name.cpp" "$SELECT_DIR/$name.so"
    done
} > "$SELECT_DIR/build.log"
for name in select100 dispatch; do
    python3 "stability/test_$name.py" >> "$SELECT_DIR/tests.log" 2>&1
done
python3 -u stability/dispatch_bench.py "$SELECT_DIR" > "$SELECT_DIR/paired.log"
