"""One request yields three ordered lists and an optional private C preview."""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path

EDITION = "ml32-display-1"
MODES = ("base", "all", "w-only")


def validate(uid, hidden):
    values = tuple(hidden)
    if any(type(x) is not int or not 0 < x < 2**31 for x in (uid, *values)):
        raise ValueError("invalid identifier")
    return frozenset(values)


@dataclass(frozen=True)
class Response:
    source: str
    edition: str
    window: int
    execution: str
    routes: tuple
    a: tuple
    b: tuple
    c: tuple
    html: str | None = None

    def movies(self, policy="C"):
        if policy not in ("A", "B", "C"):
            raise ValueError("unknown policy")
        return getattr(self, policy.lower())


def connect(stack, window, edition, installation, scratch, catalogue, mode):
    from unified import checked_index, Worker

    if type(window) is not int or window not in (70, 80) or edition != EDITION or mode not in MODES:
        raise ValueError("unavailable configuration")
    index = stack.enter_context(checked_index(
        window, edition, installation=installation, scratch=scratch))
    worker = Worker(index, mode)
    return projector(worker, index, window, edition, catalogue)


def projector(worker, index, window, edition, catalogue, *, source="live"):
    import numpy as np
    if (source, edition) not in (("live", EDITION), ("rebuild", "ml32-mac-rebuild-1")):
        raise ValueError("source and edition disagree")
    if catalogue is not None:
        from preview import MOVIES, View
        from content import Catalogue
        if source == "live":
            from browser.render import render
        else:
            from browser.render import render_rebuild as render
        import pandas as pd
        path = Path(catalogue)
        if not path.is_absolute():
            raise ValueError("absolute catalogue directory required")
        raw = (path / "movies.csv").read_bytes()
        if sha256(raw).hexdigest() != MOVIES:
            raise ValueError("catalogue mismatch")
        table = pd.read_csv(BytesIO(raw), keep_default_na=False)
        cat = Catalogue(table)
        titles = dict(zip(table.movieId, table.title, strict=True))
    def project(uid, blocked, preview=False):
        if preview and catalogue is None:
            raise ValueError("catalogue required")
        result = worker.recommend(uid)
        if (result.edition, result.window, result.execution) != (edition, window, worker.mode):
            raise ValueError("response mismatch")
        html = None
        if preview:
            d = index.d
            i = int(np.searchsorted(d.uid, uid))
            if i >= len(d.uid) or d.uid[i] != uid:
                raise KeyError("unknown snapshot user")
            start, end = d.seen.indptr[i:i+2]
            if start >= end:
                raise ValueError("empty history")
            liked = d.ids[d.m[start:end][d.r[start:end] >= 4]]
            html = render(View(result, cat, liked), titles, blocked)
        lists = tuple(tuple(mid for mid in result.movies(k) if mid not in blocked) for k in "ABC")
        return Response(source, edition, window, worker.mode, result.routes, *lists, html)
    return project


@contextmanager
def session(*, archive=None, installation=None, scratch=None, window=None,
            catalogue=None, mode="base"):
    """Select one source explicitly. Never substitute cached results for model errors."""
    with ExitStack() as stack:
        if archive is not None:
            if any(v is not None for v in (installation, scratch, window, catalogue)) or mode != "base":
                raise ValueError("mixed sources")
            from p4_archive import load
            project = load(Path(archive))
        else:
            if installation is None or scratch is None:
                raise ValueError("missing installation or scratch")
            project = connect(stack, window, EDITION, installation, scratch, catalogue, mode)

        def request(uid, hidden=(), *, preview=False):
            if project is None:
                raise RuntimeError("closed engine")
            return project(uid, validate(uid, hidden), preview)
        try:
            yield request
        finally:
            project = None
