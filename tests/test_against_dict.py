from __future__ import annotations

import random
import zlib

import pytest
from conftest import check_invariants

from cubby import STRATEGIES, HashMap


def few_homes(key: int) -> int:
    return key % 5


def negative_digests(key: int) -> int:
    return -(key * 7919) - 1


HASHERS = {"builtin": None, "stable": "stable", "few-homes": few_homes, "negative": negative_digests}


def run_script(table: HashMap, seed: int, steps: int) -> None:
    rng = random.Random(seed)
    reference: dict[int, int] = {}
    for step in range(steps):
        key = rng.randrange(150)
        roll = rng.random()
        if roll < 0.45:
            table[key] = step
            reference[key] = step
        elif roll < 0.65:
            assert table.pop(key, None) == reference.pop(key, None)
        elif roll < 0.72:
            if key in reference:
                del table[key]
                del reference[key]
            else:
                with pytest.raises(KeyError):
                    del table[key]
        elif roll < 0.76 and reference:
            assert table.popitem() == reference.popitem()
        elif roll < 0.8:
            assert table.setdefault(key, -step) == reference.setdefault(key, -step)
        elif roll < 0.801:
            table.clear()
            reference.clear()
        elif roll < 0.81:
            table.compact()
        else:
            assert table.get(key, "missing") == reference.get(key, "missing")
            assert (key in table) == (key in reference)
        assert len(table) == len(reference)
        if step % 250 == 0:
            check_invariants(table)
            assert list(table.items()) == list(reference.items())
    check_invariants(table)
    assert list(table.items()) == list(reference.items())
    assert table == reference


@pytest.mark.parametrize("hasher", list(HASHERS))
@pytest.mark.parametrize("max_load", [0.25, 0.75, 0.95])
@pytest.mark.parametrize("strategy", list(STRATEGIES))
def test_behaves_like_dict(strategy: str, max_load: float, hasher: str) -> None:
    table = HashMap(strategy=strategy, max_load=max_load, hasher=HASHERS[hasher], capacity=2)
    run_script(table, seed=zlib.crc32(f"{strategy}/{max_load}/{hasher}".encode()), steps=4000)


@pytest.mark.parametrize("max_load", [1.0, 3.0, 8.0])
def test_dense_chaining_behaves_like_dict(max_load: float) -> None:
    table = HashMap(strategy="chaining", max_load=max_load, capacity=1)
    run_script(table, seed=int(max_load * 10), steps=4000)
