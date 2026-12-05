from __future__ import annotations

import pytest

from cubby.engines import DELETED, EMPTY, STRATEGIES, ChainingIndex, LinearIndex, RobinHoodIndex


def fill(index, homes: dict[str, int]) -> list:
    entries = []
    for key, home in homes.items():
        entries.append((home, key, key.upper()))
        index.insert(home, len(entries) - 1)
    return entries


def keys_by_slot(index, entries) -> list:
    return [slot.entries[0].key if slot.entries else slot.state for slot in index.slots(entries)]


@pytest.mark.parametrize("index_type", list(STRATEGIES.values()))
def test_find_and_remove_with_every_key_on_one_home(index_type) -> None:
    index = index_type(8)
    entries = fill(index, {"a": 3, "b": 3, "c": 3, "d": 3})
    for position, key in enumerate("abcd"):
        assert index.find(3, key, entries) == position
    assert index.find(3, "zz", entries) == -1
    assert index.remove(3, "b", entries) == 1
    entries[1] = None
    assert index.find(3, "b", entries) == -1
    assert index.find(3, "c", entries) == 2
    assert index.find(3, "d", entries) == 3
    assert index.remove(3, "b", entries) == -1
    assert index.count == 3


@pytest.mark.parametrize("index_type", list(STRATEGIES.values()))
def test_lookups_compare_the_digest_before_the_key(index_type) -> None:
    class Loud:
        compared = 0

        def __eq__(self, other: object) -> bool:
            Loud.compared += 1
            return self is other

        __hash__ = object.__hash__

    index = index_type(8)
    first, second = Loud(), Loud()
    entries = [(1, first, None), (9, second, None)]
    index.insert(1, 0)
    index.insert(9, 1)
    assert index.find(9, second, entries) == 1
    assert Loud.compared == 0


@pytest.mark.parametrize("index_type", list(STRATEGIES.values()))
def test_probing_wraps_around_the_end(index_type) -> None:
    index = index_type(4)
    entries = fill(index, {"x": 3, "y": 3, "z": 3})
    assert all(index.find(3, key, entries) == number for number, key in enumerate("xyz"))
    if index_type is not ChainingIndex:
        assert keys_by_slot(index, entries) == ["y", "z", "empty", "x"]


def test_chaining_keeps_arrival_order_inside_a_bucket() -> None:
    index = ChainingIndex(4)
    entries = fill(index, {"a": 1, "b": 5, "c": 2, "d": 9})
    assert index.buckets == [[], [0, 1, 3], [2], []]
    slots = index.slots(entries)
    assert [placement.key for placement in slots[1].entries] == ["a", "b", "d"]
    assert [placement.steps for placement in slots[1].entries] == [1, 2, 3]
    assert slots[0].is_empty and not slots[1].is_empty


def test_chaining_statistics() -> None:
    index = ChainingIndex(4)
    entries = fill(index, {"a": 1, "b": 5, "c": 2, "d": 9})
    assert sorted(index.hit_steps(entries)) == [1, 1, 2, 3]
    assert index.miss_steps(entries) == [1, 4, 2, 1]
    assert index.longest_run() == 3
    assert index.empty_slots() == 2
    assert index.occupied == 4
    assert index.tombstones == 0


def test_linear_probing_takes_the_next_free_slot() -> None:
    index = LinearIndex(8)
    entries = fill(index, {"a": 2, "b": 2, "c": 3, "d": 7})
    assert keys_by_slot(index, entries) == ["empty", "empty", "a", "b", "c", "empty", "empty", "d"]
    assert [placement.steps for slot in index.slots(entries) for placement in slot.entries] == [1, 2, 2, 1]


def test_linear_removal_inside_a_run_leaves_a_tombstone() -> None:
    index = LinearIndex(8)
    entries = fill(index, {"a": 2, "b": 2, "c": 2})
    assert index.remove(2, "b", entries) == 1
    entries[1] = None
    assert index.table[3] == DELETED
    assert index.tombstones == 1
    assert index.occupied == 3
    assert index.find(2, "c", entries) == 2
    assert index.slots(entries)[3].is_deleted


def test_linear_insert_reuses_a_tombstone() -> None:
    index = LinearIndex(8)
    entries = fill(index, {"a": 2, "b": 2, "c": 2})
    index.remove(2, "b", entries)
    entries[1] = None
    entries.append((3, "e", "E"))
    index.insert(3, 3)
    assert index.table[3] == 3
    assert index.tombstones == 0


def test_linear_removal_at_the_end_of_a_run_clears_tombstones_behind_it() -> None:
    index = LinearIndex(8)
    entries = fill(index, {"a": 6, "b": 6, "c": 6, "d": 6})
    index.remove(6, "b", entries)
    index.remove(6, "c", entries)
    assert index.tombstones == 2
    index.remove(6, "d", entries)
    assert index.tombstones == 0
    assert index.table == [EMPTY] * 6 + [0, EMPTY]


def test_linear_statistics() -> None:
    index = LinearIndex(8)
    entries = fill(index, {"a": 2, "b": 2, "c": 3, "d": 7})
    assert sorted(index.hit_steps(entries)) == [1, 1, 2, 2]
    assert index.miss_steps(entries) == [1, 1, 4, 3, 2, 1, 1, 2]
    assert index.longest_run() == 3
    assert index.empty_slots() == 4


def test_linear_longest_run_wraps_around() -> None:
    index = LinearIndex(8)
    fill(index, {"a": 6, "b": 6, "c": 6, "d": 6, "e": 3})
    assert index.longest_run() == 4


def test_robin_hood_moves_rich_entries_out_of_the_way() -> None:
    index = RobinHoodIndex(8)
    entries = fill(index, {"a": 1, "b": 1, "c": 2})
    assert keys_by_slot(index, entries)[1:4] == ["a", "b", "c"]
    assert index.distance[1:4] == [0, 1, 1]
    entries.append((1, "d", "D"))
    index.insert(1, 3)
    assert keys_by_slot(index, entries)[1:5] == ["a", "b", "d", "c"]
    assert index.distance[1:5] == [0, 1, 2, 2]


def test_robin_hood_misses_stop_early() -> None:
    index = RobinHoodIndex(16)
    entries = fill(index, {"a": 4, "b": 5, "c": 6, "d": 7})
    assert index.miss_steps(entries)[4] == 2
    assert index.find(4, "zz", entries) == -1


def test_robin_hood_removal_shifts_the_run_back() -> None:
    index = RobinHoodIndex(8)
    entries = fill(index, {"a": 1, "b": 1, "c": 1, "d": 4})
    assert keys_by_slot(index, entries)[1:5] == ["a", "b", "c", "d"]
    assert index.remove(1, "a", entries) == 0
    entries[0] = None
    assert keys_by_slot(index, entries)[1:5] == ["b", "c", "empty", "d"]
    assert index.distance[1:5] == [0, 1, 0, 0]
    assert index.tombstones == 0
    assert index.find(1, "c", entries) == 2


def test_robin_hood_removal_shifts_across_the_end() -> None:
    index = RobinHoodIndex(4)
    entries = fill(index, {"a": 3, "b": 3, "c": 3})
    index.remove(3, "a", entries)
    entries[0] = None
    assert keys_by_slot(index, entries) == ["c", "empty", "empty", "b"]
    assert index.distance == [1, 0, 0, 0]


def test_robin_hood_statistics() -> None:
    index = RobinHoodIndex(8)
    entries = fill(index, {"a": 1, "b": 1, "c": 2})
    assert sorted(index.hit_steps(entries)) == [1, 2, 2]
    assert index.miss_steps(entries) == [1, 3, 3, 2, 1, 1, 1, 1]
    assert index.longest_run() == 3
    assert index.empty_slots() == 5
    assert [slot.entries[0].home for slot in index.slots(entries) if slot.entries] == [1, 1, 2]


def test_full_table_reports_a_full_run() -> None:
    index = LinearIndex(2)
    index.insert(0, 0)
    index.insert(0, 1)
    assert index.longest_run() == 2
    assert index.miss_steps([]) == [2, 2]


@pytest.mark.parametrize(
    ("name", "inclusive"),
    [("chaining", True), ("linear", False), ("robinhood", False)],
)
def test_strategy_registry(name: str, inclusive: bool) -> None:
    assert STRATEGIES[name].name == name
    assert STRATEGIES[name].ceiling_inclusive is inclusive
