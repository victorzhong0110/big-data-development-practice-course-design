"""Offline serving for one pinned research edition. No labels or precomputed lists at inference."""

import ctypes as ct
from collections import Counter
from contextlib import contextmanager
import loader_guard as guard
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

import lightgbm as lgb
import numpy as np
from bridge import rank_display
from dispatch import freeze
from display_guard import digest
from engine import ROOT, Engine, best, ptr
from exact import Stream, request
from pools import compact
from scipy.sparse import load_npz
from selector import Selector

VERSION = "ml32-display-1"
CUT = {70: 1476381981, 80: 1538547585}
STORE = Path("work/dispatch")
EXPECTED = Path("stability/evidence/dispatch/display.json")


def required(w):
    base = ROOT / str(w)
    return [
        EXPECTED,
        STORE / "cross.txt",
        ROOT / "score.so",
        STORE / "stream.so",
        STORE / f"history{w}.npz",
        *(
            base / (k + ".npy")
            for k in ("ease", "pick", "near", "sim", "users42", "items42")
        ),
        *(base / (k + ".npz") for k in ("tag", "profile", "post")),
    ]


def manifest(w):
    return {
        "edition": VERSION,
        "window": w,
        "cut": CUT[w],
        "seed": 42,
        "default": "C",
        "files": {str(p): digest(p) for p in required(w)},
        "optional": {"select100.so": digest(STORE / "select100.so")},
    }


def verify(w, version, pin, root=Path(".")):
    if version != VERSION or w not in CUT:
        raise ValueError("unavailable edition or window")
    if (
        pin.get("edition"),
        pin.get("window"),
        pin.get("cut"),
        pin.get("seed"),
        pin.get("default"),
    ) != (VERSION, w, CUT[w], 42, "C"):
        raise ValueError("edition mismatch")
    if pin.get("files") != {str(p): digest(root / p) for p in required(w)}:
        raise ValueError("required artifact mismatch")
    if set(pin.get("optional", {})) != {"select100.so"}:
        raise ValueError("incomplete optional manifest")


def selectors(mode, expected, store=STORE):
    if mode == "base":
        return "base", best, compact
    if mode not in ("all", "w-only"):
        raise ValueError("unknown execution mode")
    try:
        if digest(store / "select100.so") != expected:
            raise ValueError("selector mismatch")
    except FileNotFoundError:
        return "base-missing-selector", best, compact
    s = Selector(store)
    return mode, s.primary, s.aux if mode == "all" else compact


class Index:
    """Own the arrays for all native pointers. The table contains only eligible histories."""

    aux = Engine.aux
    common = Engine.common

    def __init__(self, w, version, pin, root=Path(".")):
        verify(w, version, pin, root)
        self.store = root / STORE
        self.w, self.version, self.cut = w, version, CUT[w]
        self.selector_hash = pin["optional"]["select100.so"]
        # Retain the validated model text for independent per-worker boosters.
        self.model_text = (self.store / "cross.txt").read_text()
        with np.load(self.store / f"history{w}.npz", allow_pickle=False) as z:
            d = self.d = SimpleNamespace(
                uid=z["uid"],
                ids=z["ids"],
                m=z["m"],
                r=z["r"],
                t=z["t"],
                seen=SimpleNamespace(indptr=z["indptr"]),
                eval=np.arange(len(z["uid"])),
            )
            self.itemx = z["itemx"]
        guard.history(d, self.itemx)
        self.n = len(d.ids)
        if (
            np.any(np.diff(d.uid) <= 0)
            or np.any(np.diff(d.ids) <= 0)
            or len(d.seen.indptr) != len(d.uid) + 1
            or d.seen.indptr[0] != 0
            or d.seen.indptr[-1] != len(d.m)
            or np.any(np.diff(d.seen.indptr) <= 0)
            or not len(d.m) == len(d.r) == len(d.t)
            or d.m.dtype != np.int32
            or np.any(d.t >= self.cut)
            or d.m.min() < 0
            or d.m.max() >= self.n
        ):
            raise ValueError("invalid history")
        p = root / ROOT / str(w)

        def load(name, dtype, shape):
            a = np.load(p / (name + ".npy"), mmap_mode="r", allow_pickle=False)
            if (
                a.dtype != np.dtype(dtype)
                or a.shape != shape
                or not a.flags.c_contiguous
                or not a.flags.aligned
            ):
                raise ValueError("layout: " + name)
            if a.dtype.kind == "f" and name != "sim":
                guard.finite(name, a)
            return a

        self.ease = load("ease", "f4", (10000, 10000))
        self.pick = load("pick", "i4", (10000,))
        self.near = load("near", "i4", (self.n, 100))
        self.sim = load("sim", "f8", (self.n, 100))
        self.user = load("users42", "f4", (len(d.uid), 16))
        self.item = load("items42", "f4", (self.n, 16))
        guard.neighbors(self.near, self.sim, self.n)
        if (
            len(np.unique(self.pick)) != len(self.pick)
            or self.pick.min() < 0
            or self.pick.max() >= self.n
        ):
            raise ValueError("index range")
        self.inv = np.full(self.n, -1, "i4")
        self.inv[self.pick] = np.arange(len(self.pick))
        self.valid = self.item.any(1)
        self.tag, self.post, self.prof = [
            load_npz(p / (k + ".npz")) for k in ("tag", "post", "profile")
        ]
        if (
            self.tag.shape[0] != self.n
            or self.post.shape != self.tag.shape[::-1]
            or self.prof.shape != (len(d.uid), self.tag.shape[1])
        ):
            raise ValueError("tag dimensions")
        self.pointers = []
        for mat in (self.tag, self.post, self.prof):
            if mat.format != "csr":
                raise ValueError("CSR required")
            mat.check_format(full_check=True)
            guard.finite("sparse", mat.data)
            for a, dt in ((mat.indptr, "i4"), (mat.indices, "i4"), (mat.data, "f4")):
                if (
                    a.dtype != np.dtype(dt)
                    or not a.flags.c_contiguous
                    or not a.flags.aligned
                ):
                    raise ValueError("sparse layout")
                if mat is not self.prof:
                    self.pointers.append(ptr(a))
        self.lib = ct.CDLL(str((root / ROOT / "score.so").resolve()))
        self.scan = self.lib.scan
        self.scan.restype = None
        self.scan.argtypes = (
            [ct.c_int] * 5 + [ct.c_void_p] * 13 + [ct.c_int] + [ct.c_void_p] * 5
        )
        self.readonly = freeze(self)


@dataclass(frozen=True)
class Recommendation:
    edition: str
    window: int
    execution: str
    a: tuple
    b: tuple
    c: tuple
    routes: tuple = ()

    def movies(self, policy="C"):
        if policy not in ("A", "B", "C"):
            raise ValueError("unknown display policy")
        return {"A": self.a, "B": self.b, "C": self.c}[policy]


class Worker:
    def __init__(self, index, mode="base"):
        self.index = index
        self.mode, self.primary, self.aux = selectors(mode, index.selector_hash, index.store)
        self.stream = Stream(index.store)
        self.route_counts = Counter()
        self.model = lgb.Booster(model_str=index.model_text)
        if self.model.num_feature() != 14:
            raise ValueError("feature count")
        self.lock = Lock()

    def recommend(self, uid):
        if not isinstance(uid, (int, np.integer)) or isinstance(uid, (bool, np.bool_)):
            raise TypeError("integer user id required")
        e = self.index
        i = np.searchsorted(e.d.uid, uid)
        if i >= len(e.d.uid) or e.d.uid[i] != uid:
            raise KeyError("unknown snapshot user")
        with self.lock:
            trace = guard.CheckedTrace(self.mode)
            q = request(e, i, self.stream,
                        primary_picker=lambda z: trace.call("W", self.primary, z))
            lists = rank_display(e, q, lambda j, z: trace.call("DST"[j], self.aux, z),
                                 self.model)
            routes = tuple(trace.paths.items())
            self.route_counts.update(routes)
        return Recommendation(
            e.version, e.w, self.mode, *(tuple(map(int, x)) for x in lists), routes=routes
        )

    def batch(self, uids):
        for uid in uids:
            yield self.recommend(uid)


def open_index(w, version):
    """Open a pinned window, independent of private training and validation targets."""
    import json

    if version != VERSION or w not in CUT:
        raise ValueError("unavailable edition or window")
    pins = json.loads(Path("stability/evidence/unified/candidate.json").read_text())
    return Index(w, version, pins[str(w)])


@contextmanager
def checked_index(w, version, *, installation, scratch):
    """Keep all workers inside the context. Installation and scratch are operator inputs."""
    if type(w) is not int or w not in CUT or version != VERSION:
        raise ValueError("unavailable edition or window")
    pin = guard.pinned(w)
    with guard.stage(installation, scratch, pin, required(w)) as root:
        yield Index(w, version, pin, root)


@contextmanager
def local_reader(w, version, *, installation, scratch, legacy, record, mode="base"):
    """Yield a local callable for trusted inputs. Keep the existing reader independent."""
    from contextlib import ExitStack

    with ExitStack() as stack:
        try:
            index = stack.enter_context(checked_index(
                w, version, installation=installation, scratch=scratch))
            worker = Worker(index, mode)
        except Exception as exc:
            # Only the optional research path is inside this exception boundary.
            stack.close()
            record("load:" + type(exc).__name__)
            worker = None

        closed = False

        def read(uid, policy="C"):
            if closed:
                raise RuntimeError("closed reader")
            if policy not in ("A", "B", "C"):
                raise ValueError("unknown display policy")
            if type(uid) is not int or not 0 < uid < 2**31:
                raise ValueError("invalid user")
            if worker is None:
                return legacy(uid, policy)
            try:
                result = worker.recommend(uid)
            except Exception as exc:
                reason = ("unavailable-user" if isinstance(exc, KeyError)
                          and exc.args == ("unknown snapshot user",)
                          else "score:" + type(exc).__name__)
                record(reason)
                return legacy(uid, policy)
            return dict(edition=result.edition, window=result.window, execution=result.execution,
                        policy=policy, movies=result.movies(policy), routes=dict(result.routes))
        try:
            yield read
        finally:
            closed = True
            worker = None
