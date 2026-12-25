#!/usr/bin/env bash
# Isolated seed-42 rebuild with frozen t60 costs. Run from a fresh checkout.
set -euo pipefail
: "${ML32:?unpacked MovieLens 32M}" "${SPARK_HOME:?Spark 4.3.0}"
export PYTHONPATH="research:adaptive${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export ALS_SEED=42
mkdir work
mkdir work/{early,ad,roles}
python3 roles/test_roles.py
python3 -u research/prepare.py "$ML32" work 50 60 70 80
mv work/50 work/early/50
paths=(work/early/50 work/60 work/70 work/80)
# Compile only the signed variant. Leave the original P3 files intact.
sed 's/Seq(false,true)/Seq(true)/' research/ImplicitStudy.scala > work/Signed.scala
sed 's@research/ImplicitStudy.scala@work/Signed.scala@;s/-Xmx5g/-Xmx4g/' research/spark.sh > work/signed.sh
bash work/signed.sh "${paths[@]}"
g++ -std=c++17 -O3 -march=native -fPIC -shared adaptive/score.cpp -o work/ad/score.so
# The factor loader in recover.py reads only seed 42.
sed '/    for seed in \[42, 17, 73\]/,/    stage("ALS")/d' adaptive/index.py > work/index42.py
OPENBLAS_NUM_THREADS=2 python3 -u work/index42.py "$ML32" "${paths[@]}"
python3 -c 'import numpy as np; np.savez("work/roles/cost.npz", **{k:float(v) for k,v in (s.split() for s in open("roles/prices.txt"))})'
for w in 50 60 70 80; do
 python3 -u roles/recover.py "$w"
 python3 -u adaptive/ranking.py full "$w:42"
 python3 -u adaptive/ranking.py ST,DST "$w:42"
 python3 -u roles/pools.py "$w:42"
 if [ "$w" != 50 ];then python3 -u roles/replay.py "$w:42";fi
done
python3 -u roles/audit.py 70:42 80:42 | tee work/roles/audit2.log
python3 -u roles/tiny.py primary | tee work/roles/tiny2.log
python3 -u roles/explain.py | tee work/roles/explain2.log
python3 -u roles/stability.py | tee work/roles/stability2.log
python3 -u roles/tiny.py time | tee work/roles/time2.log
python3 -u roles/bench.py 256 2 70 80 | tee work/roles/main2.log
python3 roles/summary.py work/roles > work/roles/metrics.md
python3 -u roles/locked.py | tee work/roles/lock2.log
