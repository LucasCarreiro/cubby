from __future__ import annotations

import builtins
import os
import subprocess
import sys
from decimal import Decimal
from fractions import Fraction

import pytest

from cubby.hashing import (
    HASHERS,
    NONE_HASH,
    first_hash,
    fnv1a,
    hasher_name,
    length_hash,
    mix64,
    resolve_hasher,
    stable_hash,
)


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"", 0xCBF29CE484222325),
        (b"a", 0xAF63DC4C8601EC8C),
        (b"foobar", 0x85944171F73967E8),
    ],
)
def test_fnv1a_matches_published_vectors(data: bytes, expected: int) -> None:
    assert fnv1a(data) == expected


def test_mix64_stays_within_64_bits_and_spreads_neighbours() -> None:
    outputs = {mix64(number) for number in range(1000)}
    assert len(outputs) == 1000
    assert all(0 <= value < 1 << 64 for value in outputs)
    assert mix64(-1) == mix64((1 << 64) - 1)


def test_stable_hash_of_text_is_the_same_in_every_process() -> None:
    script = "from cubby.hashing import stable_hash; print(stable_hash('apple'), stable_hash(('x', b'y')))"
    outputs = set()
    for seed in ("1", "2", "random"):
        environment = dict(os.environ, PYTHONHASHSEED=seed)
        completed = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, check=True, env=environment
        )
        outputs.add(completed.stdout.strip())
    assert outputs == {f"{stable_hash('apple')} {stable_hash(('x', b'y'))}"}


def test_text_and_bytes_with_the_same_content_hash_differently() -> None:
    assert stable_hash("abc") != stable_hash(b"abc")


def test_text_hash_handles_any_code_point() -> None:
    assert stable_hash("café") != stable_hash("cafe")
    assert isinstance(stable_hash("\ud800"), int)


@pytest.mark.parametrize(
    "equal_numbers",
    [
        (1, 1.0, True, Fraction(1), Decimal(1), complex(1, 0)),
        (0, 0.0, -0.0, False),
        (0.5, Fraction(1, 2), Decimal("0.5")),
        (2**70, float(2**70)),
    ],
)
def test_equal_numbers_hash_equal(equal_numbers: tuple) -> None:
    assert len({stable_hash(number) for number in equal_numbers}) == 1


def test_none_has_a_fixed_hash() -> None:
    assert stable_hash(None) == NONE_HASH


def test_tuples_hash_by_content_and_order() -> None:
    assert stable_hash((1, "a")) == stable_hash((1.0, "a"))
    assert stable_hash((1, 2)) != stable_hash((2, 1))
    assert stable_hash(()) != stable_hash(((),))
    assert stable_hash(((1, 2), 3)) != stable_hash((1, (2, 3)))


def test_frozensets_ignore_order() -> None:
    first = frozenset(["a", "b", "c"])
    second = frozenset(["c", "b", "a"])
    assert stable_hash(first) == stable_hash(second)
    assert stable_hash(frozenset({1})) == stable_hash(frozenset({1.0}))
    assert stable_hash(frozenset()) != stable_hash(frozenset({0}))


@pytest.mark.parametrize("key", [[1], {"a": 1}, {1}, bytearray(b"x"), (1, [2])])
def test_unhashable_keys_are_refused(key: object) -> None:
    with pytest.raises(TypeError):
        stable_hash(key)


def test_other_hashable_objects_fall_back_to_the_builtin_hash() -> None:
    class Token:
        def __hash__(self) -> int:
            return 4242

    assert stable_hash(Token()) == 4242


def test_length_hash_uses_the_length() -> None:
    assert length_hash("pear") == length_hash("plum") == 4
    assert length_hash(b"ab") == 2
    assert length_hash((1, 2, 3)) == 3
    assert length_hash(frozenset({1, 2})) == 2
    assert 0 <= length_hash(12345) < 8
    assert length_hash(1) == length_hash(1.0)


def test_first_hash_uses_the_first_character() -> None:
    assert first_hash("apple") == first_hash("avocado") == ord("a")
    assert first_hash("") == 0
    assert first_hash(b"zip") == ord("z")
    assert first_hash(b"") == 0
    assert 0 <= first_hash((1, 2)) < 256
    assert first_hash(2) == first_hash(2.0)


def test_resolve_hasher_defaults_to_the_builtin_hash() -> None:
    assert resolve_hasher(None) is builtins.hash


@pytest.mark.parametrize("name", list(HASHERS))
def test_resolve_hasher_by_name(name: str) -> None:
    assert resolve_hasher(name) is HASHERS[name]
    assert hasher_name(HASHERS[name]) == name


def test_resolve_hasher_keeps_callables() -> None:
    def custom(key: object) -> int:
        return 7

    assert resolve_hasher(custom) is custom
    assert hasher_name(custom) == "test_resolve_hasher_keeps_callables.<locals>.custom"


def test_resolve_hasher_rejects_unknown_names() -> None:
    with pytest.raises(ValueError, match="unknown hasher 'md5'; choose from builtin, stable, length, first"):
        resolve_hasher("md5")


def test_resolve_hasher_rejects_non_callables() -> None:
    with pytest.raises(TypeError, match="hasher must be callable"):
        resolve_hasher(42)


def test_hasher_name_falls_back_to_repr() -> None:
    class Odd:
        __qualname__ = ""

        def __call__(self, key: object) -> int:
            return 0

        def __repr__(self) -> str:
            return "<odd hasher>"

    odd = Odd()
    assert hasher_name(odd) == "<odd hasher>"
