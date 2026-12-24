#!/bin/bash
# Run from repository root in an isolated checkout. Keep output private.
set -euo pipefail
: "${SPARK_HOME:?Provide the Spark 4.3.0 directory containing jars/}"
: "${ML32:?Provide the extracted ml-32m directory}"
test ! -e work || { echo 'Use a new checkout without work/'; exit 2; }
mkdir work
export OPENBLAS_NUM_THREADS=3 OMP_NUM_THREADS=3
python3 -u research/prepare.py "$ML32" work
python3 -u research/temporal.py work/60 work/70 work/80
python3 -u research/audit.py "$ML32" work/60 work/70 work/80
ALS_SEED=42 bash research/spark.sh work/60 work/70 work/80
python3 -u research/latent.py Implicit,Signed 42 work/60 work/70 work/80
python3 research/test_ease.py
bash research/seeds.sh
g++ -O3 -march=native -shared -fPIC -std=c++17 research/bpr.cpp -o work/bpr.so
for seed in 42 17 73; do
  python3 -u research/latent.py BPR,Low "$seed" work/70 work/80
done
python3 -u research/ease.py work/70 work/80
for win in 60 70 80; do
  OPENBLAS_NUM_THREADS=4 python3 -u research/full_ease.py "work/$win"
done
python3 -u research/fusion.py work 42 17 73
PLUS_EASE=1 python3 -u research/fusion.py work 42 17 73
python3 -u research/compare.py work/70 work/80
python3 -u research/catalog.py work/70 work/80
python3 -u research/decay.py work
python3 -u research/lists.py "$ML32" work/70 work/80
python3 -u research/routing_check.py work/70 work/80
if [[ -n "${ML_LATEST:-}" ]]; then
  python3 -u research/sensitivity.py "$ML_LATEST" work
  python3 -u research/temporal.py work/latest70 work/latest80
  python3 -u research/compare.py work/latest70 work/latest80
fi
