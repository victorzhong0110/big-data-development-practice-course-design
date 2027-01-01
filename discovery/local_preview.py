"""One pinned, local, read-only preview. No server, cache or file output."""
from contextlib import contextmanager, ExitStack
from movie_engine import connect as _connect, validate, MODES


@contextmanager
def local_preview(window, edition, *, installation, scratch, catalogue,
                  legacy, record, mode="base"):
    """Yield page(uid, hidden=()). legacy(uid, blocked) must honor the same exclusions."""
    with ExitStack() as stack:
        project = None
        try:
            if type(window) is not int or window not in (70, 80) or edition != "ml32-display-1":
                raise ValueError("unavailable snapshot")
            if mode not in MODES:
                raise ValueError("unknown execution")
            project = _connect(stack, window, edition, installation, scratch, catalogue, mode)
        except Exception as exc:
            stack.close()
            record("load:" + type(exc).__name__)

        closed = False

        def page(uid, hidden=()):
            if closed:
                raise RuntimeError("closed preview")
            blocked = validate(uid, hidden)
            if project is not None:
                try:
                    return project(uid, blocked, True).html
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
