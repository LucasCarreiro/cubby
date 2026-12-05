from __future__ import annotations

import argparse
import json
import random
import sys
from collections.abc import Sequence
from typing import Any, TextIO

from rich.console import Console
from rich.text import Text

from cubby import __version__
from cubby.bench import run_benchmark
from cubby.engines import STRATEGIES, STRATEGY_HELP
from cubby.hashing import HASHER_HELP, HASHERS
from cubby.hashmap import DEFAULT_CAPACITY, DEFAULT_MAX_LOAD, DEFAULT_STRATEGY, HashMap
from cubby.keys import KINDS, generate_keys, parse_keys
from cubby.render import (
    bench_table,
    compare_table,
    layout_footer,
    layout_heading,
    layout_table,
    plural,
    spread_summary,
    spread_table,
)
from cubby.spread import measure_spread


class UsageError(Exception):
    pass


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return value


def _count(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if value < 0:
        raise argparse.ArgumentTypeError(f"must not be negative, got {value}")
    return value


def _number(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None


def _share(text: str) -> float:
    value = _number(text)
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError(f"must be between 0 and 1, got {text}")
    return value


def _choices_help(options: dict[str, str]) -> str:
    return "; ".join(f"{name}: {meaning}" for name, meaning in options.items())


def _add_table_options(parser: argparse.ArgumentParser, hasher: str) -> None:
    parser.add_argument(
        "-c",
        "--capacity",
        type=_positive_int,
        default=DEFAULT_CAPACITY,
        help=f"starting number of slots (default {DEFAULT_CAPACITY})",
    )
    parser.add_argument(
        "-m",
        "--max-load",
        type=_number,
        default=DEFAULT_MAX_LOAD,
        help=f"grow the table once this share of slots is taken (default {DEFAULT_MAX_LOAD})",
    )
    parser.add_argument(
        "--hasher",
        choices=list(HASHERS),
        default=hasher,
        help=f"hash function (default {hasher}); {_choices_help(HASHER_HELP)}",
    )


def _add_key_source(parser: argparse.ArgumentParser, count: int) -> None:
    parser.add_argument(
        "-n",
        "--count",
        type=_count,
        default=count,
        help=f"how many keys to generate (default {count})",
    )
    parser.add_argument(
        "-k",
        "--kind",
        choices=list(KINDS),
        default="text",
        help=f"what the generated keys look like (default text); {_choices_help(KINDS)}",
    )
    parser.add_argument("--seed", type=int, default=0, help="seed for random keys (default 0)")
    parser.add_argument(
        "-f",
        "--file",
        help="read the keys from a file instead, one per line ('-' for standard input)",
    )
    parser.add_argument("--int", dest="as_int", action="store_true", help="read keys from the file as integers")


def _add_output(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-o",
        "--output",
        choices=["table", "json"],
        default="table",
        help="print a table for people or JSON for programs (default table)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cubby",
        description="Look inside a hash map: where keys land, how far they travel, and how collision strategies compare.",
    )
    parser.add_argument("--version", action="version", version=f"cubby {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    commands.required = True

    show = commands.add_parser(
        "show",
        help="draw the slots of a table filled with your keys",
        description="Insert the keys in order and draw every slot of the table: which key sits there, "
        "the slot it hashed to (home) and how many steps a lookup needs to reach it.",
    )
    show.add_argument("keys", nargs="*", metavar="KEY", help="keys to insert, in order")
    show.add_argument("-f", "--file", help="also read keys from a file, one per line ('-' for standard input)")
    show.add_argument("--int", dest="as_int", action="store_true", help="treat every key as an integer")
    show.add_argument(
        "-d",
        "--delete",
        action="append",
        default=[],
        metavar="KEY",
        help="remove this key after inserting all of them; can be repeated",
    )
    show.add_argument(
        "-s",
        "--strategy",
        choices=list(STRATEGIES),
        default=DEFAULT_STRATEGY,
        help=f"collision strategy (default {DEFAULT_STRATEGY}); {_choices_help(STRATEGY_HELP)}",
    )
    _add_table_options(show, "stable")
    show.add_argument("--hide-empty", action="store_true", help="leave empty slots out of the drawing")

    compare = commands.add_parser(
        "compare",
        help="fill every strategy with the same keys and compare lookup costs",
        description="Insert the same keys into a table of each strategy, optionally remove a share of them, "
        "and compare how many steps lookups need.",
    )
    _add_key_source(compare, 1000)
    _add_table_options(compare, "stable")
    compare.add_argument(
        "-s",
        "--strategy",
        action="append",
        choices=list(STRATEGIES),
        help="only compare this strategy; can be repeated (default: all of them)",
    )
    compare.add_argument(
        "--remove",
        type=_share,
        default=0.0,
        metavar="SHARE",
        help="after filling, remove this share of the keys, picked at random (0 to 1, default 0)",
    )
    _add_output(compare)

    spread = commands.add_parser(
        "spread",
        help="check how evenly a hash function scatters keys over buckets",
        description="Drop every key into a bucket chosen by the hash function and compare the bucket sizes "
        "with what a perfectly random function would give.",
    )
    _add_key_source(spread, 1000)
    spread.add_argument(
        "-b",
        "--buckets",
        type=_positive_int,
        help="number of buckets (default: one per key)",
    )
    spread.add_argument(
        "--hasher",
        choices=list(HASHERS),
        default="stable",
        help=f"hash function (default stable); {_choices_help(HASHER_HELP)}",
    )
    _add_output(spread)

    bench = commands.add_parser(
        "bench",
        help="time inserts, lookups and deletes against the built-in dict",
        description="Time every operation per key for each strategy and for the built-in dict. "
        "Numbers depend on your machine; compare them with each other, not across machines.",
    )
    _add_key_source(bench, 10000)
    bench.add_argument(
        "-s",
        "--strategy",
        action="append",
        choices=list(STRATEGIES),
        help="only time this strategy; can be repeated (default: all of them)",
    )
    bench.add_argument(
        "-m",
        "--max-load",
        type=_number,
        default=DEFAULT_MAX_LOAD,
        help=f"grow the tables once this share of slots is taken (default {DEFAULT_MAX_LOAD})",
    )
    bench.add_argument(
        "--hasher",
        choices=list(HASHERS),
        default="builtin",
        help="hash function (default builtin)",
    )
    bench.add_argument("-r", "--repeat", type=_positive_int, default=3, help="keep the best of this many runs (default 3)")
    bench.add_argument("--no-dict", action="store_true", help="leave the built-in dict out")
    _add_output(bench)
    return parser


def _read_lines(path: str, stdin: TextIO) -> list[str]:
    if path == "-":
        return stdin.read().splitlines()
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError as error:
        raise UsageError(f"cannot read {path}: {error.strerror or error}") from None


def _source_keys(args: argparse.Namespace, stdin: TextIO) -> list[Any]:
    if args.file:
        keys = parse_keys(_read_lines(args.file, stdin), as_int=args.as_int)
        if not keys:
            raise UsageError(f"no keys found in {args.file}")
        return keys
    return generate_keys(args.kind, args.count, args.seed)


def _source_label(args: argparse.Namespace, keys: Sequence[Any]) -> str:
    if args.file:
        return f"{plural(len(keys), 'key')} from {'standard input' if args.file == '-' else args.file}"
    return f"{plural(len(keys), 'key')} ({args.kind})"


def _command_show(args: argparse.Namespace, out: Console, err: Console, stdin: TextIO) -> int:
    texts = list(args.keys)
    keys = parse_keys(texts, as_int=args.as_int, source="key")
    if args.file:
        for key in parse_keys(_read_lines(args.file, stdin), as_int=args.as_int):
            if key not in keys:
                keys.append(key)
    if not keys:
        raise UsageError("give at least one key, either as arguments or with --file")
    table = HashMap(capacity=args.capacity, max_load=args.max_load, strategy=args.strategy, hasher=args.hasher)
    for key in keys:
        table[key] = None
    for key in parse_keys(args.delete, as_int=args.as_int, source="--delete value"):
        if key in table:
            del table[key]
        else:
            err.print(Text(f"warning: {key!r} is not in the table", style="yellow"))
    stats = table.stats()
    out.print(layout_heading(stats, args.hasher))
    out.print(layout_table(table.layout(), hide_empty=args.hide_empty))
    if stats.size:
        out.print(layout_footer(stats))
    return 0


def _strategies(args: argparse.Namespace) -> list[str]:
    chosen = args.strategy or list(STRATEGIES)
    return list(dict.fromkeys(chosen))


def _command_compare(args: argparse.Namespace, out: Console, err: Console, stdin: TextIO) -> int:
    keys = _source_keys(args, stdin)
    doomed = random.Random(args.seed).sample(keys, round(len(keys) * args.remove)) if args.remove else []
    rows = []
    for strategy in _strategies(args):
        table = HashMap(capacity=args.capacity, max_load=args.max_load, strategy=strategy, hasher=args.hasher)
        for key in keys:
            table[key] = None
        for key in doomed:
            del table[key]
        rows.append(table.stats())
    if args.output == "json":
        payload = {
            "keys": len(keys),
            "removed": len(doomed),
            "max_load": args.max_load,
            "hasher": args.hasher,
            "results": [row.as_dict() for row in rows],
        }
        out.print_json(json.dumps(payload))
        return 0
    heading = f"{_source_label(args, keys)} · max load {args.max_load:g} · hasher {args.hasher}"
    if doomed:
        heading += f" · then removed {len(doomed)}"
    out.print(Text(heading, style="bold"))
    out.print(compare_table(rows))
    out.print(Text("steps = slots or chain entries looked at; lower is better", style="dim"))
    return 0


def _command_spread(args: argparse.Namespace, out: Console, err: Console, stdin: TextIO) -> int:
    keys = _source_keys(args, stdin)
    buckets = args.buckets or max(len(keys), 1)
    spread = measure_spread(keys, buckets, args.hasher)
    if args.output == "json":
        out.print_json(json.dumps(spread.as_dict()))
        return 0
    out.print(Text(f"{_source_label(args, keys)} into {plural(buckets, 'bucket')} · hasher {args.hasher}", style="bold"))
    out.print(spread_table(spread))
    out.print(spread_summary(spread))
    return 0


def _command_bench(args: argparse.Namespace, out: Console, err: Console, stdin: TextIO) -> int:
    keys = _source_keys(args, stdin)
    if not keys:
        raise UsageError("nothing to time with zero keys")
    timings = run_benchmark(
        keys,
        _strategies(args),
        repeat=args.repeat,
        max_load=args.max_load,
        hasher=args.hasher,
        include_dict=not args.no_dict,
    )
    if args.output == "json":
        payload = {"keys": len(keys), "repeat": args.repeat, "hasher": args.hasher, "results": [t.as_dict() for t in timings]}
        out.print_json(json.dumps(payload))
        return 0
    out.print(Text(f"{_source_label(args, keys)} · best of {args.repeat} · time per key", style="bold"))
    out.print(bench_table(timings))
    return 0


COMMANDS = {
    "show": _command_show,
    "compare": _command_compare,
    "spread": _command_spread,
    "bench": _command_bench,
}


def main(
    argv: Sequence[str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    stdin: TextIO | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    out = Console(file=stdout, highlight=False)
    err = Console(file=stderr or sys.stderr, highlight=False)
    try:
        return COMMANDS[args.command](args, out, err, stdin or sys.stdin)
    except (UsageError, ValueError) as error:
        err.print(Text(f"cubby: error: {error}", style="red"))
        return 2


def run() -> None:
    sys.exit(main())
