#!/usr/bin/env bash
set -euo pipefail
: "${ML32:?unpacked MovieLens required}"
export PYTHONPATH="research:adaptive:roles:stability${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=3 OMP_NUM_THREADS=3
root=work/dispatch/replay
mkdir "$root"
for w in 50 80; do
  src=work/$w
  if [[ $w == 50 ]]; then src=work/early/50; fi
  mkdir "$root/$w"
  for f in ids.npy users.npy u.npy m.npy r.npy t.npy labels.npz Signed42-items Signed42-users; do
    ln -s "$PWD/$src/$f" "$root/$w/$f"
  done
done
for w in 50 80; do
  python3 -u research/latent.py Signed 42 "$root/$w" > "$root/als$w.log" &
  als=$!
  python3 -u research/decay.py "$root" "$w" > "$root/ease$w.log" &
  ease=$!
  python3 -u research/temporal.py "$root/$w" > "$root/near$w.log"
  wait "$als"
  wait "$ease"
  python3 -u research/audit.py "$ML32" "$root/$w" > "$root/tags$w.log"
done
