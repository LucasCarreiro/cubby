from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from rich.table import Table
from rich.text import Text

from cubby.bench import Timing
from cubby.spread import Spread
from cubby.stats import Slot, TableStats

BAR_WIDTH = 30


def format_ns(nanoseconds: float) -> str:
    if nanoseconds < 1_000:
        return f"{nanoseconds:.0f} ns"
    if nanoseconds < 1_000_000:
        return f"{nanoseconds / 1_000:.2f} µs"
    return f"{nanoseconds / 1_000_000:.2f} ms"


def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def key_text(key: Any) -> str:
    return str(key) if isinstance(key, (str, int)) else repr(key)


def layout_table(slots: Sequence[Slot], hide_empty: bool = False) -> Table:
    table = Table(box=None, pad_edge=False, header_style="bold")
    table.add_column("Slot", justify="right", no_wrap=True)
    table.add_column("Key", overflow="fold")
    table.add_column("Home", justify="right", no_wrap=True)
    table.add_column("Steps", justify="right", no_wrap=True)
    for slot in slots:
        if slot.is_empty:
            if not hide_empty:
                table.add_row(str(slot.index), Text("·", style="dim"), "", "")
            continue
        if slot.is_deleted:
            table.add_row(str(slot.index), Text("✗ tombstone", style="red dim"), "", "")
            continue
        keys = Text()
        for number, placement in enumerate(slot.entries):
            if number:
                keys.append(" → ", style="dim")
            keys.append(key_text(placement.key), style="yellow" if placement.steps > 1 else "")
        homes = ", ".join(sorted({str(placement.home) for placement in slot.entries}))
        steps = ", ".join(str(placement.steps) for placement in slot.entries)
        table.add_row(str(slot.index), keys, homes, steps)
    return table


def layout_heading(stats: TableStats, hasher: str) -> Text:
    text = Text()
    text.append(stats.strategy, style="bold")
    text.append(
        f" · {plural(stats.size, 'key')} in {plural(stats.capacity, 'slot')}"
        f" · load {stats.load_factor:.2f} · hasher {hasher}"
    )
    return text


def layout_footer(stats: TableStats) -> Text:
    parts = [
        f"hit: {stats.mean_hit:.2f} steps on average, worst {stats.max_hit}",
        f"miss: {stats.mean_miss:.2f}, worst {stats.max_miss}",
    ]
    if stats.tombstones:
        parts.append(plural(stats.tombstones, "tombstone"))
    return Text(" · ".join(parts), style="dim")


def _avg_max(mean: float, worst: int, best: bool) -> Text:
    text = Text(f"{mean:.2f}", style="green" if best else "")
    text.append(f" / {worst}")
    return text


def compare_table(rows: Sequence[TableStats]) -> Table:
    table = Table(box=None, pad_edge=False, header_style="bold")
    table.add_column("Strategy", no_wrap=True)
    table.add_column("Slots", justify="right")
    table.add_column("Load", justify="right")
    table.add_column("Tombs", justify="right")
    table.add_column("Rebuilds", justify="right")
    table.add_column("Hit avg/max", justify="right", no_wrap=True)
    table.add_column("Miss avg/max", justify="right", no_wrap=True)
    table.add_column("Max run", justify="right")
    best_hit = min((row.mean_hit for row in rows), default=0.0)
    best_miss = min((row.mean_miss for row in rows), default=0.0)
    for row in rows:
        table.add_row(
            row.strategy,
            str(row.capacity),
            f"{row.load_factor:.2f}",
            str(row.tombstones),
            str(row.rebuilds),
            _avg_max(row.mean_hit, row.max_hit, row.mean_hit == best_hit),
            _avg_max(row.mean_miss, row.max_miss, row.mean_miss == best_miss),
            str(row.longest_run),
        )
    return table


def bar(value: float, largest: float, width: int = BAR_WIDTH) -> str:
    if largest <= 0 or value <= 0:
        return ""
    cells = value / largest * width
    whole = int(cells)
    return "█" * whole + ("▌" if cells - whole >= 0.5 else "")


def spread_table(spread: Spread) -> Table:
    rows = spread.rows()
    largest = max([row.observed for row in rows] + [row.expected for row in rows], default=0)
    table = Table(box=None, pad_edge=False, header_style="bold")
    table.add_column("Keys in bucket", justify="right", no_wrap=True)
    table.add_column("Buckets", justify="right", no_wrap=True)
    table.add_column("Random", justify="right", no_wrap=True)
    table.add_column("", no_wrap=True)
    for row in rows:
        table.add_row(
            row.label,
            str(row.observed),
            f"{row.expected:.1f}",
            Text(bar(row.observed, largest), style="cyan"),
        )
    return table


def spread_summary(spread: Spread) -> Text:
    text = Text()
    text.append(
        f"empty buckets {spread.empty_share:.1%} (random: {spread.expected_empty_share:.1%})"
        f" · fullest bucket holds {plural(spread.fullest, 'key')}\ndispersion "
    )
    if spread.dispersion <= 1.25:
        style = "green"
    elif spread.dispersion <= 2:
        style = "yellow"
    else:
        style = "red"
    text.append(f"{spread.dispersion:.2f}", style=f"bold {style}")
    text.append(" (a random function gives about 1.00; higher means clumps)", style="dim")
    return text


def bench_table(timings: Sequence[Timing]) -> Table:
    baseline = next((timing for timing in timings if timing.name == "dict"), None)
    table = Table(box=None, pad_edge=False, header_style="bold")
    table.add_column("Map", no_wrap=True)
    table.add_column("Insert", justify="right", no_wrap=True)
    table.add_column("Hit", justify="right", no_wrap=True)
    table.add_column("Miss", justify="right", no_wrap=True)
    table.add_column("Delete", justify="right", no_wrap=True)
    if baseline is not None:
        table.add_column("vs dict", justify="right", no_wrap=True)
    for timing in timings:
        cells = [
            timing.name,
            format_ns(timing.insert_ns),
            format_ns(timing.hit_ns),
            format_ns(timing.miss_ns),
            format_ns(timing.delete_ns),
        ]
        if baseline is not None:
            ratio = timing.total_ns / baseline.total_ns if baseline.total_ns else 0.0
            cells.append(f"×{ratio:.1f}")
        table.add_row(*cells)
    return table
