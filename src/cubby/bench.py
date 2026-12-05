from __future__ import annotations

import math
import time
from collections.abc import Callable, MutableMapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any

from cubby.hashing import Hasher
from cubby.hashmap import DEFAULT_MAX_LOAD, HashMap
from cubby.keys import absent_keys

PHASES = ("insert", "hit", "miss", "delete")


@dataclass(frozen=True)
class Timing:
    name: str
    insert_ns: float
    hit_ns: float
    miss_ns: float
    delete_ns: float

    @property
    def total_ns(self) -> float:
        return self.insert_ns + self.hit_ns + self.miss_ns + self.delete_ns

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "insert_ns": round(self.insert_ns, 1),
            "hit_ns": round(self.hit_ns, 1),
            "miss_ns": round(self.miss_ns, 1),
            "delete_ns": round(self.delete_ns, 1),
        }


def _measure(
    factory: Callable[[], MutableMapping[Any, Any]],
    keys: Sequence[Any],
    misses: Sequence[Any],
    clock: Callable[[], float],
) -> list[float]:
    table = factory()
    started = clock()
    for key in keys:
        table[key] = key
    inserted = clock()
    for key in keys:
        table[key]
    found = clock()
    for key in misses:
        key in table
    missed = clock()
    for key in keys:
        del table[key]
    deleted = clock()
    if len(table):
        raise AssertionError(f"{len(table)} keys left behind after deleting every key")
    return [inserted - started, found - inserted, missed - found, deleted - missed]


def run_benchmark(
    keys: Sequence[Any],
    strategies: Sequence[str],
    repeat: int = 3,
    max_load: float = DEFAULT_MAX_LOAD,
    hasher: str | Hasher | None = None,
    include_dict: bool = True,
    clock: Callable[[], float] = time.perf_counter,
) -> list[Timing]:
    if repeat < 1:
        raise ValueError(f"repeat must be at least 1, got {repeat}")
    contenders: list[tuple[str, Callable[[], MutableMapping[Any, Any]]]] = []
    if include_dict:
        contenders.append(("dict", dict))
    for strategy in strategies:
        HashMap(strategy=strategy, max_load=max_load, hasher=hasher)
        contenders.append((strategy, partial(HashMap, strategy=strategy, max_load=max_load, hasher=hasher)))
    misses = absent_keys(keys, len(keys))
    count = max(len(keys), 1)
    timings = []
    for name, factory in contenders:
        best = [math.inf] * len(PHASES)
        for _ in range(repeat):
            measured = _measure(factory, keys, misses, clock)
            best = [min(old, new) for old, new in zip(best, measured)]
        per_key = [seconds / count * 1e9 for seconds in best]
        timings.append(Timing(name, *per_key))
    return timings
