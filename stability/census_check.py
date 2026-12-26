"""Apply the original gate to census costs without replacing the primary result."""

import json
import sys
from pathlib import Path

from decision import screen


def check(root):
    data = json.loads((root / "fraction.json").read_text())
    quality = {r["name"]: r for r in data if r["window"] == 80}
    times = {}
    for line in (root / "census.log").read_text().splitlines():
        if not line.startswith("TIME "):
            continue
        _, window, key, count, reps, *values = line.split()
        assert window == "80" and int(count) == quality[key]["users"] and reps == "1"
        assert key not in times and len(values) == 8
        times[key] = list(map(float, values))
    assert set(times) == {"locked", "budget", "sticky", "target"}
    for key, values in times.items():
        assert abs(values[0] / times["locked"][0] - 1 - values[5]) < 1e-6
        r = dict(quality[key], cpu=values[5:], p95_ratio=values[4] / times["locked"][4])
        assert r["switch"] <= r["users"]
        print("CENSUS", key, round(r["p95_ratio"], 6), screen(r), screen(r, True))


if __name__ == "__main__":
    check(Path(sys.argv[1]))
