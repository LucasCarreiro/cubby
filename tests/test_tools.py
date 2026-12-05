from __future__ import annotations

import itertools
import math

import pytest
from conftest import same_home

from cubby.bench import PHASES, Timing, run_benchmark
from cubby.keys import KINDS, absent_keys, generate_keys, parse_keys
from cubby.render import bar, format_ns, key_text, plural
from cubby.spread import Spread, measure_spread, poisson_counts


@pytest.mark.parametrize("kind", list(KINDS))
def test_generated_keys_are_distinct_and_counted(kind: str) -> None:
    keys = generate_keys(kind, 500, seed=3)
    assert len(keys) == 500
    assert len(set(keys)) == 500


def test_text_and_int_keys_are_sequential() -> None:
    assert generate_keys("text", 3) == ["key-0", "key-1", "key-2"]
    assert generate_keys("int", 4) == [0, 1, 2, 3]
    assert generate_keys("int", 0) == []


@pytest.mark.parametrize("kind", ["random", "words"])
def test_random_keys_follow_the_seed(kind: str) -> None:
    assert generate_keys(kind, 50, seed=1) == generate_keys(kind, 50, seed=1)
    assert generate_keys(kind, 50, seed=1) != generate_keys(kind, 50, seed=2)


def test_words_look_like_words() -> None:
    for word in generate_keys("words", 200, seed=5):
        assert word.isalpha() and word.islower()
        assert 3 <= len(word) <= 9


def test_random_keys_stay_below_the_bound() -> None:
    assert all(0 <= key < 1 << 40 for key in generate_keys("random", 100))


def test_generate_keys_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="unknown key kind 'uuid'"):
        generate_keys("uuid", 3)
    with pytest.raises(ValueError, match="must not be negative"):
        generate_keys("text", -1)


def test_absent_keys_for_text() -> None:
    keys = ["absent-0", "absent-2", "pear"]
    assert absent_keys(keys, 3) == ["absent-1", "absent-3", "absent-4"]


def test_absent_keys_for_integers() -> None:
    assert absent_keys([0, 1, -2], 3) == [-1, -3, -4]
    assert absent_keys([], 2) == ["absent-0", "absent-1"]


def test_parse_keys_strips_skips_blanks_and_duplicates() -> None:
    assert parse_keys([" pear ", "", "fig", "pear", "  "]) == ["pear", "fig"]


def test_parse_keys_as_integers() -> None:
    assert parse_keys(["3", " 10", "03"], as_int=True) == [3, 10]
    with pytest.raises(ValueError, match="line 2: 'ten' is not an integer"):
        parse_keys(["1", "ten"], as_int=True)
    with pytest.raises(ValueError, match="key 1: 'x' is not an integer"):
        parse_keys(["x"], as_int=True, source="key")


def test_spread_of_sequential_integers_is_perfect() -> None:
    spread = measure_spread(list(range(100)), 100, "builtin")
    assert spread.observed == {1: 100}
    assert spread.dispersion == 0
    assert spread.fullest == 1
    assert spread.empty_share == 0
    assert spread.hasher == "builtin"


def test_spread_with_one_home_puts_everything_in_one_bucket() -> None:
    spread = measure_spread(["a", "b", "c", "d"], 4, same_home)
    assert spread.observed == {0: 3, 4: 1}
    assert spread.fullest == 4
    assert spread.dispersion == pytest.approx(3.0)
    assert spread.empty_share == 0.75


def test_spread_of_the_stable_hash_looks_random() -> None:
    keys = generate_keys("words", 5000, seed=11)
    spread = measure_spread(keys, 5000, "stable")
    assert 0.8 < spread.dispersion < 1.2
    assert abs(spread.empty_share - spread.expected_empty_share) < 0.03


def test_spread_of_a_weak_hash_clumps() -> None:
    keys = generate_keys("words", 2000, seed=11)
    assert measure_spread(keys, 2000, "length").dispersion > 50
    assert measure_spread(keys, 2000, "first").dispersion > 20


def test_spread_rejects_zero_buckets() -> None:
    with pytest.raises(ValueError, match="buckets must be at least 1"):
        measure_spread(["a"], 0)


def test_spread_with_no_keys() -> None:
    spread = measure_spread([], 10)
    assert spread.dispersion == 0
    assert spread.observed == {0: 10}
    assert spread.expected == {0: 10.0}
    assert spread.expected_empty_share == 1.0


def test_poisson_counts_add_up_to_the_bucket_count() -> None:
    counts = poisson_counts(1.0, 1000, 20)
    assert sum(counts.values()) == pytest.approx(1000, abs=0.1)
    assert counts[0] == pytest.approx(1000 / math.e)
    assert counts[1] == pytest.approx(counts[0])


def test_poisson_counts_survive_huge_means() -> None:
    counts = poisson_counts(2000.0, 1000, 3000)
    assert all(math.isfinite(value) for value in counts.values())
    assert sum(counts.values()) == pytest.approx(1000, rel=0.01)
    assert max(counts, key=counts.get) in (1999, 2000)


def test_spread_rows_list_observed_and_likely_loads() -> None:
    spread = measure_spread(list(range(100)), 100, "builtin")
    labels = [row.label for row in spread.rows()]
    assert labels[:3] == ["0", "1", "2"]
    assert spread.rows()[1].observed == 100


def test_spread_rows_are_grouped_when_there_are_many() -> None:
    observed = {load: 1 for load in range(0, 100)}
    spread = Spread("custom", keys=4950, buckets=100, fullest=99, dispersion=10.0, observed=observed, expected={})
    rows = spread.rows(limit=10)
    assert len(rows) == 10
    assert rows[0].label == "0-9"
    assert sum(row.observed for row in rows) == 100


def test_spread_as_dict() -> None:
    payload = measure_spread(["a", "b"], 4, "stable").as_dict()
    assert payload["keys"] == 2
    assert payload["buckets"] == 4
    assert sum(payload["observed"].values()) == 4


def ticking_clock(step: float = 0.001):
    counter = itertools.count()
    return lambda: next(counter) * step


def test_benchmark_reports_time_per_key() -> None:
    keys = generate_keys("text", 10)
    timings = run_benchmark(keys, ["linear", "chaining"], repeat=2, clock=ticking_clock())
    assert [timing.name for timing in timings] == ["dict", "linear", "chaining"]
    for timing in timings:
        assert timing.insert_ns == pytest.approx(0.001 / 10 * 1e9)
        assert timing.total_ns == pytest.approx(4 * 0.001 / 10 * 1e9)


def test_benchmark_without_dict_and_with_real_clock() -> None:
    timings = run_benchmark(list(range(200)), ["robinhood"], repeat=1, include_dict=False)
    assert [timing.name for timing in timings] == ["robinhood"]
    assert all(value > 0 for value in (timings[0].insert_ns, timings[0].hit_ns, timings[0].miss_ns))


def test_benchmark_checks_options_before_timing() -> None:
    with pytest.raises(ValueError, match="less than 1 for linear"):
        run_benchmark(["a"], ["linear"], max_load=2)
    with pytest.raises(ValueError, match="repeat must be at least 1"):
        run_benchmark(["a"], ["linear"], repeat=0)


def test_timing_as_dict() -> None:
    timing = Timing("dict", 10.04, 20.0, 30.0, 40.0)
    assert timing.as_dict() == {"name": "dict", "insert_ns": 10.0, "hit_ns": 20.0, "miss_ns": 30.0, "delete_ns": 40.0}
    assert PHASES == ("insert", "hit", "miss", "delete")


@pytest.mark.parametrize(
    ("value", "text"),
    [(12.4, "12 ns"), (999, "999 ns"), (1_500, "1.50 µs"), (2_346_000, "2.35 ms")],
)
def test_format_ns(value: float, text: str) -> None:
    assert format_ns(value) == text


def test_bar() -> None:
    assert bar(10, 10, width=4) == "████"
    assert bar(5, 10, width=4) == "██"
    assert bar(3, 8, width=4) == "█▌"
    assert bar(0, 10) == ""
    assert bar(1, 0) == ""


def test_plural_and_key_text() -> None:
    assert plural(1, "key") == "1 key"
    assert plural(0, "key") == "0 keys"
    assert key_text("pear") == "pear"
    assert key_text(5) == "5"
    assert key_text((1, "a")) == "(1, 'a')"
