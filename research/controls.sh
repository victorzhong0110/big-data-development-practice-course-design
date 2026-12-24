#!/bin/bash
# Run after research/run.sh. Use private local work/, not a serving database.
set -euo pipefail
export OPENBLAS_NUM_THREADS=3 OMP_NUM_THREADS=3
test -f work/80/fusion-plus-73.npz
python3 research/test_control.py
bash research/early.sh
python3 -u research/action_cache.py work/early/50 work/60 work/70 work/80
python3 -u research/policies.py work
python3 -u research/rank_control.py work
python3 -u research/contribution.py work/70 work/80
python3 -u research/tail_replay.py work
