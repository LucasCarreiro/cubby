from __future__ import annotations

import pytest

from cubby import STRATEGIES, HashMap
from cubby.engines import DELETED, EMPTY, ChainingIndex, LinearIndex, RobinHoodIndex


@pytest.fixture(params=list(STRATEGIES))
def strategy(request: pytest.FixtureRequest) -> str:
    return request.param


@pytest.fixture
def fruit(strategy: str) -> HashMap:
    return HashMap(
        [("apple", 3), ("banana", 12), ("cherry", 40), ("date", None)],
        strategy=strategy,
    )


def same_home(key: object) -> int:
    return 0


def by_value(key: int) -> int:
    return key


def check_invariants(table: HashMap) -> None:
    index = table._index
    entries = table._entries
    live = [entry for entry in entries if entry is not None]
    assert len(table) == len(live) == table._live == index.count
    assert table._holes == entries.count(None)
    assert not entries or entries[-1] is not None
    assert index.occupied <= index.capacity * table.max_load + 1e-9
    for position, entry in enumerate(entries):
        if entry is not None:
            digest, key, _ = entry
            assert index.find(digest, key, entries) == position
    capacity = index.capacity
    if isinstance(index, ChainingIndex):
        for slot, bucket in enumerate(index.buckets):
            for position in bucket:
                assert entries[position][0] % capacity == slot
        return
    assert EMPTY in index.table
    assert index.tombstones == index.table.count(DELETED)
    if isinstance(index, LinearIndex):
        for slot, position in enumerate(index.table):
            if position >= 0:
                home = entries[position][0] % capacity
                walk = home
                while walk != slot:
                    assert index.table[walk] != EMPTY
                    walk = (walk + 1) % capacity
    if isinstance(index, RobinHoodIndex):
        assert index.tombstones == 0
        for slot, position in enumerate(index.table):
            if position == EMPTY:
                assert index.distance[slot] == 0
                continue
            home = entries[position][0] % capacity
            assert index.distance[slot] == (slot - home) % capacity
            following = (slot + 1) % capacity
            if index.table[following] != EMPTY:
                assert index.distance[following] <= index.distance[slot] + 1


@pytest.fixture
def verify():
    return check_invariants
