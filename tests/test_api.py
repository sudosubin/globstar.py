import pickle

import pytest

import globstar
from globstar import (
    MAX_BRACE_NESTING,
    MAX_PATTERN_LEN,
    Glob,
    GlobError,
)


def test_single_and_union() -> None:
    g = Glob("src/**/*.rs")
    assert g.is_match("src/a/b.rs")
    assert not g.is_match("lib/a.rs")
    u = Glob(["*.md", "docs/**"])
    assert u.is_match("README.md")
    assert u.is_match("docs/a/b.txt")
    assert not u.is_match("src/a.rs")


def test_union_accepts_any_iterable() -> None:
    assert Glob(p for p in ["*.md", "*.txt"]).is_match("a.txt")
    assert Glob(["*.md"]).patterns == ("*.md",)


def test_options_are_keyword_only() -> None:
    assert Glob("*").is_match(".hidden")
    assert not Glob("*", dot=False).is_match(".hidden")
    assert Glob("*.MD", case_insensitive=True).is_match("readme.md")
    assert Glob("café", case_insensitive=True).is_match("CAFÉ")
    with pytest.raises(TypeError):
        Glob("*", False)  # ty: ignore[too-many-positional-arguments]


def test_attributes_and_repr() -> None:
    assert Glob("*.rs").patterns == "*.rs"
    g = Glob(["a", "b'c"], dot=False, case_insensitive=True)
    assert g.patterns == ("a", "b'c")
    assert (g.dot, g.case_insensitive) == (False, True)
    assert repr(g) == """Glob(('a', "b'c"), dot=False, case_insensitive=True)"""
    assert repr(Glob("*.rs")) == "Glob('*.rs')"


@pytest.mark.parametrize(
    ("pattern", "kind", "fields"),
    [
        ("", "Empty", {}),
        ("[abc", "UnterminatedClass", {"at": 0}),
        ("é{a,b", "UnterminatedBrace", {"at": 1}),
        ("a\\", "TrailingBackslash", {}),
        ("a\\/b", "EscapedSeparator", {"at": 1}),
        (
            "ü[z-a]",
            "InvalidRange",
            {"at": 2, "low": ord("z"), "high": ord("a")},
        ),
        (
            "a" * (MAX_PATTERN_LEN + 1),
            "TooLong",
            {"len": MAX_PATTERN_LEN + 1, "max": MAX_PATTERN_LEN},
        ),
        (
            "{" * (MAX_BRACE_NESTING + 1) + "}" * (MAX_BRACE_NESTING + 1),
            "BraceNestingTooDeep",
            {"max": 32},
        ),
    ],
)
def test_errors(pattern: str, kind: str, fields: dict[str, int]) -> None:
    with pytest.raises(GlobError) as info:
        Glob(pattern)
    e = info.value
    assert isinstance(e, ValueError)
    assert e.kind == kind
    for name in ["at", "len", "max", "low", "high", "index", "pattern"]:
        assert getattr(e, name) == fields.get(name), name
    if e.at is not None:
        assert f"at position {e.at}" in str(e)
    assert pickle.loads(pickle.dumps(e)).kind == kind


def test_union_errors() -> None:
    with pytest.raises(GlobError) as info:
        Glob([])
    assert info.value.kind == "EmptyPatternSet"
    with pytest.raises(GlobError) as info:
        Glob(["*.rs", "!target/**"])
    e = info.value
    assert (e.kind, e.index, e.pattern) == ("NegatedInUnion", 1, "!target/**")
    assert str(e) == (
        "negated pattern '!target/**' at index 1 is not allowed in a list: "
        "drop the `!` and keep the excludes in a list of their own"
    )
    with pytest.raises(GlobError) as info:
        Glob(["*.rs", "ü{a"])
    e = info.value
    assert (e.kind, e.index, e.at) == ("UnterminatedBrace", 1, 1)
    assert str(e) == "pattern 1: unterminated brace expansion at position 1"


def test_type_errors() -> None:
    with pytest.raises(TypeError):
        Glob(b"*.rs")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError):
        Glob("*").is_match(b"a")  # ty: ignore[invalid-argument-type]


def test_public_names() -> None:
    assert set(globstar.__all__) == {
        "MAX_BRACE_NESTING",
        "MAX_PATTERN_LEN",
        "Glob",
        "GlobError",
    }
    assert (MAX_PATTERN_LEN, MAX_BRACE_NESTING) == (65536, 32)
