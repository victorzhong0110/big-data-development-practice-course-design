"""Exercise all P4 rows through the public JSONL adapter. Print aggregates only."""
from collections import Counter
import json
from pathlib import Path
import sys

from movielab import serve, session
from p4_archive import parse


def check(path):
    counts = Counter()
    with session(archive=path) as request:
        for uid, history, _, _, _, pool, saved in parse(path)["profiles"]:
            # Independent of compose and the rank maps used by the adapter.
            def ranked(column):
                return [r[0] for r in sorted(pool, key=lambda row: row[column])
                        if 0 < r[column] <= 30]
            a, b = ranked(1), ranked(2)
            prefix = b[:10 if history <= 20 else 6 if history <= 50 else 7]
            if (prefix + [mid for mid in a if mid not in prefix])[:10] != saved:
                raise ValueError("reference mismatch")
            commands = [dict(uid=uid, policy="A"), dict(uid=uid, policy="B"), dict(uid=uid),
                        dict(uid=uid, hidden=saved[:1])]
            expected = [a[:10], b[:10], saved, saved[1:]]
            out = []
            serve(request, map(json.dumps, commands), out.append)
            for row, ids in zip(out, expected, strict=True):
                if (row.get("source") != "archive" or row["window"] != 80
                        or list(row["movies"]) != ids or len(set(ids)) != len(ids)):
                    raise ValueError("archive request mismatch")
            counts["users"] += 1
            counts["empty"] += int(not saved)
            counts["requests"] += len(out)
            counts["visible_candidates"] += len(pool)
    return dict(counts)


if __name__ == "__main__":
    print(json.dumps(check(Path(sys.argv[1])), sort_keys=True))
