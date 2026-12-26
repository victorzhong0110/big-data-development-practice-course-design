#!/usr/bin/env bash
set -euo pipefail
out=$1
{
  g++ --version | head -1
  uname -m
  grep -m1 'model name' /proc/cpuinfo || true
  python3 -c 'import numpy,sys,lightgbm; print(sys.version.split()[0],numpy.__version__,lightgbm.__version__)'
  sha256sum stability/{stream,select100}.cpp "$out"/{stream,select100}.so
} > "$out/build.log"
{
  for name in exact work allocation update select100; do
    echo "$name"
    python3 "stability/test_$name.py"
  done
} > "$out/unit.log" 2>&1
