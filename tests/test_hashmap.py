from __future__ import annotations

import copy
import pickle
from collections import OrderedDict

import pytest
from conftest import same_home

from cubby import HashMap, stable_hash


def test_new_map_is_empty(strategy: str) -> None:
    table = HashMap(strategy=strategy)
    assert len(table) == 0
    assert not table
    assert list(table) == []
    assert table.capacity == 8
    assert table.strategy == strategy


def test_default_options() -> None:
    table = HashMap()
    assert table.strategy == "robinhood"
    assert table.max_load == 0.75
    assert table.hasher is hash


def test_store_and_read_values(fruit: HashMap) -> None:
    assert fruit["apple"] == 3
    assert fruit["banana"] == 12
    assert fruit["date"] is None
    assert len(fruit) == 4
    assert fruit


def test_none_is_a_value_and_a_key(strategy: str) -> None:
    table = HashMap(strategy=strategy)
    table[None] = None
    assert None in table
    assert table[None] is None
    assert len(table) == 1


def test_assigning_again_replaces_the_value_and_keeps_the_position(fruit: HashMap) -> None:
    fruit["apple"] = 30
    assert fruit["apple"] == 30
    assert len(fruit) == 4
    assert list(fruit) == ["apple", "banana", "cherry", "date"]


def test_missing_key_raises_key_error_with_the_key(fruit: HashMap) -> None:
    with pytest.raises(KeyError) as caught:
        fruit["mango"]
    assert caught.value.args == ("mango",)


def test_get_returns_a_default(fruit: HashMap) -> None:
    assert fruit.get("apple") == 3
    assert fruit.get("mango") is None
    assert fruit.get("mango", 0) == 0


def test_membership(fruit: HashMap) -> None:
    assert "cherry" in fruit
    assert "mango" not in fruit


def test_delete_removes_the_key(fruit: HashMap, verify) -> None:
    del fruit["banana"]
    assert "banana" not in fruit
    assert len(fruit) == 3
    assert list(fruit) == ["apple", "cherry", "date"]
    verify(fruit)


def test_delete_missing_key_raises(fruit: HashMap) -> None:
    with pytest.raises(KeyError) as caught:
        del fruit["mango"]
    assert caught.value.args == ("mango",)
    assert len(fruit) == 4


def test_pop(fruit: HashMap, verify) -> None:
    assert fruit.pop("cherry") == 40
    assert fruit.pop("cherry", "gone") == "gone"
    assert fruit.pop("cherry", None) is None
    with pytest.raises(KeyError):
        fruit.pop("cherry")
    assert len(fruit) == 3
    verify(fruit)


def test_popitem_takes_the_newest_pair(fruit: HashMap, verify) -> None:
    assert fruit.popitem() == ("date", None)
    assert fruit.popitem() == ("cherry", 40)
    fruit["fig"] = 1
    assert fruit.popitem() == ("fig", 1)
    assert list(fruit) == ["apple", "banana"]
    verify(fruit)


def test_popitem_skips_removed_entries(fruit: HashMap, verify) -> None:
    del fruit["date"]
    del fruit["banana"]
    assert fruit.popitem() == ("cherry", 40)
    assert fruit.popitem() == ("apple", 3)
    verify(fruit)


def test_popitem_on_an_empty_map(strategy: str) -> None:
    with pytest.raises(KeyError, match="map is empty"):
        HashMap(strategy=strategy).popitem()


def test_setdefault(fruit: HashMap) -> None:
    assert fruit.setdefault("apple", 99) == 3
    assert fruit.setdefault("kiwi", 99) == 99
    assert fruit["kiwi"] == 99
    bucket = fruit.setdefault("basket", [])
    bucket.append("plum")
    assert fruit["basket"] == ["plum"]
    assert fruit.setdefault("nothing") is None
    assert "nothing" in fruit


def test_unhashable_keys_are_refused(strategy: str) -> None:
    table = HashMap(strategy=strategy)
    with pytest.raises(TypeError):
        table[["a"]] = 1
    with pytest.raises(TypeError):
        ["a"] in table


def test_keys_that_compare_equal_are_the_same_key(strategy: str) -> None:
    table = HashMap(strategy=strategy)
    table[1] = "int"
    table[1.0] = "float"
    table[True] = "bool"
    assert len(table) == 1
    assert list(table.items()) == [(1, "bool")]
    assert type(next(iter(table))) is int


def test_nan_is_found_by_identity(strategy: str) -> None:
    nan = float("nan")
    table = HashMap(strategy=strategy)
    table[nan] = "same object"
    assert table[nan] == "same object"
    assert float("nan") not in table


def test_custom_key_type(strategy: str) -> None:
    class Point:
        def __init__(self, x: int, y: int) -> None:
            self.x, self.y = x, y

        def __eq__(self, other: object) -> bool:
            return isinstance(other, Point) and (self.x, self.y) == (other.x, other.y)

        def __hash__(self) -> int:
            return hash((self.x, self.y))

    table = HashMap(strategy=strategy)
    table[Point(1, 2)] = "a"
    assert table[Point(1, 2)] == "a"
    assert Point(2, 1) not in table


def test_order_follows_first_insertion(strategy: str) -> None:
    table = HashMap(strategy=strategy)
    for key in ["delta", "alpha", "charlie", "bravo"]:
        table[key] = len(key)
    table["alpha"] = 0
    assert list(table) == ["delta", "alpha", "charlie", "bravo"]
    del table["delta"]
    table["delta"] = 1
    assert list(table) == ["alpha", "charlie", "bravo", "delta"]


def test_order_survives_growth(strategy: str) -> None:
    keys = [f"item-{number}" for number in range(200)]
    table = HashMap(((key, None) for key in keys), strategy=strategy, capacity=2)
    assert list(table) == keys
    assert table.capacity > 2


def test_reversed(fruit: HashMap) -> None:
    del fruit["banana"]
    assert list(reversed(fruit)) == ["date", "cherry", "apple"]
    assert list(reversed(fruit.keys())) == ["date", "cherry", "apple"]
    assert list(reversed(fruit.values())) == [None, 40, 3]
    assert list(reversed(fruit.items())) == [("date", None), ("cherry", 40), ("apple", 3)]


def test_views(fruit: HashMap) -> None:
    assert list(fruit.keys()) == ["apple", "banana", "cherry", "date"]
    assert list(fruit.values()) == [3, 12, 40, None]
    assert list(fruit.items())[0] == ("apple", 3)
    assert len(fruit.keys()) == len(fruit.values()) == len(fruit.items()) == 4
    assert "apple" in fruit.keys()
    assert 40 in fruit.values()
    assert ("apple", 3) in fruit.items()
    assert ("apple", 4) not in fruit.items()
    assert ("mango", 3) not in fruit.items()
    assert "apple" not in fruit.items()
    assert ("apple", 3, 0) not in fruit.items()


def test_views_are_live(fruit: HashMap) -> None:
    keys = fruit.keys()
    fruit["fig"] = 5
    assert "fig" in keys
    assert len(keys) == 5


def test_key_and_item_views_support_set_operations(fruit: HashMap) -> None:
    assert fruit.keys() & {"apple", "mango"} == {"apple"}
    assert fruit.keys() - {"apple", "banana"} == {"cherry", "date"}
    assert fruit.items() & {("cherry", 40)} == {("cherry", 40)}


def test_items_view_membership_ignores_missing_hook() -> None:
    class Zeroes(HashMap):
        def __missing__(self, key):
            return 0

    table = Zeroes({"a": 1})
    assert ("b", 0) not in table.items()


def test_equality_with_dicts_and_other_maps(fruit: HashMap) -> None:
    plain = {"date": None, "cherry": 40, "banana": 12, "apple": 3}
    assert fruit == plain
    assert plain == fruit
    assert fruit == OrderedDict(plain)
    assert fruit == HashMap(plain, strategy="linear", capacity=64)
    assert fruit != {**plain, "apple": 4}
    assert fruit != {"apple": 3}
    assert fruit != {"apple": 3, "banana": 12, "cherry": 40, "fig": None}
    assert fruit != [("apple", 3)]
    assert fruit != "apple"


def test_equality_with_a_custom_hasher(strategy: str) -> None:
    table = HashMap({(1, 2): "x"}, strategy=strategy, hasher=lambda key: 0)
    assert table == {(1, 2): "x"}


def test_maps_are_not_hashable(fruit: HashMap) -> None:
    with pytest.raises(TypeError):
        hash(fruit)


def test_str_and_repr(strategy: str) -> None:
    table = HashMap({"a": 1, "b": [2]}, strategy=strategy)
    assert str(table) == "{'a': 1, 'b': [2]}"
    if strategy == "robinhood":
        assert repr(table) == "HashMap({'a': 1, 'b': [2]})"
    else:
        assert repr(table) == f"HashMap({{'a': 1, 'b': [2]}}, strategy='{strategy}')"


def test_repr_lists_options_that_are_not_defaults() -> None:
    table = HashMap({1: 2}, capacity=4, max_load=0.5, strategy="linear", hasher="stable")
    assert repr(table) == "HashMap({1: 2}, capacity=4, max_load=0.5, strategy='linear', hasher=stable)"


def test_repr_of_a_map_that_contains_itself() -> None:
    table = HashMap()
    table["me"] = table
    assert repr(table) == "HashMap({'me': HashMap(...)})"
    assert str(table) == "{'me': HashMap({'me': HashMap(...)})}"


def test_repr_of_a_subclass() -> None:
    class Inventory(HashMap):
        pass

    assert repr(Inventory({"x": 1})) == "Inventory({'x': 1})"


def test_build_from_pairs_mapping_and_generator(strategy: str) -> None:
    pairs = [("a", 1), ("b", 2)]
    assert HashMap(pairs, strategy=strategy) == {"a": 1, "b": 2}
    assert HashMap(dict(pairs), strategy=strategy) == {"a": 1, "b": 2}
    assert HashMap(((key, value * 10) for key, value in pairs), strategy=strategy) == {"a": 10, "b": 20}
    assert HashMap(HashMap(pairs), strategy=strategy) == {"a": 1, "b": 2}


def test_build_from_an_object_with_keys() -> None:
    class Shelf:
        def keys(self):
            return ["x", "y"]

        def __getitem__(self, key):
            return key * 2

    assert HashMap(Shelf()) == {"x": "xx", "y": "yy"}


def test_bad_pairs_are_reported(strategy: str) -> None:
    with pytest.raises(TypeError, match=r"item #1 is not a \(key, value\) pair: 'abc'"):
        HashMap([("a", 1), "abc"], strategy=strategy)
    with pytest.raises(TypeError, match="item #0 is not a"):
        HashMap([5], strategy=strategy)


def test_update_with_keyword_arguments(fruit: HashMap) -> None:
    fruit.update({"apple": 1}, fig=2, apple=5)
    assert fruit["apple"] == 5
    assert fruit["fig"] == 2
    fruit.update(grape=7)
    assert fruit["grape"] == 7


def test_fromkeys() -> None:
    table = HashMap.fromkeys(["x", "y", "x"], 0, strategy="chaining")
    assert table == {"x": 0, "y": 0}
    assert table.strategy == "chaining"
    assert HashMap.fromkeys("ab") == {"a": None, "b": None}


def test_union_operators(fruit: HashMap) -> None:
    merged = fruit | {"apple": 0, "fig": 9}
    assert isinstance(merged, HashMap)
    assert merged.strategy == fruit.strategy
    assert merged["apple"] == 0 and merged["fig"] == 9
    assert fruit["apple"] == 3
    left = {"apple": 0, "kiwi": 1} | fruit
    assert isinstance(left, HashMap)
    assert list(left) == ["apple", "kiwi", "banana", "cherry", "date"]
    assert left["apple"] == 3
    fruit |= [("kiwi", 2)]
    assert fruit["kiwi"] == 2


def test_union_with_unsupported_types(fruit: HashMap) -> None:
    with pytest.raises(TypeError):
        fruit | [("a", 1)]
    with pytest.raises(TypeError):
        [("a", 1)] | fruit


def test_clear_resets_to_the_starting_capacity(strategy: str, verify) -> None:
    table = HashMap({number: number for number in range(100)}, capacity=4, strategy=strategy)
    assert table.capacity > 4
    table.clear()
    assert len(table) == 0
    assert table.capacity == 4
    table["again"] = 1
    assert table == {"again": 1}
    verify(table)


def test_copy_is_independent(fruit: HashMap, verify) -> None:
    del fruit["banana"]
    clone = fruit.copy()
    assert clone == fruit
    assert list(clone) == list(fruit)
    assert clone.capacity == fruit.capacity
    assert clone.strategy == fruit.strategy
    clone["apple"] = 100
    del clone["cherry"]
    assert fruit["apple"] == 3
    assert "cherry" in fruit
    verify(clone)
    verify(fruit)


def test_copy_module_and_deepcopy(fruit: HashMap) -> None:
    fruit["basket"] = ["plum"]
    shallow = copy.copy(fruit)
    deep = copy.deepcopy(fruit)
    fruit["basket"].append("pear")
    assert shallow["basket"] == ["plum", "pear"]
    assert deep["basket"] == ["plum"]
    assert deep.strategy == fruit.strategy


def test_pickle_round_trip(strategy: str) -> None:
    table = HashMap({"x": 1, "y": (2, 3)}, strategy=strategy, capacity=4, max_load=0.5, hasher="stable")
    restored = pickle.loads(pickle.dumps(table))
    assert restored == table
    assert list(restored) == ["x", "y"]
    assert restored.strategy == strategy
    assert restored.max_load == 0.5
    assert restored.hasher is stable_hash


def test_subclass_missing_hook() -> None:
    class Counts(HashMap):
        def __missing__(self, key):
            return 0

    counts = Counts()
    assert counts["never"] == 0
    assert "never" not in counts
    assert counts.get("never") is None
    counts["seen"] += 2
    assert counts["seen"] == 2


def test_changing_size_while_iterating_is_an_error(fruit: HashMap) -> None:
    with pytest.raises(RuntimeError, match="changed size during iteration"):
        for key in fruit:
            fruit[key + "!"] = 0
    with pytest.raises(RuntimeError):
        for key in fruit.keys():
            del fruit[key]


def test_change_after_the_last_item_is_still_caught(fruit: HashMap) -> None:
    walker = iter(fruit)
    for _ in range(4):
        next(walker)
    fruit["late"] = 1
    with pytest.raises(RuntimeError):
        next(walker)


def test_replacing_values_while_iterating_is_fine(fruit: HashMap) -> None:
    for key in fruit:
        fruit[key] = 0
    assert set(fruit.values()) == {0}


def test_forced_collisions_still_behave(strategy: str, verify) -> None:
    table = HashMap(strategy=strategy, hasher=same_home)
    for number in range(50):
        table[f"k{number}"] = number
    for number in range(0, 50, 2):
        del table[f"k{number}"]
    assert dict(table) == {f"k{number}": number for number in range(1, 50, 2)}
    verify(table)


def test_hasher_by_name(strategy: str) -> None:
    table = HashMap({"pear": 1}, strategy=strategy, hasher="stable")
    assert table.hasher is stable_hash
    assert table["pear"] == 1


def test_hasher_may_return_int_subclasses() -> None:
    table = HashMap(hasher=lambda key: True)
    table["a"] = 1
    table["b"] = 2
    assert table == {"a": 1, "b": 2}


def test_hasher_must_return_an_int() -> None:
    table = HashMap(hasher=lambda key: "nope")
    with pytest.raises(TypeError, match="hasher returned str, expected int"):
        table["a"] = 1


@pytest.mark.parametrize(
    ("options", "error", "message"),
    [
        ({"capacity": 0}, ValueError, "capacity must be at least 1, got 0"),
        ({"capacity": -3}, ValueError, "capacity must be at least 1"),
        ({"capacity": 2.5}, TypeError, "capacity must be an integer, got float"),
        ({"capacity": True}, TypeError, "capacity must be an integer, got bool"),
        ({"strategy": "cuckoo"}, ValueError, "unknown strategy 'cuckoo'; choose from chaining, linear, robinhood"),
        ({"strategy": None}, ValueError, "unknown strategy None"),
        ({"max_load": 0}, ValueError, "max_load must be greater than 0 and less than 1 for robinhood, got 0"),
        ({"max_load": 1}, ValueError, "less than 1 for robinhood"),
        ({"max_load": 1, "strategy": "linear"}, ValueError, "less than 1 for linear"),
        ({"max_load": -0.5}, ValueError, "greater than 0"),
        ({"max_load": float("nan")}, ValueError, "got nan"),
        ({"max_load": 8.5, "strategy": "chaining"}, ValueError, "at most 8 for chaining, got 8.5"),
        ({"max_load": "0.5"}, TypeError, "max_load must be a number, got str"),
        ({"max_load": False}, TypeError, "max_load must be a number, got bool"),
        ({"hasher": "sha1"}, ValueError, "unknown hasher 'sha1'"),
        ({"hasher": 3}, TypeError, "hasher must be callable"),
    ],
)
def test_invalid_options(options: dict, error: type, message: str) -> None:
    with pytest.raises(error, match=message.replace("(", r"\(").replace(")", r"\)")):
        HashMap(**options)


@pytest.mark.parametrize("max_load", [0.01, 0.5, 0.99])
def test_probing_accepts_loads_below_one(max_load: float) -> None:
    for strategy in ("linear", "robinhood"):
        table = HashMap({number: number for number in range(50)}, strategy=strategy, max_load=max_load)
        assert len(table) == 50


@pytest.mark.parametrize("max_load", [1, 3, 8])
def test_chaining_accepts_loads_above_one(max_load: float, verify) -> None:
    table = HashMap({number: number for number in range(100)}, strategy="chaining", max_load=max_load)
    assert table.load_factor <= max_load
    verify(table)


def test_weak_references_work() -> None:
    import weakref

    table = HashMap()
    reference = weakref.ref(table)
    assert reference() is table
