"""Read P4 round 2 data only. No HTML or JavaScript execution."""
import base64
import gzip
import json
from io import BytesIO

from display_policy import compose
from movie_engine import Response, validate

MARKER = b'<script id="data" type="application/octet-stream">'


def parse(path):
    with path.open("rb") as source:
        data = source.read(32 * 1024**2 + 1)
    if len(data) > 32 * 1024**2 or data.count(MARKER) != 1:
        raise ValueError("invalid container")
    payload, end, _ = data.split(MARKER)[1].partition(b"</script>")
    if not end:
        raise ValueError("incomplete container")
    blob = base64.b64decode(b"".join(payload.split()), validate=True)
    with gzip.GzipFile(fileobj=BytesIO(blob)) as stream:
        raw = stream.read(64 * 1024**2 + 1)
    if len(raw) > 64 * 1024**2:
        raise ValueError("oversized payload")
    return json.loads(raw)


def rebuild(profile, films):
    uid, history, _, size, _, pool, stored = profile
    validate(uid, ())
    if any(type(x) is not int or x < 0 for x in (history, size)):
        raise ValueError("invalid profile")
    seen = set()
    maps = [{}, {}]
    for row in pool:
        mid = row[0]
        validate(mid, ())
        if len(row) != 10 or str(mid) not in films or mid in seen:
            raise ValueError("invalid movie")
        seen.add(mid)
        for ranks, rank in zip(maps, row[1:3], strict=True):
            if type(rank) is not int or rank < 0 or rank > size:
                raise ValueError("invalid rank")
            if 0 < rank <= 30:
                if rank in ranks:
                    raise ValueError("duplicate rank")
                ranks[rank] = mid
    slots = range(1, min(30, size) + 1)
    if any(set(ranks) != set(slots) for ranks in maps):
        raise ValueError("missing ranks")
    a, b = (tuple(ranks[i] for i in slots) for ranks in maps)
    c = compose(a, b, history)
    validate(uid, stored)
    if c != tuple(stored):
        raise ValueError("C drift")
    return uid, (a[:10], b[:10], c)


def read_all(path):
    data = parse(path)
    profiles = data["profiles"]
    if len(profiles) != 6542:
        raise ValueError("expected t80 archive")
    rows = {}
    for profile in profiles:
        uid, rankings = rebuild(profile, data["films"])
        if uid in rows:
            raise ValueError("duplicate user")
        rows[uid] = rankings
    return rows


def load(path):
    rows = read_all(path)

    def project(uid, blocked, preview):
        if preview:
            raise ValueError("no full history in archive")
        if uid not in rows:
            raise KeyError("unknown snapshot user")
        visible = (tuple(mid for mid in rank if mid not in blocked) for rank in rows[uid])
        return Response("archive", "p4-round2", 80, "cached", (), *visible)
    return project
