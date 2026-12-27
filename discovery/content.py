"""Content metadata and post-ranking policies. No future labels in this module."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

CUT = {70: 1476381981, 80: 1538547585}
END = {70: 1538547585, 80: 1604590052}
SEEDS = (7, 23, 79, 191, 503)
MISSING = "(no genres listed)"


def unit(x):
    d = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.where(d == 0, 1, d)


class Catalogue:
    def __init__(self, table):
        if table.movieId.duplicated().any() or (table.movieId <= 0).any():
            raise ValueError("invalid movie identifiers")
        self.names = tuple(
            sorted(
                {
                    g
                    for row in table.genres
                    for g in row.split("|")
                    if g and g != MISSING
                }
            )
        )
        if len(self.names) > 31:
            raise ValueError("genre dictionary too large")
        self.lookup = {g: 1 << i for i, g in enumerate(self.names)}
        self.code = np.zeros(int(table.movieId.max()) + 2, "u4")
        self.code[table.movieId] = [self.encode(row.split("|")) for row in table.genres]
        self.years = np.zeros(len(self.code), "i4")
        self.years[table.movieId] = (
            table.title.str.extract(r"\((\d{4})\)\s*$", expand=False)
            .fillna("0")
            .astype(int)
        )
        self.bits = 1 << np.arange(len(self.names), dtype="u4")

    def encode(self, genres):
        mask = 0
        for tag in genres:
            mask |= self.lookup.get(tag, 0)
        return mask

    def decode(self, mask):
        return [g for g in self.names if mask & self.lookup[g]]

    def vectors(self, code):
        return unit(((np.asarray(code)[..., None] & self.bits) > 0).astype(float))

    def reason(self, h, mid):
        bits = int(self.code[mid])
        return {"shared": self.decode(bits & h), "unfamiliar": self.decode(bits & ~h)}


def load_catalogue(path):
    return Catalogue(pd.read_csv(path / "movies.csv", keep_default_na=False))


def dense_profile(vectors, timestamps=None):
    if timestamps is None:
        return unit(vectors.sum(axis=0))
    times = np.asarray(timestamps, dtype=float)
    if not len(times):
        return np.zeros(vectors.shape[1])
    return unit(np.exp2((times - times.max()) / (365 * 86400)) @ vectors)


class ColdIndex:
    """Allow insertion by local id and types before a movie receives any feedback."""

    def __init__(self, catalogue, ids, codes, global_vector):
        self.catalogue = catalogue
        self.ids = np.asarray(ids, dtype="i4")
        if (
            len(self.ids) != len(codes)
            or len(set(self.ids)) != len(self.ids)
            or np.any(self.ids <= 0)
        ):
            raise ValueError("invalid cold catalogue")
        self.vec = catalogue.vectors(codes)
        self.prior = unit(global_vector)
        self.ties = np.random.default_rng(104).permutation(len(ids))

    def append(self, mid, genres):
        if type(mid) is not int or mid <= 0 or mid > 2147483647 or mid in self.ids:
            raise ValueError("invalid or existing id")
        if not isinstance(genres, (tuple, list)) or any(
            not isinstance(g, str) for g in genres
        ):
            raise ValueError("expected a list of genre names")
        ids = np.append(self.ids, np.int32(mid))
        vec = np.vstack(
            [self.vec, self.catalogue.vectors(self.catalogue.encode(genres))]
        )
        # Insert a tie key without reordering any pair of existing movies.
        key = np.random.default_rng([104, mid]).integers(len(ids))
        ties = np.append(self.ties + (self.ties >= key), key)
        self.ids, self.vec, self.ties = ids, vec, ties

    def rank(self, profile, excluded, limit=100, override=None):
        if profile is None or not np.any(profile):
            profile = self.prior
        scores = self.vec @ profile if override is None else override
        ok = ~np.isin(self.ids, excluded)
        order = np.lexsort((self.ties, -scores))
        return self.ids[order[ok[order]][:limit]]


@dataclass(frozen=True)
class Profile:
    known: int
    rare: int
    n: int


def interests(cat, liked):
    codes = cat.code[liked]
    codes = codes[codes > 0]
    if not len(codes):
        return Profile(0, 0, 0)
    freq = np.count_nonzero((codes[:, None] & cat.bits) > 0, axis=0)
    return Profile(
        int(np.bitwise_or.reduce(codes)),
        int(cat.bits[freq * 20 <= len(codes)].sum()),
        len(codes),
    )
