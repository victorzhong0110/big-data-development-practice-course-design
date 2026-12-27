"""Exercise the process boundary without printing or storing any individual recommendations."""

import json
import subprocess
import sys

import numpy as np
from unified import STORE, VERSION


def check(w, mode):
    with np.load(STORE / f"reference{w}.npz") as z:
        keys = z["uid"]
        rows = np.linspace(0, len(keys) - 1, 32, dtype=int)
        inputs = [
            json.dumps({"uid": int(keys[i]), **({} if k == "C" else {"policy": k})})
            for i in rows
            for k in "ABC"
        ]
        expected = [
            {
                "edition": VERSION,
                "window": w,
                "execution": mode,
                "policy": k,
                "movies": [int(x) for x in z[k.lower()][i] if x > 0],
            }
            for i in rows
            for k in "ABC"
        ]
    inputs += [
        "{",
        "{}",
        '{"uid":true}',
        '{"uid":1,"policy":"D"}',
        '{"uid":3,"extra":1}',
        '{"uid":2147483647}',
    ]
    expected += [{"error": "invalid request"}] * 5 + [{"error": "unavailable user"}]
    result = subprocess.run(
        [
            sys.executable,
            "stability/recommend.py",
            "--window",
            str(w),
            "--edition",
            VERSION,
            "--mode",
            mode,
        ],
        text=True,
        input="\n".join(inputs) + "\n",
        check=True,
        capture_output=True,
    )
    if [json.loads(s) for s in result.stdout.splitlines()] != expected:
        raise AssertionError("adapter or policy mismatch")
    print("ADAPTER", w, mode, len(rows) * 3, len(inputs) - len(rows) * 3, "OK")


if __name__ == "__main__":
    check(70, "base")
    check(80, "all")
