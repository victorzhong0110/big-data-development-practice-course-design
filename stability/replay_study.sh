#!/usr/bin/env bash
# Execute in a clean private directory at the repository root.
# Needs an extracted Spark distribution and the original MovieLens 32M folder.
set -euo pipefail
: "${ML32:?set ML32}" "${SPARK_HOME:?set SPARK_HOME}"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 ALS_SEED=42
export PYTHONPATH="research:adaptive:roles:stability${PYTHONPATH:+:$PYTHONPATH}"
test ! -e work
mkdir -p work/{early,ad,roles,dispatch}
python3 -u research/prepare.py "$ML32" work 50 70 80
mv work/50 work/early/50
sed 's/Seq(false,true)/Seq(true)/' research/ImplicitStudy.scala > work/Signed.scala
sed 's@research/ImplicitStudy.scala@work/Signed.scala@;s/-Xmx5g/-Xmx4g/' research/spark.sh > work/signed.sh
sed '/    for seed in \[42, 17, 73\]/,/    stage("ALS")/d' adaptive/index.py >work/index42.py
g++ -std=c++17 -O3 -march=native -fPIC -shared adaptive/score.cpp -o work/ad/score.so
paths=(work/early/50 work/70 work/80)
OPENBLAS_NUM_THREADS=2 python3 -u work/index42.py "$ML32" "${paths[@]}" >work/index.log 2>&1 &
index=$!
bash work/signed.sh "${paths[@]}" >work/spark.log 2>&1
wait "$index"
for w in 50 70 80; do python3 -u roles/recover.py "$w"; done
python3 -u stability/tag_order.py work/dispatch

root=work/dispatch
for name in stream select100;do
    g++ -shared -fPIC -O3 -std=c++17 -ffp-contract=off -fno-fast-math "stability/$name.cpp" -o "$root/$name.so"
done
python3 -u adaptive/ranking.py full 50:42 > "$root/full.log"
python3 -u stability/bridge_reference.py "$root" > "$root/reference.log"
python3 -u stability/display_guard.py check | tee "$root/rebuilt.log"
python3 -u stability/mechanism.py | tee "$root/trees.log"
python3 -u stability/history_signal.py | tee "$root/history.log"
