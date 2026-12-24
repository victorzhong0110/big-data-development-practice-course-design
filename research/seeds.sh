#!/bin/bash
set -eu
for seed in 17 73; do
  ALS_SEED=$seed bash research/spark.sh work/70 work/80 > "work/spark$seed.log" 2>&1
  python3 -u research/latent.py Implicit,Signed "$seed" work/70 work/80 >"work/latent$seed.log" 2>&1
done
