"""Upstream's conformance and ecosystem corpora, run like its `corpus.mjs`."""

import json
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from _pytest.mark import ParameterSet

from globstar import Glob, GlobError

FIXTURES = Path(__file__).parent / "fixtures"
WINDOWS = sys.platform == "win32"
OTHER_PLATFORM = "corpus-unix.txt" if WINDOWS else "corpus-windows.txt"
DIR_FILES = {"corpus-dir.txt", "corpus-multi-dir.txt"}
MULTI_FILES = {"corpus-multi.txt", "corpus-multi-dir.txt"}
DIR_ANSWERS = {
    "pruned": "Pruned",
    "descend": "Descend",
    "match": "Match",
    "descend-match": "DescendAndMatch",
    "descend-all": "DescendAll",
    "descend-all-match": "DescendAllAndMatch",
}
MATCH_ANSWERS = {"match": True, "no-match": False}


def _files() -> list[Path]:
    files = [
        p
        for p in sorted((FIXTURES / "corpus").glob("*.txt"))
        if p.name != OTHER_PLATFORM
    ]
    if not WINDOWS:
        files += sorted((FIXTURES / "ecosystem").glob("*/*.txt"))
    return files


def _decode(s: str) -> str:
    return s.replace("⇥", "\t").replace("⏎", "\n")


Row = tuple[str, str | list[str], str, str | bool, dict[str, bool], bool]


def _rows(path: Path) -> Iterator[Row]:
    is_dir = path.name in DIR_FILES
    answers = DIR_ANSWERS if is_dir else MATCH_ANSWERS
    name = path.relative_to(FIXTURES).as_posix()
    text = path.read_text(encoding="utf-8")
    for ln, raw in enumerate(text.split("\n"), 1):
        line = raw.removesuffix("\r")
        at = f"{name}:{ln}"
        if line.startswith("#"):
            assert "\t" not in line, f"{at}: a comment holds no tab"
            continue
        if not line:
            continue
        cols = line.split("\t")
        assert len(cols) >= 3, f"{at}: a row needs PATTERN, PATH and EXPECTED"
        flags = {"dot": not is_dir, "case_insensitive": False}
        if len(cols) > 3:
            for kv in cols[3].split(","):
                k, _, v = kv.partition("=")
                assert k in flags, f"{at}: unknown flag {kv!r}"
                assert v in ("true", "false"), f"{at}: bad flag value {kv!r}"
                flags[k] = v == "true"
        expected: str | bool = cols[2]
        if not cols[2].startswith("err:"):
            assert cols[2] in answers, f"{at}: unknown expected {cols[2]!r}"
            expected = answers[cols[2]]
        pattern = (
            [str(p) for p in json.loads(cols[0])]
            if path.name in MULTI_FILES
            else _decode(cols[0])
        )
        yield at, pattern, _decode(cols[1]), expected, flags, is_dir


def _answer(
    pattern: str | list[str],
    path: str,
    expected: str | bool,
    flags: dict[str, bool],
    is_dir: bool,
) -> str | bool:
    try:
        glob = Glob(pattern, **flags)
        return glob.match_dir(path).value if is_dir else glob.is_match(path)
    except GlobError as e:
        got = f"err:{e.kind}"
        if isinstance(expected, str) and "@" in expected:
            # The corpus counts UTF-8 bytes; `at` counts code points.
            text = (
                pattern[e.index or 0] if isinstance(pattern, list) else pattern
            )
            got += f"@{len(text[: e.at].encode())}"
        return got


FILES = {p.relative_to(FIXTURES).as_posix(): p for p in _files()}


def test_corpus_is_loaded() -> None:
    assert "corpus/corpus.txt" in FILES
    assert ("corpus/corpus-windows.txt" in FILES) == WINDOWS
    assert ("ecosystem/js/minimatch.txt" in FILES) == (not WINDOWS)


# One test per file: a test per row costs far more than the rows themselves.
@pytest.mark.parametrize("name", FILES)
def test_corpus(name: str) -> None:
    rows = list(_rows(FILES[name]))
    assert rows
    failures = []
    for at, pattern, path, expected, flags, is_dir in rows:
        got = _answer(pattern, path, expected, flags, is_dir)
        if got != expected:
            failures.append(f"{at}: got {got!r}, expected {expected!r}")
    assert not failures, "\n".join(failures)


def _prefix_cases() -> Iterator[ParameterSet]:
    text = (FIXTURES / "static-prefixes.tsv").read_text(encoding="utf-8")
    for ln, line in enumerate(text.splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        arrow = cols.index("=>")
        yield pytest.param(
            cols[:arrow], cols[arrow + 1 :], id=f"static-prefixes:{ln}"
        )


@pytest.mark.parametrize(("patterns", "expected"), list(_prefix_cases()))
def test_static_prefixes(patterns: list[str], expected: list[str]) -> None:
    glob = Glob(patterns[0] if len(patterns) == 1 else patterns)
    assert glob.static_prefixes() == expected
