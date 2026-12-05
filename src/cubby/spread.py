from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from cubby.hashing import Hasher, hasher_name, resolve_hasher


@dataclass(frozen=True)
class SpreadRow:
    label: str
    observed: int
    expected: float


@dataclass(frozen=True)
class Spread:
    hasher: str
    keys: int
    buckets: int
    fullest: int
    dispersion: float
    observed: dict[int, int] = field(default_factory=dict)
    expected: dict[int, float] = field(default_factory=dict)

    @property
    def mean(self) -> float:
        return self.keys / self.buckets

    @property
    def empty_share(self) -> float:
        return self.observed.get(0, 0) / self.buckets

    @property
    def expected_empty_share(self) -> float:
        return math.exp(-self.mean)

    def rows(self, limit: int = 24) -> list[SpreadRow]:
        wanted = sorted(set(self.observed) | {load for load, count in self.expected.items() if count >= 0.5})
        if len(wanted) <= limit:
            return [SpreadRow(str(load), self.observed.get(load, 0), self.expected.get(load, 0.0)) for load in wanted]
        low, high = wanted[0], wanted[-1]
        width = math.ceil((high - low + 1) / limit)
        rows = []
        for start in range(low, high + 1, width):
            end = min(start + width - 1, high)
            observed = sum(self.observed.get(load, 0) for load in range(start, end + 1))
            expected = sum(self.expected.get(load, 0.0) for load in range(start, end + 1))
            if observed or expected >= 0.5:
                label = str(start) if end == start else f"{start}-{end}"
                rows.append(SpreadRow(label, observed, expected))
        return rows

    def as_dict(self) -> dict[str, Any]:
        return {
            "hasher": self.hasher,
            "keys": self.keys,
            "buckets": self.buckets,
            "fullest": self.fullest,
            "dispersion": round(self.dispersion, 4),
            "empty_share": round(self.empty_share, 4),
            "expected_empty_share": round(self.expected_empty_share, 4),
            "observed": {str(load): count for load, count in sorted(self.observed.items())},
        }


def poisson_counts(mean: float, buckets: int, upper: int) -> dict[int, float]:
    counts = {}
    for load in range(upper + 1):
        if mean == 0:
            probability = 1.0 if load == 0 else 0.0
        else:
            probability = math.exp(-mean + load * math.log(mean) - math.lgamma(load + 1))
        expected = probability * buckets
        if expected >= 0.005:
            counts[load] = expected
    return counts


def measure_spread(keys: Sequence[Any], buckets: int, hasher: str | Hasher | None = "stable") -> Spread:
    if buckets < 1:
        raise ValueError(f"buckets must be at least 1, got {buckets}")
    function = resolve_hasher(hasher)
    loads = [0] * buckets
    for key in keys:
        loads[function(key) % buckets] += 1
    mean = len(keys) / buckets
    variance = sum((load - mean) ** 2 for load in loads) / buckets
    dispersion = variance / mean if mean else 0.0
    fullest = max(loads)
    upper = max(fullest, math.ceil(mean + 6 * math.sqrt(mean) + 6))
    return Spread(
        hasher=hasher_name(function),
        keys=len(keys),
        buckets=buckets,
        fullest=fullest,
        dispersion=dispersion,
        observed=dict(sorted(Counter(loads).items())),
        expected=poisson_counts(mean, buckets, upper),
    )
