"""Read-only, opt-in view over a single response. No stored feedback or label reads."""

import numpy as np
from content import interests, load_catalogue
from tail_policy import explore
from unified import Worker, digest, open_index

MOVIES = "b37ca1abc7798de741138ed252b62f69f7e37c84b8a8fab1b82d409b4c6c5cc2"


def checked_catalogue(path):
    if digest(path / "movies.csv") != MOVIES:
        raise ValueError("catalogue mismatch")
    return load_catalogue(path)


def options(limit, hidden):
    if type(limit) is not int or limit not in (0, 1, 2):
        raise ValueError("choose zero, one, or two optional seats")
    values = tuple(hidden)
    if any(type(i) is not int or not 0 < i <= 2147483647 for i in values):
        raise ValueError("invalid hidden item")
    return frozenset(values)


class Session:
    def __init__(self, window, edition, directory):
        self.cat = checked_catalogue(directory)
        self.worker = Worker(open_index(window, edition), "all")

    def request(self, uid):
        result = self.worker.recommend(uid)
        d = self.worker.index.d
        i = np.searchsorted(d.uid, uid)
        sl = slice(*d.seen.indptr[i : i + 2])
        liked = d.ids[d.m[sl][d.r[sl] >= 4]]
        return View(result, self.cat, liked)


class View:
    def __init__(self, result, cat, liked):
        self._result = result
        self._cat = cat
        self._liked = liked

    def show(self, limit=0, hidden=()):
        blocked = options(limit, hidden)
        c = tuple(x for x in self._result.c if x not in blocked)
        if not limit:
            return c, []
        b = tuple(x for x in self._result.b if x not in blocked)
        p = interests(self._cat, self._liked)
        return explore(c, b, p, self._cat, limit)
