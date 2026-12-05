from __future__ import annotations

import json

import pytest
from conftest import by_value, same_home

from cubby import HashMap, Placement, Slot, TableStats
from cubby.stats import average, histogram


def test_empty_map_statistics(strategy: str) -> None:
    stats = HashMap(strategy=strategy).stats()
    assert stats.size == 0
    assert stats.capacity == 8
    assert stats.load_factor == 0
    assert stats.mean_hit == 0
    assert stats.max_hit == 0
    assert stats.mean_miss == 1
    assert stats.max_miss == 1
    assert stats.longest_run == 0
    assert stats.empty_slots == 8
    assert stats.hit_histogram == {}
    assert stats.tombstones == 0
    assert stats.rebuilds == 0


def test_no_collisions_means_one_step_per_hit(strategy: str) -> None:
    table = HashMap({0: "a", 1: "b", 2: "c"}, strategy=strategy, hasher=by_value)
    stats = table.stats()
    assert stats.mean_hit == 1
    assert stats.max_hit == 1
    assert stats.hit_histogram == {1: 3}


@pytest.mark.parametrize(
    ("strategy", "steps", "longest"),
    [("chaining", [1, 2, 3, 4], 4), ("linear", [1, 2, 3, 4], 4), ("robinhood", [1, 2, 3, 4], 4)],
)
def test_one_home_for_everything(strategy: str, steps: list[int], longest: int) -> None:
    table = HashMap({key: None for key in "abcd"}, strategy=strategy, hasher=same_home, capacity=16)
    stats = table.stats()
    assert stats.hit_histogram == {step: 1 for step in steps}
    assert stats.mean_hit == 2.5
    assert stats.max_hit == 4
    assert stats.longest_run == longest
    assert stats.max_miss == 5


def test_linear_reports_tombstones_in_the_load() -> None:
    table = HashMap({key: None for key in "abcd"}, strategy="linear", hasher=same_home, capacity=16)
    del table["b"]
    stats = table.stats()
    assert stats.tombstones == 1
    assert stats.load_factor == 4 / 16
    assert stats.size == 3
    assert table.tombstones == 1


def test_layout_of_a_linear_table() -> None:
    table = HashMap({key: key.upper() for key in "abc"}, strategy="linear", hasher=same_home, capacity=8)
    del table["b"]
    layout = table.layout()
    assert [slot.state for slot in layout] == ["used", "deleted", "used"] + ["empty"] * 5
    assert layout[2].entries == (Placement("c", "C", 0, 3),)
    assert layout[1].is_deleted
    assert layout[3].is_empty


def test_layout_of_a_chaining_table() -> None:
    table = HashMap({1: "x", 5: "y", 2: "z"}, strategy="chaining", hasher=by_value, capacity=4)
    layout = table.layout()
    assert [len(slot.entries) for slot in layout] == [0, 2, 1, 0]
    assert layout[1].entries == (Placement(1, "x", 1, 1), Placement(5, "y", 1, 2))


def test_layout_of_a_robin_hood_table() -> None:
    table = HashMap({1: "x", 9: "y", 2: "z"}, strategy="robinhood", hasher=by_value, capacity=8)
    layout = table.layout()
    assert layout[1].entries[0] == Placement(1, "x", 1, 1)
    assert layout[2].entries[0] == Placement(9, "y", 1, 2)
    assert layout[3].entries[0] == Placement(2, "z", 2, 2)


def test_stats_as_dict_is_json_ready(strategy: str) -> None:
    table = HashMap({key: None for key in "abcd"}, strategy=strategy, hasher=same_home, capacity=16)
    payload = table.stats().as_dict()
    assert json.loads(json.dumps(payload)) == payload
    assert payload["strategy"] == strategy
    assert payload["hit_histogram"] == {"1": 1, "2": 1, "3": 1, "4": 1}


def test_slot_helpers() -> None:
    assert Slot(0, "empty").is_empty
    assert not Slot(0, "used", (Placement("k", 1, 0, 1),)).is_empty
    assert Slot(3, "deleted").is_deleted


def test_stats_objects_are_frozen() -> None:
    stats = HashMap().stats()
    assert isinstance(stats, TableStats)
    with pytest.raises(AttributeError):
        stats.size = 5


def test_average_and_histogram_helpers() -> None:
    assert average([]) == 0.0
    assert average([1, 2, 3, 4]) == 2.5
    assert histogram([3, 1, 1, 2]) == {1: 2, 2: 1, 3: 1}


def test_rebuilds_are_counted(strategy: str) -> None:
    table = HashMap(strategy=strategy, capacity=1)
    for number in range(20):
        table[number] = number
    assert table.stats().rebuilds == 5
