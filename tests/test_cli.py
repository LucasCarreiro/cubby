from __future__ import annotations

import io
import json
import subprocess
import sys

import pytest

from cubby import __version__
from cubby.cli import build_parser, main, run


@pytest.fixture(autouse=True)
def plain_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "120")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("TTY_COMPATIBLE", raising=False)


def call(capsys: pytest.CaptureFixture[str], *args: str, stdin: str | None = None) -> tuple[int, str, str]:
    code = main(list(args), stdin=io.StringIO(stdin) if stdin is not None else None)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def rows(output: str) -> list[list[str]]:
    return [line.split() for line in output.splitlines()]


def test_show_draws_every_slot(capsys) -> None:
    code, out, err = call(capsys, "show", "apple", "banana", "cherry")
    assert code == 0
    assert err == ""
    lines = out.splitlines()
    assert lines[0] == "robinhood · 3 keys in 8 slots · load 0.38 · hasher stable"
    assert lines[1].split() == ["Slot", "Key", "Home", "Steps"]
    assert len(lines) == 2 + 8 + 1
    assert all(name in out for name in ("apple", "banana", "cherry"))
    assert lines[-1].startswith("hit: 1.")


def test_show_output_is_the_same_in_every_run() -> None:
    command = [sys.executable, "-m", "cubby", "show", "apple", "banana", "cherry", "date"]
    outputs = {
        subprocess.run(command, capture_output=True, text=True, check=True, env={"PYTHONHASHSEED": seed, "COLUMNS": "100"}).stdout
        for seed in ("1", "2")
    }
    assert len(outputs) == 1


def test_show_with_integers_and_the_builtin_hash(capsys) -> None:
    code, out, _ = call(capsys, "show", "--int", "3", "11", "5", "--hasher", "builtin", "-s", "linear")
    assert code == 0
    table = {row[0]: row[1:] for row in rows(out)[2:10]}
    assert table["3"] == ["3", "3", "1"]
    assert table["4"] == ["11", "3", "2"]
    assert table["5"] == ["5", "5", "1"]
    assert table["0"] == ["·"]


def test_show_marks_tombstones(capsys) -> None:
    code, out, _ = call(capsys, "show", "--int", "1", "9", "17", "-d", "9", "--hasher", "builtin", "-s", "linear")
    assert code == 0
    assert "✗ tombstone" in out
    assert "1 tombstone" in out
    assert rows(out)[4] == ["2", "✗", "tombstone"]
    assert rows(out)[5] == ["3", "17", "1", "3"]


def test_show_chains(capsys) -> None:
    code, out, _ = call(capsys, "show", "--int", "1", "9", "17", "--hasher", "builtin", "-s", "chaining")
    assert code == 0
    assert "1 → 9 → 17" in out
    assert "1, 2, 3" in out


def test_show_can_hide_empty_slots(capsys) -> None:
    code, out, _ = call(capsys, "show", "a", "b", "--hide-empty")
    assert code == 0
    assert "·" not in out.replace(" · ", "")
    assert len(out.splitlines()) == 2 + 2 + 1


def test_show_reads_keys_from_a_file(capsys, tmp_path) -> None:
    source = tmp_path / "keys.txt"
    source.write_text("pear\n\nfig\napple\n", encoding="utf-8")
    code, out, _ = call(capsys, "show", "apple", "--file", str(source))
    assert code == 0
    assert out.splitlines()[0].startswith("robinhood · 3 keys")


def test_show_reads_keys_from_standard_input(capsys) -> None:
    code, out, _ = call(capsys, "show", "-f", "-", stdin="x\ny\n")
    assert code == 0
    assert "2 keys" in out.splitlines()[0]


def test_show_warns_about_unknown_keys_to_delete(capsys) -> None:
    code, out, err = call(capsys, "show", "a", "b", "-d", "zzz", "-d", "a")
    assert code == 0
    assert "warning: 'zzz' is not in the table" in err
    assert "1 key in 8 slots" in out


def test_show_needs_keys(capsys) -> None:
    code, out, err = call(capsys, "show")
    assert code == 2
    assert out == ""
    assert "give at least one key" in err


def test_show_rejects_bad_integers(capsys) -> None:
    code, _, err = call(capsys, "show", "--int", "4", "four")
    assert code == 2
    assert "key 2: 'four' is not an integer" in err


def test_show_rejects_an_impossible_load(capsys) -> None:
    code, _, err = call(capsys, "show", "a", "-s", "linear", "-m", "1.5")
    assert code == 2
    assert "max_load must be greater than 0 and less than 1 for linear" in err


def test_show_accepts_dense_chaining(capsys) -> None:
    code, out, _ = call(capsys, "show", "a", "b", "c", "d", "-s", "chaining", "-m", "4", "-c", "1")
    assert code == 0
    assert "4 keys in 1 slot" in out


def test_compare_lists_every_strategy(capsys) -> None:
    code, out, _ = call(capsys, "compare", "-n", "200")
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "200 keys (text) · max load 0.75 · hasher stable"
    assert [line.split()[0] for line in lines[2:5]] == ["chaining", "linear", "robinhood"]
    assert lines[-1].startswith("steps =")


def test_compare_as_json_with_removals(capsys) -> None:
    code, out, _ = call(capsys, "compare", "-n", "100", "--remove", "0.5", "-o", "json", "-k", "words")
    assert code == 0
    payload = json.loads(out)
    assert payload["keys"] == 100
    assert payload["removed"] == 50
    assert [result["strategy"] for result in payload["results"]] == ["chaining", "linear", "robinhood"]
    assert all(result["size"] == 50 for result in payload["results"])


def test_compare_mentions_removals_in_the_heading(capsys) -> None:
    code, out, _ = call(capsys, "compare", "-n", "40", "--remove", "0.25", "-s", "linear")
    assert code == 0
    assert out.splitlines()[0].endswith("then removed 10")


def test_compare_selected_strategies_once_each(capsys) -> None:
    code, out, _ = call(capsys, "compare", "-n", "10", "-s", "linear", "-s", "linear", "-o", "json")
    assert code == 0
    assert [result["strategy"] for result in json.loads(out)["results"]] == ["linear"]


def test_compare_reads_integer_keys_from_a_file(capsys, tmp_path) -> None:
    source = tmp_path / "ids.txt"
    source.write_text("10\n20\n30\n", encoding="utf-8")
    code, out, _ = call(capsys, "compare", "-f", str(source), "--int")
    assert code == 0
    assert out.splitlines()[0].startswith(f"3 keys from {source}")


def test_compare_reports_unreadable_files(capsys, tmp_path) -> None:
    code, _, err = call(capsys, "compare", "-f", str(tmp_path / "missing.txt"))
    assert code == 2
    assert "cannot read" in err


def test_compare_reports_empty_files(capsys, tmp_path) -> None:
    source = tmp_path / "empty.txt"
    source.write_text("\n\n", encoding="utf-8")
    code, _, err = call(capsys, "compare", "-f", str(source))
    assert code == 2
    assert "no keys found" in err


def test_spread_table(capsys) -> None:
    code, out, _ = call(capsys, "spread", "-n", "300", "-k", "words")
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "300 keys (words) into 300 buckets · hasher stable"
    assert lines[1].split()[:3] == ["Keys", "in", "bucket"]
    assert lines[-1].startswith("dispersion ")


def test_spread_as_json(capsys) -> None:
    code, out, _ = call(capsys, "spread", "-n", "500", "-b", "50", "--hasher", "length", "-o", "json")
    assert code == 0
    payload = json.loads(out)
    assert payload["buckets"] == 50
    assert payload["hasher"] == "length"
    assert payload["fullest"] == 400
    assert sum(payload["observed"].values()) == 50


def test_spread_reads_standard_input(capsys) -> None:
    code, out, _ = call(capsys, "spread", "-f", "-", stdin="a\nb\nc\n")
    assert code == 0
    assert out.splitlines()[0] == "3 keys from standard input into 3 buckets · hasher stable"


def test_bench_as_json(capsys) -> None:
    code, out, _ = call(capsys, "bench", "-n", "50", "-r", "1", "-o", "json")
    assert code == 0
    payload = json.loads(out)
    assert [result["name"] for result in payload["results"]] == ["dict", "chaining", "linear", "robinhood"]
    assert payload["keys"] == 50


def test_bench_table(capsys) -> None:
    code, out, _ = call(capsys, "bench", "-n", "30", "-r", "1", "-k", "int", "-s", "chaining")
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "30 keys (int) · best of 1 · time per key"
    assert "vs dict" in lines[1]
    assert lines[2].split()[0] == "dict"
    assert lines[3].split()[0] == "chaining"


def test_bench_without_dict(capsys) -> None:
    code, out, _ = call(capsys, "bench", "-n", "20", "-r", "1", "--no-dict", "-s", "linear")
    assert code == 0
    assert "vs dict" not in out
    assert "dict" not in out.split("\n", 1)[1]


def test_bench_needs_keys(capsys) -> None:
    code, _, err = call(capsys, "bench", "-n", "0")
    assert code == 2
    assert "nothing to time" in err


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["juggle"],
        ["compare", "--remove", "2"],
        ["compare", "-n", "-5"],
        ["show", "a", "-c", "0"],
        ["show", "a", "-m", "lots"],
        ["show", "a", "-s", "cuckoo"],
        ["spread", "-b", "zero"],
        ["bench", "-r", "0"],
        ["compare", "--remove", "half"],
    ],
)
def test_bad_arguments_exit_with_usage_error(capsys, args: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(args)
    assert stopped.value.code == 2
    assert "usage:" in capsys.readouterr().err


def test_version(capsys) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["--version"])
    assert stopped.value.code == 0
    assert capsys.readouterr().out.strip() == f"cubby {__version__}"


def test_help_lists_the_commands() -> None:
    text = build_parser().format_help()
    for command in ("show", "compare", "spread", "bench"):
        assert command in text


def test_run_exits_with_the_command_status(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["cubby", "show"])
    with pytest.raises(SystemExit) as stopped:
        run()
    assert stopped.value.code == 2


def test_module_entry_point() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "cubby", "--version"], capture_output=True, text=True, check=True
    )
    assert completed.stdout.strip() == f"cubby {__version__}"
