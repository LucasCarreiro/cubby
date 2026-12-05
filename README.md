# cubby

[![tests](https://github.com/LucasCarreiro/cubby/actions/workflows/tests.yml/badge.svg)](https://github.com/LucasCarreiro/cubby/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A hash map written from scratch in pure Python, with three collision strategies you can swap with one argument, and a command-line tool that lets you look inside it. `cubby.HashMap` behaves like a `dict` (insertion order, views, `|`, `popitem`, pickling and the rest), but it also tells you where every key landed, how many steps a lookup needs and what happens to the table when you insert and remove things.

Same ten keys, same sixteen slots, two strategies. With linear probing `kiwi` finds its home slot 14 taken and walks three steps, wrapping around to slot 0. With Robin Hood hashing it takes slot 15 from `banana`, which was sitting at home and can afford one step:

```text
$ cubby show apple banana cherry date elderberry fig grape kiwi lemon mango -c 16 -s linear
linear · 10 keys in 16 slots · load 0.62 · hasher stable
Slot  Key         Home  Steps
   0  kiwi          14      3
   1  ·
   2  ·
   3  cherry         3      1
   4  ·
   5  ·
   6  apple          6      1
   7  date           6      2
   8  fig            8      1
   9  grape          9      1
  10  lemon          9      2
  11  ·
  12  mango         12      1
  13  ·
  14  elderberry    14      1
  15  banana        15      1
hit: 1.40 steps on average, worst 3 · miss: 2.44, worst 6

$ cubby show apple banana cherry date elderberry fig grape kiwi lemon mango -c 16 -s robinhood --hide-empty
robinhood · 10 keys in 16 slots · load 0.62 · hasher stable
Slot  Key         Home  Steps
   0  banana        15      2
   3  cherry         3      1
   6  apple          6      1
   7  date           6      2
   8  fig            8      1
   9  grape          9      1
  10  lemon          9      2
  12  mango         12      1
  14  elderberry    14      1
  15  kiwi          14      2
hit: 1.40 steps on average, worst 2 · miss: 1.88, worst 3
```

## Features

- **Three collision strategies** behind the same `HashMap` class:
  - `chaining`: every slot keeps a small list of the entries that hash to it
  - `linear`: open addressing with linear probing; removals leave tombstones, and tombstones right before an empty slot are cleared on the spot
  - `robinhood` (default): linear probing where an entry that has travelled far takes the slot of one that is closer to home; removals shift the rest of the run back, so there are no tombstones at all and misses stop early
- **Full `dict` behaviour:** insertion order, `keys()`/`values()`/`items()` views with set operations, `reversed()`, `get`, `pop`, `popitem` (newest first), `setdefault`, `update` with keyword arguments, `fromkeys`, `|`, `|=`, equality with any mapping, `copy`, `copy.deepcopy`, `pickle`, `__missing__` in subclasses, and a `RuntimeError` when the map changes size while you iterate over it
- **Order without a second list:** entries live in a compact array in insertion order and the slots only hold positions in it, so removing a key is O(1) and the order survives every resize
- **Grows and shrinks:** the table doubles once the share of taken slots passes `max_load`, halves again when it falls to a quarter of it (never below the starting capacity), and compacts the entry array when too many removed entries pile up; `reserve(n)` and `compact()` let you size it by hand
- **Pluggable hash functions:** Python's own `hash()` by default, a reproducible 64-bit FNV-1a hash (`"stable"`) that gives the same layout in every run whatever `PYTHONHASHSEED` says, two deliberately weak ones (`"length"` and `"first"`) to see what bad hashing does, or any function of your own
- **Introspection:** `stats()` reports load, tombstones, rebuilds, average and worst steps for hits and misses, a histogram of probe lengths and the longest run; `layout()` returns every slot with its keys, their home slot and their distance from it
- **A command-line tool** with four commands: `show` draws the table, `compare` measures every strategy on the same keys, `spread` checks how evenly a hash function scatters keys against what a random function would do, and `bench` times everything against the built-in `dict`
- One dependency, [Rich](https://rich.readthedocs.io/), used only by the command-line tool

## Installation

Requires Python 3.10 or newer.

```bash
git clone https://github.com/LucasCarreiro/cubby.git
cd cubby
python -m venv .venv
source .venv/bin/activate
pip install .
```

On Windows, activate the environment with `.venv\Scripts\activate`. You can also run the tool as a module: `python -m cubby`.

## Using the map

```python
>>> from cubby import HashMap
>>> stock = HashMap({"apple": 12, "pear": 4}, strategy="linear")
>>> stock["fig"] = 30
>>> stock.pop("apple")
12
>>> stock |= {"plum": 7}
>>> stock
HashMap({'pear': 4, 'fig': 30, 'plum': 7}, strategy='linear')
>>> list(reversed(stock))
['plum', 'fig', 'pear']
>>> stock == {"plum": 7, "fig": 30, "pear": 4}
True
>>> stock["kiwi"]
Traceback (most recent call last):
  ...
KeyError: 'kiwi'
```

### Options

| Option | Default | Meaning |
| --- | --- | --- |
| `capacity` | `8` | Starting number of slots, and the size the table never shrinks below |
| `max_load` | `0.75` | Grow once this share of slots is taken; must be below 1 for `linear` and `robinhood` (tombstones count as taken), and can go up to 8 for `chaining` |
| `strategy` | `"robinhood"` | `"chaining"`, `"linear"` or `"robinhood"` |
| `hasher` | `None` (`hash`) | `"builtin"`, `"stable"`, `"length"`, `"first"` or any function that takes a key and returns an `int` |

Keys must be hashable, exactly like `dict` keys. Keys that compare equal are the same key, so `1`, `1.0` and `True` share one entry, and the key object stored first is the one that stays.

### Looking inside

```python
>>> table = HashMap(hasher="stable")
>>> for number in range(1000):
...     table[f"key-{number}"] = number
>>> stats = table.stats()
>>> stats.capacity, round(stats.load_factor, 2), stats.rebuilds
(2048, 0.49, 8)
>>> round(stats.mean_hit, 2), stats.max_hit, stats.hit_histogram
(1.12, 3, {1: 881, 2: 118, 3: 1})
>>> for _ in range(900):
...     _ = table.popitem()
>>> len(table), table.capacity
(100, 512)
```

A hash function that sends everything to the same place turns any table into a list:

```python
>>> crowded = HashMap(strategy="chaining", hasher=lambda key: 0)
>>> crowded.update(a=1, b=2, c=3)
>>> crowded.stats().hit_histogram
{1: 1, 2: 1, 3: 1}
>>> crowded.layout()[0]
Slot(index=0, state='used', entries=(Placement(key='a', value=1, home=0, steps=1), Placement(key='b', value=2, home=0, steps=2), Placement(key='c', value=3, home=0, steps=3)))
```

`stats().as_dict()` gives the same numbers ready for `json.dumps`.

## Command line

```text
cubby show KEY ...       draw the slots of a table filled with your keys
cubby compare            fill every strategy with the same keys and compare lookup costs
cubby spread             check how evenly a hash function scatters keys over buckets
cubby bench              time inserts, lookups and deletes against the built-in dict
cubby --version
```

Every command supports `--help`. `show`, `compare` and `spread` use the `stable` hasher by default so their output is the same every time you run them; `bench` uses Python's `hash()`.

### `show`

Inserts the keys in order and draws every slot: the key sitting there, its home slot and how many steps a lookup needs to reach it. Keys that had to move away from home are highlighted.

| Option | Effect |
| --- | --- |
| `-s, --strategy` | `chaining`, `linear` or `robinhood` (default) |
| `-c, --capacity N` | Starting number of slots (default 8) |
| `-m, --max-load SHARE` | Grow once this share of slots is taken (default 0.75) |
| `--hasher NAME` | `builtin`, `stable` (default), `length` or `first` |
| `-d, --delete KEY` | Remove this key after inserting all of them; can be repeated |
| `-f, --file FILE` | Also read keys from a file, one per line (`-` for standard input) |
| `--int` | Treat every key as an integer |
| `--hide-empty` | Leave empty slots out |

Removing `date` from the tables above shows the difference between the two open addressing strategies. Linear probing leaves a tombstone so that lookups for keys further down the run keep walking; Robin Hood shifts the run back instead (here nothing needed to move, because `fig` sits at home):

```text
$ cubby show apple banana cherry date elderberry fig grape kiwi lemon mango -c 16 -s linear -d date --hide-empty
linear · 9 keys in 16 slots · load 0.62 · hasher stable
Slot  Key          Home  Steps
   0  kiwi           14      3
   3  cherry          3      1
   6  apple           6      1
   7  ✗ tombstone
   8  fig             8      1
   9  grape           9      1
  10  lemon           9      2
  12  mango          12      1
  14  elderberry     14      1
  15  banana         15      1
hit: 1.33 steps on average, worst 3 · miss: 2.44, worst 6 · 1 tombstone
```

With `chaining`, colliding keys share a slot:

```text
$ cubby show apple banana cherry date elderberry fig grape kiwi lemon mango -c 16 -s chaining --hide-empty
chaining · 10 keys in 16 slots · load 0.62 · hasher stable
Slot  Key                Home  Steps
   3  cherry                3      1
   6  apple → date          6   1, 2
   8  fig                   8      1
   9  grape → lemon         9   1, 2
  12  mango                12      1
  14  elderberry → kiwi    14   1, 2
  15  banana               15      1
hit: 1.30 steps on average, worst 2 · miss: 1.62, worst 3
```

### `compare`

Fills a table of each strategy with the same keys, optionally removes a share of them, and compares how many steps lookups need. A step is one slot (open addressing) or one chain entry (chaining) looked at; a miss also counts the step that proves the key is absent.

```text
$ cubby compare -n 7000 -m 0.9
7000 keys (text) · max load 0.9 · hasher stable
Strategy   Slots  Load  Tombs  Rebuilds  Hit avg/max  Miss avg/max  Max run
chaining    8192  0.85      0        10     1.44 / 5      1.85 / 6        5
linear      8192  0.85      0        10    2.80 / 58    12.81 / 83       82
robinhood   8192  0.85      0        10    2.80 / 13     3.39 / 14       82
steps = slots or chain entries looked at; lower is better
```

At 85% load linear and Robin Hood have exactly the same clusters (the same longest run of taken slots) and the same average hit cost, but Robin Hood spreads the cost evenly: its worst hit is 13 steps instead of 58, and a miss can stop as soon as it passes an entry that is closer to home. After removing 30% of the keys, linear probing is still paying for the tombstones:

```text
$ cubby compare -n 7000 -m 0.9 --remove 0.3
7000 keys (text) · max load 0.9 · hasher stable · then removed 2100
Strategy   Slots  Load  Tombs  Rebuilds  Hit avg/max  Miss avg/max  Max run
chaining    8192  0.60      0        10     1.31 / 5      1.60 / 6        5
linear      8192  0.82   1790        10    2.80 / 52    12.45 / 83       82
robinhood   8192  0.60      0        10     1.59 / 7      1.95 / 8       21
steps = slots or chain entries looked at; lower is better
```

| Option | Effect |
| --- | --- |
| `-n, --count N` | How many keys to generate (default 1000) |
| `-k, --kind KIND` | `text` (`key-0`, `key-1`, ...), `int` (0, 1, 2, ...), `random` (random integers) or `words` (random lowercase words) |
| `--seed N` | Seed for random keys and for picking the keys to remove (default 0) |
| `-f, --file FILE` | Read the keys from a file instead (`-` for standard input); `--int` reads them as integers |
| `-s, --strategy NAME` | Only compare this strategy; can be repeated |
| `--remove SHARE` | After filling, remove this share of the keys (0 to 1) |
| `-c`, `-m`, `--hasher` | Same as for `show` |
| `-o, --output` | `table` (default) or `json` |

### `spread`

Drops every key into one of a number of buckets using the hash function and compares the bucket sizes with what a perfectly random function would give (the *Random* column, a Poisson distribution). The *dispersion* is the variance of the bucket sizes divided by their mean: about 1 for a random function, 0 for a perfectly even one, and large when keys clump together.

```text
$ cubby spread -k words -n 2000
2000 keys (words) into 2000 buckets · hasher stable
Keys in bucket  Buckets  Random
             0      736   735.8  ██████████████████████████████
             1      730   735.8  █████████████████████████████▌
             2      372   367.9  ███████████████
             3      129   122.6  █████
             4       26    30.7  █
             5        7     6.1
             6        0     1.0
empty buckets 36.8% (random: 36.8%) · fullest bucket holds 5 keys
dispersion 0.98 (a random function gives about 1.00; higher means clumps)
```

Hashing the same words by their first letter fills only 26 buckets; the table gets long, and its last lines read:

```text
$ cubby spread -k words -n 2000 --hasher first
...
empty buckets 98.7% (random: 36.8%) · fullest bucket holds 95 keys
dispersion 76.69 (a random function gives about 1.00; higher means clumps)
```

`spread` takes the same key options as `compare`, plus `-b, --buckets N` (default: one bucket per key), `--hasher` and `-o json`.

### `bench`

Times inserts, successful lookups, failed lookups and deletes, per key, for every strategy and for the built-in `dict`, keeping the best of a few runs. The numbers below come from one machine; yours will differ, so compare the rows with each other.

```text
$ cubby bench
10000 keys (text) · best of 3 · time per key
Map         Insert     Hit    Miss   Delete  vs dict
dict         46 ns   29 ns   60 ns    32 ns     ×1.0
chaining    979 ns  305 ns  367 ns  1.04 µs    ×16.2
linear     1.23 µs  428 ns  761 ns   875 ns    ×19.8
robinhood  1.20 µs  464 ns  479 ns   999 ns    ×18.9
```

Sequential integers show the classic weakness of linear probing. Python hashes small integers to themselves, so keys 0 to 9999 fill slots 0 to 9999 as one long run, and every failed lookup that lands inside it has to walk to its end. Robin Hood stops after one step, because every entry in the run sits at home:

```text
$ cubby bench -k int
10000 keys (int) · best of 3 · time per key
Map        Insert     Hit      Miss  Delete  vs dict
dict        16 ns   12 ns     13 ns   16 ns     ×1.0
chaining   638 ns  171 ns    144 ns  814 ns    ×30.9
linear     673 ns  262 ns  53.03 µs  753 ns   ×957.8
robinhood  630 ns  224 ns    204 ns  757 ns    ×31.8
```

Options: `-n`, `-k`, `--seed`, `-f`, `--int`, `-s`, `-m` and `--hasher` as above, `-r, --repeat N` (default 3), `--no-dict` and `-o json`.

## How it works

- **Two arrays.** Entries are stored as `(hash, key, value)` tuples in a list in insertion order. The slot table (the *index*) only stores positions in that list. Iteration walks the list, so the order never depends on the slots, and a resize only rebuilds the index from the stored hashes without calling the hash function again.
- **Removing.** The entry becomes a hole in the list and the index forgets its position. Holes at the end are trimmed right away, which keeps `popitem` fast; once there are more than 16 holes and more holes than live entries, the list is compacted.
- **Growing and shrinking.** Before an insert, if `taken slots + 1` would pass `capacity × max_load`, the table is rebuilt. It doubles when live entries are more than half of what the limit allows; otherwise (in linear probing, when tombstones are the problem) it is rebuilt at the same size, which clears them. After a removal, once live entries fall to a quarter of the limit, it halves until the load is back to at most half the limit.
- **Linear probing.** A lookup walks from the home slot until it finds the key or an empty slot, stepping over tombstones. An insert takes the first empty slot or tombstone. A removal leaves a tombstone, unless the next slot is empty, in which case the slot and any tombstones right before it become empty again.
- **Robin Hood.** Each slot also remembers how far its entry is from home. An insert that has travelled further than the entry it meets swaps with it and carries the other one on. A lookup can stop as soon as it meets an entry that is closer to home than it has travelled. A removal pulls the following entries one slot back until it reaches an empty slot or an entry at home.
- **Stable hashing.** `stable_hash` uses 64-bit FNV-1a for text (as UTF-8) and bytes, Python's own numeric hash for numbers (which never changes between runs and keeps `1 == 1.0` consistent), a mix of the item hashes for tuples (order matters) and frozensets (order does not), and falls back to `hash()` for anything else.

## Project structure

```text
cubby/
├── pyproject.toml
├── src/cubby/
│   ├── __init__.py      public names and version
│   ├── __main__.py      python -m cubby
│   ├── hashmap.py       HashMap and its views
│   ├── engines.py       chaining, linear probing and Robin Hood slot tables
│   ├── hashing.py       stable, length and first hashers, FNV-1a
│   ├── stats.py         TableStats, Slot and Placement
│   ├── keys.py          key generators and key file parsing
│   ├── spread.py        bucket distribution and Poisson expectations
│   ├── bench.py         timing harness
│   ├── render.py        Rich tables
│   └── cli.py           argparse commands
└── tests/
    ├── conftest.py          fixtures and the structural invariant checker
    ├── test_hashmap.py      mapping behaviour for every strategy
    ├── test_engines.py      slot tables, probing, tombstones, back-shifting
    ├── test_resizing.py     growth, shrinking, compaction, reserve
    ├── test_against_dict.py thousands of random operations checked against dict
    ├── test_hashing.py      hash functions, including runs with different seeds
    ├── test_stats.py        statistics and layouts
    ├── test_tools.py        key generators, spread, bench and formatting
    └── test_cli.py          every command and its errors
```

## Running the tests

```bash
pip install -e ".[dev]"
pytest
```

The suite has 400 tests. Besides the usual cases, it replays seeded random sequences of inserts, updates, removals, `popitem`, `setdefault`, `clear` and `compact` against a plain `dict` for every strategy, several load limits and several hash functions (including ones that send most keys to the same slot), and checks the internal invariants of each table along the way.

## License

[MIT](LICENSE)
