from __future__ import annotations

import builtins
from collections.abc import Callable
from numbers import Number
from typing import Any

Hasher = Callable[[Any], int]

MASK64 = (1 << 64) - 1
FNV_OFFSET = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3
GOLDEN = 0x9E3779B97F4A7C15
NONE_HASH = 0x6E6F6E65

_STR_TAG = 0x73
_BYTES_TAG = 0x62
_TUPLE_SEED = 0x7475706C65
_FROZENSET_SEED = 0x66726F7A656E


def fnv1a(data: bytes, start: int = FNV_OFFSET) -> int:
    value = start
    for byte in data:
        value ^= byte
        value = (value * FNV_PRIME) & MASK64
    return value


def mix64(value: int) -> int:
    value &= MASK64
    value ^= value >> 30
    value = (value * 0xBF58476D1CE4E5B9) & MASK64
    value ^= value >> 27
    value = (value * 0x94D049BB133111EB) & MASK64
    value ^= value >> 31
    return value


def stable_hash(key: Any) -> int:
    if isinstance(key, str):
        return fnv1a(key.encode("utf-8", "surrogatepass"), fnv1a(bytes([_STR_TAG])))
    if isinstance(key, bytes):
        return fnv1a(key, fnv1a(bytes([_BYTES_TAG])))
    if key is None:
        return NONE_HASH
    if isinstance(key, Number):
        return hash(key)
    if isinstance(key, tuple):
        combined = mix64(_TUPLE_SEED ^ len(key))
        for item in key:
            combined = mix64((combined ^ (stable_hash(item) & MASK64)) + GOLDEN)
        return combined
    if isinstance(key, frozenset):
        total = 0
        for item in key:
            total = (total + mix64(stable_hash(item))) & MASK64
        return mix64(total ^ _FROZENSET_SEED ^ len(key))
    return hash(key)


def length_hash(key: Any) -> int:
    if isinstance(key, (str, bytes, tuple, frozenset)):
        return len(key)
    return stable_hash(key) % 8


def first_hash(key: Any) -> int:
    if isinstance(key, str):
        return ord(key[0]) if key else 0
    if isinstance(key, bytes):
        return key[0] if key else 0
    return stable_hash(key) % 256


HASHERS: dict[str, Hasher] = {
    "builtin": builtins.hash,
    "stable": stable_hash,
    "length": length_hash,
    "first": first_hash,
}

HASHER_HELP = {
    "builtin": "Python's own hash(); fast, but strings and bytes change between runs",
    "stable": "64-bit FNV-1a for text and bytes, the same in every run",
    "length": "the length of the key; deliberately weak",
    "first": "the code of the first character; deliberately weak",
}


def resolve_hasher(hasher: str | Hasher | None) -> Hasher:
    if hasher is None:
        return builtins.hash
    if isinstance(hasher, str):
        try:
            return HASHERS[hasher]
        except KeyError:
            names = ", ".join(HASHERS)
            raise ValueError(f"unknown hasher {hasher!r}; choose from {names}") from None
    if not callable(hasher):
        raise TypeError(f"hasher must be callable or one of {', '.join(HASHERS)}, got {type(hasher).__name__}")
    return hasher


def hasher_name(hasher: Hasher) -> str:
    for name, known in HASHERS.items():
        if known is hasher:
            return name
    return getattr(hasher, "__qualname__", None) or repr(hasher)
