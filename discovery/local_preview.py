"""One pinned, local, read-only preview. No server, cache or file output."""
from contextlib import contextmanager, ExitStack
from hashlib import sha256
from io import BytesIO
from pathlib import Path


def _connect(stack, window, edition, installation, scratch, catalogue, mode):
    # Keep missing optional research dependencies inside the fallback boundary.
    from unified import checked_index, Worker
    from preview import MOVIES, View
    from content import Catalogue
    from browser.render import render
    import numpy as np
    import pandas as pd

    path = Path(catalogue)
    if not path.is_absolute():
        raise ValueError("absolute catalogue directory required")
    raw = (path / "movies.csv").read_bytes()
    if sha256(raw).hexdigest() != MOVIES:
        raise ValueError("catalogue mismatch")
    # Parse exactly the verified bytes for both titles and genre codes.
    table = pd.read_csv(BytesIO(raw), keep_default_na=False)
    cat = Catalogue(table)
    titles = dict(zip(table.movieId, table.title, strict=True))
    index = stack.enter_context(checked_index(
        window, edition, installation=installation, scratch=scratch))
    worker = Worker(index, mode)

    def project(uid, hidden):
        result = worker.recommend(uid)
        if (result.edition, result.window, result.execution) != (edition, window, worker.mode):
            raise ValueError("response mismatch")
        d = index.d
        i = int(np.searchsorted(d.uid, uid))
        if i >= len(d.uid) or d.uid[i] != uid:
            raise KeyError("unknown snapshot user")
        start, end = d.seen.indptr[i:i+2]
        if start >= end:
            raise ValueError("empty history")
        liked = d.ids[d.m[start:end][d.r[start:end] >= 4]]
        return render(View(result, cat, liked), titles, hidden)

    return project


@contextmanager
def local_preview(window, edition, *, installation, scratch, catalogue,
                  legacy, record, mode="base"):
    """Yield page(uid, hidden=()). legacy(uid, blocked) must honor the same exclusions."""
    with ExitStack() as stack:
        project = None
        try:
            if type(window) is not int or window not in (70, 80) or edition != "ml32-display-1":
                raise ValueError("unavailable snapshot")
            if mode not in ("base", "all"):
                raise ValueError("unknown execution")
            project = _connect(stack, window, edition, installation, scratch, catalogue, mode)
        except Exception as exc:
            stack.close()
            record("load:" + type(exc).__name__)

        closed = False

        def page(uid, hidden=()):
            if closed:
                raise RuntimeError("closed preview")
            values = tuple(hidden)
            if any(type(x) is not int or not 0 < x < 2**31 for x in (uid, *values)):
                raise ValueError("invalid identifier")
            blocked = frozenset(values)
            if project is not None:
                try:
                    return project(uid, blocked)
                except Exception as exc:
                    record("unavailable-user" if isinstance(exc, KeyError)
                           and exc.args == ("unknown snapshot user",)
                           else "preview:" + type(exc).__name__)
            return legacy(uid, blocked)

        try:
            yield page
        finally:
            closed = True
            project = None
