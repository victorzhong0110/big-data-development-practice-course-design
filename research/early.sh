#!/bin/bash
set -euo pipefail
: "${ML32:?Provide extracted MovieLens 32M}"
: "${SPARK_HOME:?Provide the Spark distribution}"
export OPENBLAS_NUM_THREADS=3 OMP_NUM_THREADS=3
p=work/early/50
test ! -e "$p"
python3 -u research/prepare.py "$ML32" work/early 50
python3 -u research/temporal.py "$p"
python3 -u research/audit.py "$ML32" "$p"
python3 -u research/decay.py work/early 50
python3 -u research/full_ease.py "$p"
ALS_SEED=42 bash research/spark.sh "$p"
python3 -u research/latent.py Implicit,Signed 42 "$p"
