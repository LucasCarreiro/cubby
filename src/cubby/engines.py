from __future__ import annotations

from typing import Any, Optional, Tuple

from cubby.stats import Placement, Slot

Entry = Optional[Tuple[int, Any, Any]]

EMPTY = -1
DELETED = -2


class ChainingIndex:
    name = "chaining"
    load_ceiling = 8.0
    ceiling_inclusive = True

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.buckets: list[list[int]] = [[] for _ in range(capacity)]
        self.count = 0
        self.tombstones = 0

    @property
    def occupied(self) -> int:
        return self.count

    def find(self, digest: int, key: Any, entries: list[Entry]) -> int:
        for position in self.buckets[digest % self.capacity]:
            stored_digest, stored_key, _ = entries[position]
            if stored_key is key or (stored_digest == digest and stored_key == key):
                return position
        return -1

    def insert(self, digest: int, position: int) -> None:
        self.buckets[digest % self.capacity].append(position)
        self.count += 1

    def remove(self, digest: int, key: Any, entries: list[Entry]) -> int:
        bucket = self.buckets[digest % self.capacity]
        for offset, position in enumerate(bucket):
            stored_digest, stored_key, _ = entries[position]
            if stored_key is key or (stored_digest == digest and stored_key == key):
                del bucket[offset]
                self.count -= 1
                return position
        return -1

    def hit_steps(self, entries: list[Entry]) -> list[int]:
        return [offset + 1 for bucket in self.buckets for offset in range(len(bucket))]

    def miss_steps(self, entries: list[Entry]) -> list[int]:
        return [len(bucket) + 1 for bucket in self.buckets]

    def longest_run(self) -> int:
        return max((len(bucket) for bucket in self.buckets), default=0)

    def empty_slots(self) -> int:
        return sum(1 for bucket in self.buckets if not bucket)

    def slots(self, entries: list[Entry]) -> list[Slot]:
        layout = []
        for index, bucket in enumerate(self.buckets):
            placements = tuple(
                Placement(entries[position][1], entries[position][2], index, offset + 1)
                for offset, position in enumerate(bucket)
            )
            layout.append(Slot(index, "used" if placements else "empty", placements))
        return layout


class _OpenAddressing:
    name = ""
    load_ceiling = 1.0
    ceiling_inclusive = False

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.table = [EMPTY] * capacity
        self.count = 0
        self.tombstones = 0

    @property
    def occupied(self) -> int:
        return self.count + self.tombstones

    def find(self, digest: int, key: Any, entries: list[Entry]) -> int:
        slot = self._locate(digest, key, entries)
        return self.table[slot] if slot >= 0 else -1

    def _locate(self, digest: int, key: Any, entries: list[Entry]) -> int:
        raise NotImplementedError

    def longest_run(self) -> int:
        table = self.table
        if EMPTY not in table:
            return self.capacity
        start = table.index(EMPTY)
        longest = run = 0
        for step in range(1, self.capacity + 1):
            if table[(start + step) % self.capacity] == EMPTY:
                run = 0
            else:
                run += 1
                longest = max(longest, run)
        return longest

    def empty_slots(self) -> int:
        return self.table.count(EMPTY)

    def _home(self, position: int, entries: list[Entry]) -> int:
        return entries[position][0] % self.capacity


class LinearIndex(_OpenAddressing):
    name = "linear"

    def _locate(self, digest: int, key: Any, entries: list[Entry]) -> int:
        table = self.table
        capacity = self.capacity
        slot = digest % capacity
        for _ in range(capacity):
            position = table[slot]
            if position == EMPTY:
                return -1
            if position >= 0:
                stored_digest, stored_key, _ = entries[position]
                if stored_key is key or (stored_digest == digest and stored_key == key):
                    return slot
            slot += 1
            if slot == capacity:
                slot = 0
        return -1

    def insert(self, digest: int, position: int) -> None:
        table = self.table
        capacity = self.capacity
        slot = digest % capacity
        while table[slot] >= 0:
            slot += 1
            if slot == capacity:
                slot = 0
        if table[slot] == DELETED:
            self.tombstones -= 1
        table[slot] = position
        self.count += 1

    def remove(self, digest: int, key: Any, entries: list[Entry]) -> int:
        slot = self._locate(digest, key, entries)
        if slot < 0:
            return -1
        table = self.table
        capacity = self.capacity
        position = table[slot]
        self.count -= 1
        if table[(slot + 1) % capacity] == EMPTY:
            table[slot] = EMPTY
            previous = (slot - 1) % capacity
            while table[previous] == DELETED:
                table[previous] = EMPTY
                self.tombstones -= 1
                previous = (previous - 1) % capacity
        else:
            table[slot] = DELETED
            self.tombstones += 1
        return position

    def hit_steps(self, entries: list[Entry]) -> list[int]:
        capacity = self.capacity
        return [
            (slot - self._home(position, entries)) % capacity + 1
            for slot, position in enumerate(self.table)
            if position >= 0
        ]

    def miss_steps(self, entries: list[Entry]) -> list[int]:
        table = self.table
        capacity = self.capacity
        if EMPTY not in table:
            return [capacity] * capacity
        steps = [0] * capacity
        start = table.index(EMPTY)
        run = 0
        for back in range(capacity):
            slot = (start - back) % capacity
            run = 1 if table[slot] == EMPTY else run + 1
            steps[slot] = run
        return steps

    def slots(self, entries: list[Entry]) -> list[Slot]:
        layout = []
        for slot, position in enumerate(self.table):
            if position == EMPTY:
                layout.append(Slot(slot, "empty"))
            elif position == DELETED:
                layout.append(Slot(slot, "deleted"))
            else:
                home = self._home(position, entries)
                steps = (slot - home) % self.capacity + 1
                _, key, value = entries[position]
                layout.append(Slot(slot, "used", (Placement(key, value, home, steps),)))
        return layout


class RobinHoodIndex(_OpenAddressing):
    name = "robinhood"

    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self.distance = [0] * capacity

    def _locate(self, digest: int, key: Any, entries: list[Entry]) -> int:
        table = self.table
        distance = self.distance
        capacity = self.capacity
        slot = digest % capacity
        travelled = 0
        while True:
            position = table[slot]
            if position == EMPTY or distance[slot] < travelled:
                return -1
            stored_digest, stored_key, _ = entries[position]
            if stored_key is key or (stored_digest == digest and stored_key == key):
                return slot
            slot += 1
            travelled += 1
            if slot == capacity:
                slot = 0

    def insert(self, digest: int, position: int) -> None:
        table = self.table
        distance = self.distance
        capacity = self.capacity
        slot = digest % capacity
        carried = position
        travelled = 0
        while True:
            resident = table[slot]
            if resident == EMPTY:
                table[slot] = carried
                distance[slot] = travelled
                self.count += 1
                return
            if distance[slot] < travelled:
                table[slot], carried = carried, resident
                distance[slot], travelled = travelled, distance[slot]
            slot += 1
            travelled += 1
            if slot == capacity:
                slot = 0

    def remove(self, digest: int, key: Any, entries: list[Entry]) -> int:
        slot = self._locate(digest, key, entries)
        if slot < 0:
            return -1
        table = self.table
        distance = self.distance
        capacity = self.capacity
        position = table[slot]
        while True:
            following = (slot + 1) % capacity
            if table[following] == EMPTY or distance[following] == 0:
                table[slot] = EMPTY
                distance[slot] = 0
                break
            table[slot] = table[following]
            distance[slot] = distance[following] - 1
            slot = following
        self.count -= 1
        return position

    def hit_steps(self, entries: list[Entry]) -> list[int]:
        return [self.distance[slot] + 1 for slot, position in enumerate(self.table) if position >= 0]

    def miss_steps(self, entries: list[Entry]) -> list[int]:
        table = self.table
        distance = self.distance
        capacity = self.capacity
        steps = []
        for home in range(capacity):
            slot = home
            travelled = 0
            while table[slot] != EMPTY and distance[slot] >= travelled:
                slot = (slot + 1) % capacity
                travelled += 1
            steps.append(travelled + 1)
        return steps

    def slots(self, entries: list[Entry]) -> list[Slot]:
        layout = []
        for slot, position in enumerate(self.table):
            if position == EMPTY:
                layout.append(Slot(slot, "empty"))
            else:
                _, key, value = entries[position]
                home = (slot - self.distance[slot]) % self.capacity
                layout.append(Slot(slot, "used", (Placement(key, value, home, self.distance[slot] + 1),)))
        return layout


STRATEGIES = {
    ChainingIndex.name: ChainingIndex,
    LinearIndex.name: LinearIndex,
    RobinHoodIndex.name: RobinHoodIndex,
}

STRATEGY_HELP = {
    "chaining": "every slot keeps a small list of the entries that land on it",
    "linear": "a taken slot sends the entry to the next free one; removals leave tombstones",
    "robinhood": "linear probing where entries far from home take the place of closer ones; removals shift the run back",
}
