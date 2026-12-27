"""Read-only input checks for the two development windows. No model imports."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

import loader_guard as guard

DISPLAY = "stability/evidence/dispatch/display.json"
AUDIENCE = {70: 6299, 80: 6542}


def reference(path, n):
    # Same canonical order as display_guard.record, independent of NPZ metadata.
    sig = hashlib.sha256()
    with np.load(path, allow_pickle=False) as data:
        for key, width in (("uid", 1), ("a", 100), ("b", 100), ("c", 10)):
            x = data[key]
            shape = (n,) if width == 1 else (n, width)
            if x.shape != shape or x.dtype.kind != "i":
                raise ValueError("reference layout")
            if key == "uid" and (x[0] <= 0 or np.any(x[1:] <= x[:-1])):
                raise ValueError("audience order")
            sig.update(x.astype("<i8", copy=False).tobytes())
    return sig.hexdigest()


def scan(root, window, n, pin):
    issues = {}
    expected = pin["files"]
    optional = str(guard.OPTION)
    selector = "present"
    target = None
    for name, digest in [*expected.items(), (optional, pin["optional"]["select100.so"])]:
        path = root / name
        try:
            if name == optional:
                try:
                    path.lstat()
                except FileNotFoundError:
                    selector = "absent"
                    continue
            with path.open("rb") as stream:
                if name == DISPLAY:
                    raw = stream.read()
                    actual = hashlib.sha256(raw).hexdigest()
                else:
                    actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != digest:
                issues[name] = "digest"
            elif name == DISPLAY:
                target = json.loads(raw)["windows"][str(window)]
        except FileNotFoundError:
            issues[name] = "missing"
        except (OSError, ValueError, KeyError, TypeError):
            issues[name] = "unreadable"
    ref = f"work/dispatch/reference{window}.npz"
    try:
        observed = reference(root / ref, n)
        if target is None:
            issues[ref] = "no-trusted-target"
        elif observed != target:
            issues[ref] = "ordered-digest"
    except FileNotFoundError:
        issues[ref] = "missing"
    except Exception:
        # ZIP codecs and NumPy parsers raise different exceptions. Fail closed
        # at the input boundary. Uncaught errors would also exit 1 (base-only).
        issues[ref] = "invalid"
    if optional in issues:
        selector = "invalid"
    status = "blocked" if issues else ("base-only" if selector == "absent" else "matched")
    return dict(window=window, status=status, selector=selector, issues=issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installation", type=Path)
    root = parser.parse_args().installation
    if not root.is_absolute() or not root.is_dir():
        parser.error("an absolute installation directory is required")
    try:
        rows = [scan(root, w, n, guard.pinned(w)) for w, n in AUDIENCE.items()]
    except (OSError, ValueError, KeyError, TypeError):
        print('{"status":"blocked","reason":"catalogue or input error"}')
        return 2
    print(json.dumps(rows, sort_keys=True))
    return 2 if any(r["issues"] for r in rows) else int(any(r["selector"] == "absent" for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
