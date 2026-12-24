#!/usr/bin/env bash
set -euo pipefail
: "${ML32:?point ML32 to the unpacked ml-32m directory}"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONPATH="research${PYTHONPATH:+:$PYTHONPATH}"
test -f work/early/50/Half365.npy && test -f work/80/Signed73.npy || { echo "Prepare P3 snapshots first"; exit 1; }
python3 adaptive/test_paths.py
mkdir work/ad
g++ -std=c++17 -O3 -march=native -Wall -Wextra -fPIC -shared adaptive/score.cpp -o work/ad/score.so
OPENBLAS_NUM_THREADS=2 python3 adaptive/index.py "$ML32" work/early/50 work/60 work/70 work/80
main=(50:42 60:42 70:42 80:42)
more=(70:17 80:17 70:73 80:73)
python3 adaptive/cache.py "${main[@]}" "${more[@]}"
python3 adaptive/ranking.py full "${main[@]}" "${more[@]}"
python3 adaptive/ranking.py base,D,S,T,DS,DT,ST,DST,raw,rank,z,s128,s1024 "${main[@]}"
python3 adaptive/ranking.py DST "${more[@]}"
python3 adaptive/diagnose.py
python3 adaptive/gate.py
for w in 70 80; do python3 -u adaptive/bench.py "$w" 512 3; done
python3 -u adaptive/tail.py
python3 adaptive/conditional.py
for w in 70 80; do python3 -u adaptive/bench.py "$w" 512 1 75; done
