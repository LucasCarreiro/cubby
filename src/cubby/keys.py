from __future__ import annotations

import random
from collections.abc import Iterable
from typing import Any

KINDS = {
    "text": "key-0, key-1, key-2 ...",
    "int": "0, 1, 2 ...",
    "random": "random distinct integers below 2**40",
    "words": "random lowercase words of 3 to 9 letters",
}

_LETTERS = "abcdefghijklmnopqrstuvwxyz"


def generate_keys(kind: str, count: int, seed: int = 0) -> list[Any]:
    if count < 0:
        raise ValueError(f"count must not be negative, got {count}")
    if kind == "text":
        return [f"key-{number}" for number in range(count)]
    if kind == "int":
        return list(range(count))
    rng = random.Random(seed)
    if kind == "random":
        return rng.sample(range(1 << 40), count)
    if kind == "words":
        seen: set[str] = set()
        words = []
        while len(words) < count:
            word = "".join(rng.choice(_LETTERS) for _ in range(rng.randint(3, 9)))
            if word not in seen:
                seen.add(word)
                words.append(word)
        return words
    raise ValueError(f"unknown key kind {kind!r}; choose from {', '.join(KINDS)}")


def absent_keys(keys: Iterable[Any], count: int) -> list[Any]:
    present = set(keys)
    numeric = bool(present) and all(isinstance(key, int) and not isinstance(key, bool) for key in present)
    absent = []
    candidate = 0
    while len(absent) < count:
        key: Any = -1 - candidate if numeric else f"absent-{candidate}"
        if key not in present:
            absent.append(key)
        candidate += 1
    return absent


def parse_keys(texts: Iterable[str], as_int: bool = False, source: str = "line") -> list[Any]:
    keys: list[Any] = []
    seen: set[Any] = set()
    for number, raw in enumerate(texts, start=1):
        text = raw.strip()
        if not text:
            continue
        key: Any = text
        if as_int:
            try:
                key = int(text)
            except ValueError:
                raise ValueError(f"{source} {number}: {text!r} is not an integer") from None
        if key in seen:
            continue
        seen.add(key)
        keys.append(key)
    return keys
