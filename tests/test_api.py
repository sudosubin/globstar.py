import copy
import pickle
import subprocess
import sys

import pytest

import globstar
from globstar import (
    MAX_BRACE_NESTING,
    MAX_PATTERN_LEN,
    DirMatch,
    Glob,
    GlobError,
    Split,
    escape,
    split_prefix,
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


@pytest.mark.parametrize("protocol", range(2, pickle.HIGHEST_PROTOCOL + 1))
def test_pickle_and_copy(protocol: int) -> None:
    for g in [
        Glob("src/**"),
        Glob(["*.md", "*.txt"], dot=False, case_insensitive=True),
    ]:
        for h in [
            pickle.loads(pickle.dumps(g, protocol)),
            copy.copy(g),
            copy.deepcopy(g),
        ]:
            assert (h.patterns, h.dot, h.case_insensitive) == (
                g.patterns,
                g.dot,
                g.case_insensitive,
            )
            assert h.is_match("README.md") == g.is_match("README.md")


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
    with pytest.raises(TypeError):
        Glob("*").count(["a", 1])  # ty: ignore[invalid-argument-type]


def test_match_dir() -> None:
    g = Glob("src/**/*.rs")
    assert g.match_dir("src") is DirMatch.DESCEND
    assert g.match_dir("lib") is DirMatch.PRUNED
    assert g.match_dir("lib").may_match_below() is False
    d = Glob("dist/**").match_dir("dist")
    assert d is DirMatch.DESCEND_ALL_AND_MATCH
    assert d.matches()
    assert d.may_match_below()
    assert d.matches_all_below()
    # A negation prunes where its body covers everything, except at the root.
    assert Glob("!dist/**").match_dir("dist") is DirMatch.PRUNED
    assert Glob("!dist/**", dot=False).match_dir("dist") is DirMatch.DESCEND
    assert Glob("!**").match_dir("") is DirMatch.DESCEND
    assert DirMatch("DescendAll") is DirMatch.DESCEND_ALL
    assert [m.value for m in DirMatch] == [
        "Match",
        "Pruned",
        "Descend",
        "DescendAndMatch",
        "DescendAll",
        "DescendAllAndMatch",
    ]


def test_batch() -> None:
    paths = ["a.rs", "b.py", "c/d.rs", "e.rs"]
    g = Glob("**/*.rs")
    hits = g.filter(paths)
    assert hits == ["a.rs", "c/d.rs", "e.rs"]
    assert hits[0] is paths[0]
    assert g.count(paths) == 3
    assert g.count(iter(paths)) == 3
    assert g.filter(tuple(paths)) == hits
    assert g.count([]) == 0


def test_escape_and_split_prefix() -> None:
    assert escape("a*b?[c]{d,e}") == "a\\*b\\?\\[c\\]\\{d\\,e\\}"
    assert escape("!x") == "\\!x"
    assert Glob(escape("we[ir]d*.txt")).is_match("we[ir]d*.txt")
    assert split_prefix("src/lib/**/*.rs") == Split(
        False, "src/lib/", "**/*.rs"
    )
    assert split_prefix("*.rs") == Split(False, "", "*.rs")
    assert split_prefix("src/a.rs") == Split(False, "src/a.rs", "")
    assert split_prefix("!dist/*.js") == Split(True, "dist/", "*.js")
    with pytest.raises(GlobError) as info:
        split_prefix("ab{")
    assert info.value.at == 2


def test_public_names() -> None:
    assert set(globstar.__all__) == {
        "MAX_BRACE_NESTING",
        "MAX_PATTERN_LEN",
        "DirMatch",
        "Glob",
        "GlobError",
        "Split",
        "WalkError",
        "escape",
        "glob",
        "split_prefix",
    }
    assert (MAX_PATTERN_LEN, MAX_BRACE_NESTING) == (65536, 32)


def test_import_stays_light() -> None:
    code = (
        "import sys; had = 'typing' in sys.modules; import globstar; "
        "assert had or 'typing' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
