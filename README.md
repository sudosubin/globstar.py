# globstar.py

Python bindings for [globstar](https://github.com/shulaoda/globstar),
a compiled, segment-based glob matcher.

[globstar](https://github.com/shulaoda/globstar) is one glob dialect with the
same answer in Rust and JavaScript. This package wraps its Rust crates, so
Python gets the same dialect: a matcher and a file walker.

- **Fast**: about 20 ns per `is_match` call, and a few ns per path in batches.
- **Linear time**: no pattern backtracks, and a union of many patterns
  compiles into one matcher.
- **Pruning walker**: `glob()` skips folders no pattern can match.
- **Conformant**: tested against upstream's full test corpus.

```python
from globstar import Glob, glob

g = Glob(["src/**/*.{rs,py}", "docs/**/*.md"])
g.is_match("src/core/lib.rs")          # True
g.filter(["a.rs", "src/a.rs"])         # ['src/a.rs']

glob("**/*.py", cwd="repo", ignore=["**/node_modules/**"])
```

## Install

```sh
pip install globstar
```

Wheels cover CPython 3.11 to 3.15 (with free-threaded 3.14t and 3.15t), PyPy
and GraalPy, on Linux (manylinux and musllinux), macOS and Windows. An `abi3`
wheel covers newer CPython releases.

## API

### `Glob(patterns, *, dot=True, case_insensitive=False)`

`patterns` is one pattern, or several that match when any of them does.
Paths are relative and use `/`. A `Glob` is immutable, picklable and safe to
share between threads.

- `is_match(path)` tells whether `path` matches.
- `match_dir(path)` returns a `DirMatch`: whether the folder matches and
  whether paths below it may.
- `static_prefixes()` returns the folders every match starts in.
- `filter(paths)` returns the matching paths.
- `count(paths)` returns how many paths match.
- `count_bytes(data, *, sep=b"\0", threads=None)` and `mask_bytes(...)` match
  the records of a bytes buffer, on several threads.

### `glob(patterns, *, cwd=None, dot=False, ...)`

Returns the files under `cwd` that match `patterns`. Patterns that start with
`!`, and `ignore`, leave files out. The other options are `case_insensitive`,
`follow_symlinks`, `absolute` and `ignore`. Errors raise `WalkError`.

### Helpers

- `escape(text)` returns a pattern that matches only `text`.
- `split_prefix(pattern)` splits off the literal folders, like `src/` from
  `src/**/*.rs`.
- `GlobError` is the `ValueError` for a bad pattern. Its `kind` and fields
  follow the JS error.

## Going fast

A call into the extension costs more than matching a path, so batch calls
pay off:

```python
m = g.is_match
hits = [p for p in paths if m(p)]       # ~20 ns per path
hits = g.filter(paths)                  # ~6 ns per path

out = subprocess.run(["git", "ls-files", "-z"], capture_output=True).stdout
n = g.count_bytes(out)                  # ~1.5 ns per path on 12 cores
```

Times are from [`scripts/bench.py`](scripts/bench.py) on an Apple M4 Pro.

## Development

You need Rust and [uv](https://docs.astral.sh/uv/).

```sh
uv run pytest                                  # build and test
uv run --only-group dev tox p                  # every interpreter, and stubtest
uv run --only-group dev cibuildwheel --only cp314-manylinux_x86_64
```

`tests/fixtures` comes from upstream. Update it together with the crate
versions in `Cargo.toml`.

## License

MIT. The fixtures under `tests/fixtures` are © shulaoda, also MIT.
