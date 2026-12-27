"""Render a trusted local preview.View in memory. No server or persistence."""
import json
from pathlib import Path


def require(condition):
    if not condition:
        raise ValueError("inconsistent preview")


def label(value):
    require(isinstance(value, str) and value.strip())
    return value


def render(view, titles, hidden=()):
    result = view._result
    require(result.edition == "ml32-display-1")
    require(type(result.window) is int and result.window in (70, 80))
    require(result.execution in ("base", "base-missing-selector", "all"))
    blocked = tuple(hidden)
    original, empty = view.show(0, blocked)
    trial, changes = view.show(1, blocked)
    require(not empty and len(original) <= 10 and len(original) == len(trial))
    for items in (original, trial):
        require(all(type(i) is int and 0 < i < 2**31 for i in items))
        require(len(set(items)) == len(items) and not set(blocked).intersection(items))
    require(original == tuple(i for i in result.c if i not in blocked))
    swap = None
    if trial != original:
        require(trial[:-1] == original[:-1] and len(changes) == 1)
        change = changes[0]
        require(change["added"] == trial[-1] and change["removed"] == original[-1])
        require(trial[-1] in result.b)
        swap = {"title": label(titles[trial[-1]])}
        for key in ("shared", "unfamiliar"):
            require(isinstance(change[key], list) and change[key])
            swap[key] = [label(s) for s in change[key]]
        require(set(swap["shared"]).isdisjoint(swap["unfamiliar"]))
    else:
        require(not changes)
    payload = dict(demo=False, edition=result.edition, window=result.window,
                   execution=result.execution, titles=[label(titles[i]) for i in original],
                   swap=swap)
    template = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
    marker = 'id="data">'
    start = template.index(marker) + len(marker)
    end = template.index("</script>", start)
    data = json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c")
    return template[:start] + data + template[end:]
