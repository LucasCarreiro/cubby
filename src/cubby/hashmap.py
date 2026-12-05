from __future__ import annotations

import builtins
import reprlib
from collections.abc import ItemsView, Iterable, Iterator, KeysView, Mapping, MutableMapping, ValuesView
from typing import Any

from cubby.engines import STRATEGIES, Entry
from cubby.hashing import Hasher, hasher_name, resolve_hasher
from cubby.stats import Slot, TableStats, average, histogram

DEFAULT_CAPACITY = 8
DEFAULT_MAX_LOAD = 0.75
DEFAULT_STRATEGY = "robinhood"
COMPACT_FLOOR = 16

_MISSING = object()
_KEY = 1
_VALUE = 2
_PAIR = 0


def _restore(cls: type, pairs: list[tuple[Any, Any]], options: dict[str, Any]) -> HashMap:
    rebuilt = cls.__new__(cls)
    rebuilt._setup(**options)
    rebuilt.update(pairs)
    return rebuilt


class HashMapKeys(KeysView):
    __slots__ = ()

    def __reversed__(self) -> Iterator[Any]:
        return self._mapping._walk(_KEY, reverse=True)


class HashMapValues(ValuesView):
    __slots__ = ()

    def __iter__(self) -> Iterator[Any]:
        return self._mapping._walk(_VALUE)

    def __reversed__(self) -> Iterator[Any]:
        return self._mapping._walk(_VALUE, reverse=True)


class HashMapItems(ItemsView):
    __slots__ = ()

    def __iter__(self) -> Iterator[tuple[Any, Any]]:
        return self._mapping._walk(_PAIR)

    def __reversed__(self) -> Iterator[tuple[Any, Any]]:
        return self._mapping._walk(_PAIR, reverse=True)

    def __contains__(self, item: object) -> bool:
        try:
            key, value = item
        except (TypeError, ValueError):
            return False
        found = self._mapping.get(key, _MISSING)
        if found is _MISSING:
            return False
        return found is value or found == value


class HashMap(MutableMapping):
    __slots__ = (
        "_hasher",
        "_trusted",
        "_strategy",
        "_max_load",
        "_floor",
        "_index",
        "_entries",
        "_live",
        "_holes",
        "_version",
        "_rebuilds",
        "__weakref__",
    )

    def __init__(
        self,
        items: Mapping[Any, Any] | Iterable[tuple[Any, Any]] = (),
        /,
        *,
        capacity: int = DEFAULT_CAPACITY,
        max_load: float = DEFAULT_MAX_LOAD,
        strategy: str = DEFAULT_STRATEGY,
        hasher: str | Hasher | None = None,
    ) -> None:
        self._setup(capacity, max_load, strategy, hasher)
        self.update(items)

    def _setup(self, capacity: int, max_load: float, strategy: str, hasher: str | Hasher | None) -> None:
        if isinstance(capacity, bool) or not isinstance(capacity, int):
            raise TypeError(f"capacity must be an integer, got {type(capacity).__name__}")
        if capacity < 1:
            raise ValueError(f"capacity must be at least 1, got {capacity}")
        index_type = STRATEGIES.get(strategy) if isinstance(strategy, str) else None
        if index_type is None:
            raise ValueError(f"unknown strategy {strategy!r}; choose from {', '.join(STRATEGIES)}")
        if isinstance(max_load, bool) or not isinstance(max_load, (int, float)):
            raise TypeError(f"max_load must be a number, got {type(max_load).__name__}")
        max_load = float(max_load)
        ceiling = index_type.load_ceiling
        if index_type.ceiling_inclusive:
            fits = 0 < max_load <= ceiling
            bound = f"at most {ceiling:g}"
        else:
            fits = 0 < max_load < ceiling
            bound = f"less than {ceiling:g}"
        if not fits:
            raise ValueError(f"max_load must be greater than 0 and {bound} for {strategy}, got {max_load:g}")
        resolved = resolve_hasher(hasher)
        self._hasher = resolved
        self._trusted = resolved is builtins.hash
        self._strategy = strategy
        self._max_load = max_load
        self._floor = capacity
        self._index = index_type(capacity)
        self._entries: list[Entry] = []
        self._live = 0
        self._holes = 0
        self._version = 0
        self._rebuilds = 0

    @classmethod
    def fromkeys(cls, keys: Iterable[Any], value: Any = None, /, **options: Any) -> HashMap:
        created = cls(**options)
        for key in keys:
            created[key] = value
        return created

    @property
    def capacity(self) -> int:
        return self._index.capacity

    @property
    def max_load(self) -> float:
        return self._max_load

    @property
    def strategy(self) -> str:
        return self._strategy

    @property
    def hasher(self) -> Hasher:
        return self._hasher

    @property
    def load_factor(self) -> float:
        return self._index.occupied / self._index.capacity

    @property
    def tombstones(self) -> int:
        return self._index.tombstones

    def _digest(self, key: Any) -> int:
        digest = self._hasher(key)
        if self._trusted or type(digest) is int:
            return digest
        if isinstance(digest, int):
            return int(digest)
        raise TypeError(f"hasher returned {type(digest).__name__}, expected int")

    def __len__(self) -> int:
        return self._live

    def __contains__(self, key: object) -> bool:
        return self._index.find(self._digest(key), key, self._entries) >= 0

    def __getitem__(self, key: Any) -> Any:
        position = self._index.find(self._digest(key), key, self._entries)
        if position < 0:
            missing = getattr(type(self), "__missing__", None)
            if missing is not None:
                return missing(self, key)
            raise KeyError(key)
        return self._entries[position][2]

    def get(self, key: Any, default: Any = None) -> Any:
        position = self._index.find(self._digest(key), key, self._entries)
        return default if position < 0 else self._entries[position][2]

    def __setitem__(self, key: Any, value: Any) -> None:
        digest = self._digest(key)
        position = self._index.find(digest, key, self._entries)
        if position >= 0:
            stored_digest, stored_key, _ = self._entries[position]
            self._entries[position] = (stored_digest, stored_key, value)
            return
        self._add(digest, key, value)

    def setdefault(self, key: Any, default: Any = None) -> Any:
        digest = self._digest(key)
        position = self._index.find(digest, key, self._entries)
        if position >= 0:
            return self._entries[position][2]
        self._add(digest, key, default)
        return default

    def _add(self, digest: int, key: Any, value: Any) -> None:
        self._make_room(1)
        entries = self._entries
        entries.append((digest, key, value))
        self._index.insert(digest, len(entries) - 1)
        self._live += 1
        self._version += 1

    def __delitem__(self, key: Any) -> None:
        position = self._index.remove(self._digest(key), key, self._entries)
        if position < 0:
            raise KeyError(key)
        self._forget(position)

    def pop(self, key: Any, default: Any = _MISSING) -> Any:
        position = self._index.remove(self._digest(key), key, self._entries)
        if position < 0:
            if default is _MISSING:
                raise KeyError(key)
            return default
        value = self._entries[position][2]
        self._forget(position)
        return value

    def popitem(self) -> tuple[Any, Any]:
        if not self._live:
            raise KeyError("popitem(): map is empty")
        position = len(self._entries) - 1
        digest, key, value = self._entries[position]
        self._index.remove(digest, key, self._entries)
        self._forget(position)
        return key, value

    def clear(self) -> None:
        self._index = type(self._index)(self._floor)
        self._entries = []
        self._live = 0
        self._holes = 0
        self._version += 1

    def update(self, other: Any = (), /, **kwargs: Any) -> None:
        if isinstance(other, HashMap):
            if not self._live:
                self._make_room(len(other))
            for key, value in other._walk(_PAIR):
                self[key] = value
        elif isinstance(other, Mapping):
            if not self._live:
                self._make_room(len(other))
            for key in other:
                self[key] = other[key]
        elif hasattr(other, "keys"):
            for key in other.keys():
                self[key] = other[key]
        else:
            for number, pair in enumerate(other):
                try:
                    key, value = pair
                except (TypeError, ValueError):
                    raise TypeError(f"item #{number} is not a (key, value) pair: {pair!r}") from None
                self[key] = value
        for key, value in kwargs.items():
            self[key] = value

    def reserve(self, count: int) -> None:
        if isinstance(count, bool) or not isinstance(count, int):
            raise TypeError(f"count must be an integer, got {type(count).__name__}")
        if count < 0:
            raise ValueError(f"count must not be negative, got {count}")
        self._make_room(count)

    def compact(self) -> None:
        capacity = self._floor
        while self._live > capacity * self._max_load:
            capacity *= 2
        self._rebuild(capacity)

    def _make_room(self, extra: int) -> None:
        index = self._index
        limit = index.capacity * self._max_load
        if index.occupied + extra <= limit:
            return
        needed = self._live + extra
        capacity = index.capacity
        if needed * 2 > limit:
            capacity *= 2
            while needed > capacity * self._max_load:
                capacity *= 2
        self._rebuild(capacity)

    def _forget(self, position: int) -> None:
        entries = self._entries
        entries[position] = None
        self._live -= 1
        self._version += 1
        if position == len(entries) - 1:
            entries.pop()
            while entries and entries[-1] is None:
                entries.pop()
                self._holes -= 1
        else:
            self._holes += 1
        self._settle()

    def _settle(self) -> None:
        capacity = self._index.capacity
        if capacity > self._floor and self._live * 4 <= capacity * self._max_load:
            while capacity // 2 >= self._floor and self._live * 2 <= (capacity // 2) * self._max_load:
                capacity //= 2
            self._rebuild(capacity)
        elif self._holes > COMPACT_FLOOR and self._holes > self._live:
            self._rebuild(capacity)

    def _rebuild(self, capacity: int) -> None:
        entries = [entry for entry in self._entries if entry is not None] if self._holes else self._entries
        index = type(self._index)(capacity)
        for position, entry in enumerate(entries):
            index.insert(entry[0], position)
        self._entries = entries
        self._index = index
        self._holes = 0
        self._version += 1
        self._rebuilds += 1

    def _walk(self, part: int, reverse: bool = False) -> Iterator[Any]:
        version = self._version
        entries = self._entries
        order = range(len(entries) - 1, -1, -1) if reverse else range(len(entries))
        for position in order:
            if self._version != version:
                raise RuntimeError("HashMap changed size during iteration")
            entry = entries[position]
            if entry is None:
                continue
            yield (entry[1], entry[2]) if part == _PAIR else entry[part]
        if self._version != version:
            raise RuntimeError("HashMap changed size during iteration")

    def __iter__(self) -> Iterator[Any]:
        return self._walk(_KEY)

    def __reversed__(self) -> Iterator[Any]:
        return self._walk(_KEY, reverse=True)

    def keys(self) -> HashMapKeys:
        return HashMapKeys(self)

    def values(self) -> HashMapValues:
        return HashMapValues(self)

    def items(self) -> HashMapItems:
        return HashMapItems(self)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Mapping):
            return NotImplemented
        if len(self) != len(other):
            return False
        try:
            for key, value in self._walk(_PAIR):
                if key not in other:
                    return False
                theirs = other[key]
                if theirs is not value and theirs != value:
                    return False
        except TypeError:
            return False
        return True

    __hash__ = None

    def __or__(self, other: Any) -> HashMap:
        if not isinstance(other, Mapping):
            return NotImplemented
        merged = self.copy()
        merged.update(other)
        return merged

    def __ror__(self, other: Any) -> HashMap:
        if not isinstance(other, Mapping):
            return NotImplemented
        merged = self._blank()
        merged.update(other)
        merged.update(self)
        return merged

    def __ior__(self, other: Any) -> HashMap:
        self.update(other)
        return self

    def _options(self) -> dict[str, Any]:
        return {
            "capacity": self._floor,
            "max_load": self._max_load,
            "strategy": self._strategy,
            "hasher": self._hasher,
        }

    def _blank(self) -> HashMap:
        cls = type(self)
        blank = cls.__new__(cls)
        blank._setup(**self._options())
        return blank

    def copy(self) -> HashMap:
        clone = self._blank()
        clone._entries = list(self._entries)
        clone._holes = self._holes
        clone._live = self._live
        clone._rebuild(self._index.capacity)
        clone._rebuilds = 0
        clone._version = 0
        return clone

    __copy__ = copy

    def __reduce__(self) -> tuple[Any, ...]:
        return (_restore, (type(self), list(self._walk(_PAIR)), self._options()))

    def _describe_options(self) -> str:
        parts = []
        if self._floor != DEFAULT_CAPACITY:
            parts.append(f"capacity={self._floor}")
        if self._max_load != DEFAULT_MAX_LOAD:
            parts.append(f"max_load={self._max_load:g}")
        if self._strategy != DEFAULT_STRATEGY:
            parts.append(f"strategy={self._strategy!r}")
        if not self._trusted:
            parts.append(f"hasher={hasher_name(self._hasher)}")
        return "".join(f", {part}" for part in parts)

    @reprlib.recursive_repr("{...}")
    def __str__(self) -> str:
        return "{" + ", ".join(f"{key!r}: {value!r}" for key, value in self._walk(_PAIR)) + "}"

    @reprlib.recursive_repr("HashMap(...)")
    def __repr__(self) -> str:
        body = "{" + ", ".join(f"{key!r}: {value!r}" for key, value in self._walk(_PAIR)) + "}"
        return f"{type(self).__name__}({body}{self._describe_options()})"

    def layout(self) -> list[Slot]:
        return self._index.slots(self._entries)

    def stats(self) -> TableStats:
        index = self._index
        hits = index.hit_steps(self._entries)
        misses = index.miss_steps(self._entries)
        return TableStats(
            strategy=self._strategy,
            size=self._live,
            capacity=index.capacity,
            load_factor=index.occupied / index.capacity,
            tombstones=index.tombstones,
            empty_slots=index.empty_slots(),
            rebuilds=self._rebuilds,
            mean_hit=average(hits),
            max_hit=max(hits, default=0),
            mean_miss=average(misses),
            max_miss=max(misses, default=0),
            longest_run=index.longest_run(),
            hit_histogram=histogram(hits),
        )
