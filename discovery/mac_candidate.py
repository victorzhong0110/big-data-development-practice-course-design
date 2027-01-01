"""Standalone private rebuild study. Run in a new interpreter, never as a service."""
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import movielab
import movie_engine
import checked_replay as replay
import display_guard as display
import loader_guard as guard
import replay_preflight as pf
import unified as engine
import unified_check

STORE = engine.STORE
CAT = STORE / "mac-candidate.json"
VERSION = "ml32-mac-rebuild-1"


def build():
    current = display.record(STORE)
    display.check(current, json.loads(engine.EXPECTED.read_bytes()))
    original = json.loads(Path("stability/evidence/dispatch/display.json").read_bytes())
    for key in ("files", "windows"):
        print("DIFF", key, [k for k, v in current[key].items() if original[key].get(k) != v])
    print("HISTORICAL", display.frozen_status(STORE / "reference.log"))
    pins = {str(w): unified_check.package(w) for w in pf.AUDIENCE}
    with CAT.open("x") as out:
        json.dump(pins, out, sort_keys=True, indent=2)
        out.write("\n")
    print("LOCAL ONLY", VERSION, display.digest(CAT))


def run(digest, window=None):
    raw = CAT.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("local candidate changed")
    pins = json.loads(raw)
    base = Path.cwd()
    scratch = Path(os.environ["TMPDIR"])
    for w, n in pf.AUDIENCE.items():
        pin = pins[str(w)]
        if pin["edition"] != VERSION or set(pin["files"]) != set(map(str, engine.required(w))):
            raise ValueError("candidate layout")
        if window is not None and w != window:
            continue
        if window is None:
            if pf.scan(base, w, n, pin)["status"] != "matched":
                raise ValueError("candidate inputs")
            ref = replay.verified_rows(base, w, n, pin)
        with guard.stage(base, scratch, pin, engine.required(w)) as root:
            index = engine.Index(w, VERSION, pin, root)
            if window is not None:
                worker = engine.Worker(index, "base")
                ask = movie_engine.projector(worker, index, w, VERSION,
                                             Path(os.environ["ML32"]), source="rebuild")
                def request(uid, hidden, *, preview=False):
                    return ask(uid, movie_engine.validate(uid, hidden), preview)
                movielab.serve(request, sys.stdin, movielab.emit)
                return
            print("OPEN", w, flush=True)
            rows = replay.compare(index, engine.Worker, ref, ("base", "w-only", "all"), w, VERSION)
            print(json.dumps(dict(window=w, rows=rows)), flush=True)
            if any(any(row["mismatches"].values()) for row in rows):
                raise ValueError("ordered lists differ")
            del index
    print("MATCHED", VERSION, digest)


if __name__ == "__main__":
    # Process-local research namespace. No change to the fixed-inventory reader,
    # official catalogue, service entry point or original display file.
    engine.VERSION = VERSION
    engine.EXPECTED = STORE / "mac-display.json"
    pf.DISPLAY = str(engine.EXPECTED)
    if sys.argv[1:] == ["build"]:
        build()
    elif len(sys.argv) == 3 and sys.argv[1] == "compare":
        run(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == "ask" and sys.argv[3] in ("70", "80"):
        run(sys.argv[2], int(sys.argv[3]))
    else:
        raise SystemExit("build | compare LOCAL_SHA256 | ask LOCAL_SHA256 70|80")
