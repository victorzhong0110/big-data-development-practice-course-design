"""Render a trusted local preview.View in memory. No server or persistence."""
import json
from collections.abc import Mapping
from numbers import Integral
from pathlib import Path


def require(condition):
    if not condition:
        raise ValueError("inconsistent preview")


def label(value):
    require(isinstance(value, str) and value.strip())
    return value.strip()


def render(view, titles, hidden=()):
    return _render(view, titles, hidden, "ml32-display-1")


def render_rebuild(view, titles, hidden=()):
    return _render(view, titles, hidden, "ml32-mac-rebuild-1")


def _render(view, titles, hidden, edition):
    result = view._result
    require(result.edition == edition)
    require(isinstance(result.window, Integral) and not isinstance(result.window, bool))
    window = int(result.window)
    require(window in (70, 80))
    require(isinstance(titles, Mapping))
    require(result.execution in ("base", "base-missing-selector", "all", "w-only"))
    blocked = tuple(hidden)
    original, baseline_changes = view.show(0, blocked)
    require(baseline_changes == [])
    trial, changes = view.show(1, blocked)
    require(isinstance(changes, list) and len(original) <= 10 and len(original) == len(trial))
    for items in (original, trial):
        require(all(type(i) is int and 0 < i < 2**31 for i in items))
        require(len(set(items)) == len(items) and not set(blocked).intersection(items))
    require(original == tuple(i for i in result.c if i not in blocked))
    swap = None
    if trial != original:
        require(trial[:-1] == original[:-1] and len(changes) == 1)
        change = changes[0]
        require(isinstance(change, dict) and {"added", "removed", "shared", "unfamiliar"} <= change.keys())
        require(type(change["added"]) is int and type(change["removed"]) is int)
        require(change["added"] == trial[-1] and change["removed"] == original[-1])
        require(trial[-1] in result.b)
        swap = {"title": label(titles.get(trial[-1]))}
        for key in ("shared", "unfamiliar"):
            require(isinstance(change[key], list) and change[key])
            swap[key] = [label(s) for s in change[key]]
        require(set(swap["shared"]).isdisjoint(swap["unfamiliar"]))
    else:
        require(not changes)
    payload = dict(demo=False, edition=result.edition, window=window,
                   execution=result.execution, titles=[label(titles.get(i)) for i in original],
                   swap=swap)
    template = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
    marker = 'id="data">'
    start = template.index(marker) + len(marker)
    end = template.index("</script>", start)
    data = json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c")
    return template[:start] + data + template[end:]
