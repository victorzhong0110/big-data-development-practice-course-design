#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH="research:adaptive${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
test -s work/ad/full.txt && test -s work/ad/score.so || { echo "Prepare adaptive/run.sh outputs first";exit 1; }
python3 roles/test_roles.py
mkdir work/roles
eval_windows=(60:42 70:42 80:42 70:17 80:17 70:73 80:73)
python3 -u roles/pools.py 50:42 "${eval_windows[@]}"
python3 -u roles/replay.py "${eval_windows[@]}"
python3 -u roles/live.py
python3 -u roles/audit.py "${eval_windows[@]:1}"
python3 -u roles/bench.py 256 2 70 80

python3 roles/tiny.py
python3 roles/explain.py
python3 roles/tiny.py time
