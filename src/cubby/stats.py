from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Placement:
    key: Any
    value: Any
    home: int
    steps: int


@dataclass(frozen=True)
class Slot:
    index: int
    state: str
    entries: tuple[Placement, ...] = ()

    @property
    def is_empty(self) -> bool:
        return self.state == "empty"

    @property
    def is_deleted(self) -> bool:
        return self.state == "deleted"


@dataclass(frozen=True)
class TableStats:
    strategy: str
    size: int
    capacity: int
    load_factor: float
    tombstones: int
    empty_slots: int
    rebuilds: int
    mean_hit: float
    max_hit: int
    mean_miss: float
    max_miss: int
    longest_run: int
    hit_histogram: dict[int, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy,
            "size": self.size,
            "capacity": self.capacity,
            "load_factor": round(self.load_factor, 4),
            "tombstones": self.tombstones,
            "empty_slots": self.empty_slots,
            "rebuilds": self.rebuilds,
            "mean_hit": round(self.mean_hit, 4),
            "max_hit": self.max_hit,
            "mean_miss": round(self.mean_miss, 4),
            "max_miss": self.max_miss,
            "longest_run": self.longest_run,
            "hit_histogram": {str(steps): count for steps, count in self.hit_histogram.items()},
        }


def average(values: list[int]) -> float:
    return sum(values) / len(values) if values else 0.0


def histogram(values: list[int]) -> dict[int, int]:
    return dict(sorted(Counter(values).items()))
