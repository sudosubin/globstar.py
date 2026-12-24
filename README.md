<h1 align="center">globstar.py</h1>

<div align="center">

[![MIT licensed](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)
[![PyPI version](https://img.shields.io/pypi/v/globstar?label=PyPI)](https://pypi.org/project/globstar/)
[![Python versions](https://img.shields.io/pypi/pyversions/globstar)](https://pypi.org/project/globstar/)
[![CI](https://github.com/sudosubin/globstar.py/actions/workflows/ci.yml/badge.svg)](https://github.com/sudosubin/globstar.py/actions/workflows/ci.yml)

</div>

<p align="center">
Python bindings for <a href="https://github.com/shulaoda/globstar">globstar</a>,
a compiled, segment-based glob matcher.
</p>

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

## Syntax

- `?` is one character that is not a separator.
- `*` is zero or more characters within one segment.
- `**` is zero or more whole segments when it stands alone, as in `a/**/b`.
  Next to other text it is a `*`.
- `[abc]`, `[a-z]` and `[!abc]` match one character from, or not from, a set.
- `{a,b}` is one of the branches, which may hold any syntax and be empty.
- `!` at the start negates the pattern.
- `\` makes the next character literal, on every platform.

Brace ranges, POSIX classes, extglob and gitignore rules are not supported.
See the [spec](https://globstar.void.app) for every edge case.

## Options

| Option             | Meaning                           | `Glob`  | `glob()` |
| ------------------ | --------------------------------- | ------- | -------- |
| `dot`              | Wildcards may take a leading `.`. | `True`  | `False`  |
| `case_insensitive` | Letters match in any case.        | `False` | `False`  |

A pattern is at most 64 KiB long, and its braces nest at most 32 deep.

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

With `follow_symlinks=False`, a link that matches is returned as itself. It is
entered only when a pattern goes on below it: `dist` returns a link named
`dist`, and `dist/**` enters it.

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

## Versioning

The version is that of the globstar crates it wraps, with the same
[promise](https://github.com/shulaoda/globstar#versioning): a minor version
may change a rule, and a patch version does not. Each upstream release is
followed by one here.

## Development

You need Rust and [uv](https://docs.astral.sh/uv/).

```sh
uv run pytest                                  # build and test
uv run --only-group dev tox p                  # every interpreter, and stubtest
uv run --only-group dev prek run --all-files   # formatters and linters
uv run --only-group dev cibuildwheel --only cp314-manylinux_x86_64
```

`tests/fixtures` comes from upstream. To release, update the crates and the
fixtures to the new upstream version, set the same `version` in `Cargo.toml`,
and merge into `main`. CI then publishes to PyPI and creates the GitHub
release.

## License

MIT. The fixtures under `tests/fixtures` are © shulaoda, also MIT.
