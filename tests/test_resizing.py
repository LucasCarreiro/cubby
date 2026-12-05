from __future__ import annotations

import pytest
from conftest import same_home

from cubby import HashMap


def test_grows_once_the_load_limit_is_passed(strategy: str) -> None:
    table = HashMap(strategy=strategy, capacity=8, max_load=0.75)
    for number in range(6):
        table[number] = number
    assert table.capacity == 8
    table[6] = 6
    assert table.capacity == 16


def test_capacity_doubles(strategy: str) -> None:
    table = HashMap(strategy=strategy, capacity=3, max_load=0.5)
    seen = []
    for number in range(100):
        table[number] = number
        if not seen or seen[-1] != table.capacity:
            seen.append(table.capacity)
    assert seen == [3, 6, 12, 24, 48, 96, 192, 384]


def test_load_never_passes_the_limit(strategy: str, verify) -> None:
    table = HashMap(strategy=strategy, max_load=0.6, hasher="stable")
    for number in range(1000):
        table[f"key-{number}"] = number
        assert table.load_factor <= 0.6
    verify(table)


def test_shrinks_after_most_keys_are_removed(strategy: str, verify) -> None:
    table = HashMap({number: number for number in range(1000)}, strategy=strategy)
    grown = table.capacity
    for number in range(990):
        del table[number]
    assert table.capacity < grown
    assert table.capacity >= 8
    assert table == {number: number for number in range(990, 1000)}
    verify(table)


def test_never_shrinks_below_the_starting_capacity(strategy: str) -> None:
    table = HashMap({number: number for number in range(500)}, strategy=strategy, capacity=64)
    for number in range(500):
        del table[number]
    assert table.capacity == 64


def test_load_stays_away_from_the_limit_after_shrinking(strategy: str) -> None:
    table = HashMap({number: number for number in range(1000)}, strategy=strategy)
    for number in range(900):
        del table[number]
    assert len(table) / table.capacity <= table.max_load / 2


def test_reserve_avoids_rebuilds(strategy: str) -> None:
    table = HashMap(strategy=strategy)
    table.reserve(1000)
    rebuilds = table.stats().rebuilds
    capacity = table.capacity
    for number in range(1000):
        table[number] = number
    assert table.capacity == capacity
    assert table.stats().rebuilds == rebuilds


def test_reserve_does_nothing_when_there_is_room(strategy: str) -> None:
    table = HashMap(strategy=strategy, capacity=64)
    table.reserve(10)
    assert table.capacity == 64
    assert table.stats().rebuilds == 0


@pytest.mark.parametrize(("count", "error"), [(-1, ValueError), (1.5, TypeError), (True, TypeError)])
def test_reserve_validates_its_argument(count: object, error: type) -> None:
    with pytest.raises(error):
        HashMap().reserve(count)


def test_building_from_a_mapping_sizes_the_table_once(strategy: str) -> None:
    source = {number: number for number in range(1000)}
    table = HashMap(source, strategy=strategy)
    assert table.stats().rebuilds == 1
    assert table == source


def test_compact_picks_the_smallest_fitting_capacity(strategy: str, verify) -> None:
    table = HashMap(strategy=strategy, capacity=4)
    table.reserve(1000)
    for number in range(10):
        table[number] = number
    table.compact()
    assert table.capacity == 16
    assert list(table) == list(range(10))
    verify(table)


def test_compact_clears_tombstones() -> None:
    table = HashMap(strategy="linear", hasher=same_home, capacity=16)
    for number in range(10):
        table[number] = number
    for number in range(0, 8):
        del table[number]
    assert table.tombstones > 0
    table.compact()
    assert table.tombstones == 0
    assert table == {8: 8, 9: 9}


def test_tombstone_churn_keeps_the_table_small() -> None:
    table = HashMap(strategy="linear", capacity=8)
    for number in range(20000):
        table[number] = number
        if number >= 4:
            del table[number - 4]
    assert len(table) == 4
    assert table.capacity <= 16
    assert table.stats().rebuilds < 20000 // 3


@pytest.mark.parametrize("strategy_name", ["chaining", "robinhood", "linear"])
def test_entry_storage_does_not_grow_under_churn(strategy_name: str, verify) -> None:
    table = HashMap(strategy=strategy_name)
    for number in range(200):
        table[number] = number
    for number in range(200, 20000):
        del table[number - 200]
        table[number] = number
    assert len(table) == 200
    assert len(table._entries) <= 2 * 200 + 16
    verify(table)


def test_removed_entries_in_the_middle_are_compacted(strategy: str, verify) -> None:
    table = HashMap({number: number for number in range(100)}, strategy=strategy, capacity=256)
    for number in range(0, 99):
        if number % 3:
            del table[number]
    assert table._holes <= max(16, len(table))
    assert list(table) == [number for number in range(100) if number % 3 == 0 or number == 99]
    verify(table)


def test_rebuilds_keep_values_and_order(strategy: str) -> None:
    keys = [f"k{number}" for number in range(300)]
    table = HashMap(strategy=strategy, capacity=1)
    for key in keys:
        table[key] = key.upper()
    for key in keys[::2]:
        del table[key]
    assert list(table.items()) == [(key, key.upper()) for key in keys[1::2]]


def test_capacity_of_one_works(strategy: str, verify) -> None:
    table = HashMap(strategy=strategy, capacity=1, max_load=0.5)
    table["only"] = 1
    assert table.capacity == 2
    del table["only"]
    assert table.capacity == 1
    verify(table)
