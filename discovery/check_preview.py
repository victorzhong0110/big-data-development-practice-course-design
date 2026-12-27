"""Compare all E1 requests to a separate batch and a direct set implementation."""

import os
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
from evaluation import costs, measure
from preview import Session
from unified import STORE, VERSION


def verify(w):
    start = time.perf_counter()
    with np.load(STORE / f"reference{w}.npz") as z:
        uid, a, b, c = (z[k] for k in ["uid", "a", "b", "c"])
    session = Session(w, VERSION, Path(os.environ["ML32"]))
    print(
        "OPEN",
        w,
        len(uid),
        session.worker.mode,
        round(time.perf_counter() - start, 4),
        flush=True,
    )
    d = session.worker.index.d
    np.testing.assert_array_equal(d.uid, uid)
    cat = session.cat
    genres = {mid: set(cat.decode(int(cat.code[mid]))) for mid in d.ids}
    requests, render, total = [], [], []
    changed = two = 0
    for i, user in enumerate(uid):

        def call(user=user):
            view, ts = measure(lambda: session.request(user))
            requests.append(ts)
            item, ts = measure(lambda: view.show(1))
            render.append(ts)
            return view, item

        (view, (movies, reason)), ts = measure(call)
        total.append(ts)
        orig, rank = tuple(c[i][c[i] > 0]), tuple(b[i][b[i] > 0])
        assert view._result.a == tuple(a[i][a[i] > 0]) and view._result.b == rank
        assert view.show() == (orig, [])
        sl = slice(*d.seen.indptr[i : i + 2])
        seen = d.ids[d.m[sl]]
        assert not set(seen).intersection(orig + rank)
        past = set().union(*(genres[x] for x in seen[d.r[sl] >= 4]))
        choices = [
            x for x in rank if x not in orig and genres[x] & past and genres[x] - past
        ]
        for lim, (got, changes) in [(1, (movies, reason)), (2, view.show(2))]:
            k = min(lim, len(choices), len(orig))
            assert got == orig[: len(orig) - k] + tuple(choices[:k])
            assert len(changes) == k
            for j, item in enumerate(changes):
                added = choices[j]
                assert item == {
                    "added": added,
                    "removed": orig[len(orig) - k + j],
                    "shared": sorted(genres[added] & past),
                    "unfamiliar": sorted(genres[added] - past),
                }
            if k == 2:
                two += 1
        if reason:
            changed += 1
            block = [int(movies[-1]), int(orig[-1])]
            hidden, notes = view.show(2, block)
            assert not set(block).intersection(hidden)
            assert all(
                not set(block).intersection([x["removed"], x["added"]]) for x in notes
            )
        assert view.show() == (orig, [])
    print("VALID", w, len(uid), changed, two, flush=True)
    for name, data in [("request", requests), ("show1", render), ("combined", total)]:
        print("MS", w, name, *costs(data), flush=True)


if __name__ == "__main__":
    with patch("common.Data.__init__", side_effect=AssertionError("unexpected labels")):
        for w in (70, 80):
            verify(w)
