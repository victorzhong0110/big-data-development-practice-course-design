#!/usr/bin/env bash
# Run from repository root on the private roles/primary.sh snapshot.
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="research:adaptive:roles${PYTHONPATH:+:$PYTHONPATH}"
out=work/stability
test -s work/roles/arms80-42.npz || { echo "Run roles/primary.sh in a new checkout first"; exit 1; }
mkdir "$out"
python3 stability/test_update.py
python3 -u stability/timing.py > "$out/timing.log"
python3 -u stability/evaluate.py "$out" > "$out/quality.log"
python3 stability/decision.py "$out/gate.json" > "$out/gate.log"
python3 stability/shocks.py > "$out/shock.log"
python3 stability/leave_one.py > "$out/leave.log"
python3 stability/root_check.py > "$out/root.log"
python3 stability/report_table.py "$out" > "$out/results.md"
python3 stability/combined.py > "$out/combined.log"
python3 stability/forward.py time > "$out/forward-time.log"
python3 stability/forward.py "$out" > "$out/forward.log"
python3 stability/budget.py time > "$out/budget-time.log"
python3 stability/budget.py "$out" > "$out/budget.log"
python3 stability/fraction.py time > "$out/fraction-time.log"
python3 stability/fraction.py "$out" > "$out/fraction.log"
python3 stability/matched.py > "$out/matched.log"
python3 stability/route_cost.py > "$out/route.log"
python3 stability/census.py > "$out/census.log"
python3 stability/census_check.py "$out" > "$out/census-screen.log"
