import os
import sys
from pathlib import Path

import pytest

from globstar import Glob, GlobError, WalkError, glob


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for rel in [
        "src/main.rs",
        "src/lib/a.rs",
        "src/lib/b.py",
        "src/.hidden/c.rs",
        ".env",
        "docs/guide.md",
        "dist/out.rs",
        "dist/deep/x.rs",
        "README.md",
    ]:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rel)
    return tmp_path


def test_glob_basic(tree: Path) -> None:
    assert sorted(glob("**/*.rs", cwd=tree)) == [
        "dist/deep/x.rs",
        "dist/out.rs",
        "src/lib/a.rs",
        "src/main.rs",
    ]
    assert sorted(glob(["src/**/*.rs"], cwd=str(tree))) == [
        "src/lib/a.rs",
        "src/main.rs",
    ]
    with pytest.raises(TypeError):
        glob("*", tree)  # ty: ignore[too-many-positional-arguments]


def test_glob_options(tree: Path) -> None:
    assert "src/.hidden/c.rs" in glob("**/*.rs", cwd=tree, dot=True)
    assert sorted(glob("**/*.rs", cwd=tree, ignore=["dist/**"])) == [
        "src/lib/a.rs",
        "src/main.rs",
    ]
    assert sorted(glob("**/*.rs", cwd=tree, ignore="dist/**")) == [
        "src/lib/a.rs",
        "src/main.rs",
    ]
    assert sorted(glob(["**/*.rs", "!dist/**"], cwd=tree)) == [
        "src/lib/a.rs",
        "src/main.rs",
    ]
    # A wildcard reads the folder, so the name comes back as it is on disk.
    assert glob("readme.*", cwd=tree, case_insensitive=True) == ["README.md"]
    # A literal start is listed too, so any file system finds it.
    assert glob("DOCS/*.MD", cwd=tree, case_insensitive=True) == [
        "docs/guide.md"
    ]


@pytest.fixture
def links(tmp_path: Path) -> Path:
    (tmp_path / "real" / "sub").mkdir(parents=True)
    (tmp_path / "real" / "a.txt").touch()
    (tmp_path / "real" / "sub" / "b.txt").touch()
    try:
        (tmp_path / "link").symlink_to("real", target_is_directory=True)
        (tmp_path / "broken").symlink_to("nowhere")
    except OSError:
        pytest.skip("needs the right to make symlinks")
    return tmp_path


@pytest.mark.parametrize(
    ("patterns", "followed", "unfollowed"),
    [
        ("link", [], ["link"]),
        ("broken", [], ["broken"]),
        ("link/*", ["link/a.txt"], ["link/a.txt"]),
        (
            ["*", "link/*.txt"],
            ["link/a.txt"],
            ["broken", "link", "link/a.txt"],
        ),
        ("{*,link/*.txt}", ["link/a.txt"], ["broken", "link", "link/a.txt"]),
        (
            ["**/*.txt", "link"],
            ["link/a.txt", "link/sub/b.txt", "real/a.txt", "real/sub/b.txt"],
            ["link", "real/a.txt", "real/sub/b.txt"],
        ),
    ],
)
def test_glob_symlinks(
    links: Path,
    patterns: str | list[str],
    followed: list[str],
    unfollowed: list[str],
) -> None:
    assert sorted(glob(patterns, cwd=links)) == followed
    assert (
        sorted(glob(patterns, cwd=links, follow_symlinks=False)) == unfollowed
    )


def test_glob_absolute(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert glob("docs/*.md", cwd=tree, absolute=True) == [
        str(tree / "docs" / "guide.md")
    ]
    monkeypatch.chdir(tree)
    assert glob("docs/*.md", absolute=True) == [
        str(Path.cwd() / "docs" / "guide.md")
    ]


def test_glob_default_cwd(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tree / "docs")
    assert glob("*.md") == ["guide.md"]


def test_invalid_pattern(tree: Path) -> None:
    with pytest.raises(WalkError) as info:
        glob("é{a", cwd=tree)
    e = info.value
    assert (e.kind, e.pattern, e.path) == ("InvalidPattern", "é{a", None)
    assert isinstance(e.__cause__, GlobError)
    assert (e.__cause__.kind, e.__cause__.at) == ("UnterminatedBrace", 1)

    # The cause's offsets count in the pattern as the walker read it.
    with pytest.raises(WalkError) as info:
        glob("./ü/{a", cwd=tree)
    assert "read as" in (info.value.reason or "")
    assert isinstance(info.value.__cause__, GlobError)
    assert info.value.__cause__.at == 2

    # The pattern may itself contain "(read as '".
    with pytest.raises(WalkError) as info:
        glob("./é (read as 'y')/{", cwd=tree)
    assert isinstance(info.value.__cause__, GlobError)
    with pytest.raises(GlobError) as direct:
        Glob("é (read as 'y')/{")
    assert info.value.__cause__.at == direct.value.at == 16

    with pytest.raises(WalkError) as info:
        glob("../*", cwd=tree)
    assert info.value.kind == "InvalidPattern"
    assert info.value.__cause__ is None

    with pytest.raises(WalkError) as info:
        glob("*", cwd=tree, ignore="!x")
    assert info.value.kind == "InvalidPattern"


def test_io_error(tree: Path) -> None:
    missing = tree / "missing"
    with pytest.raises(WalkError) as info:
        glob("*", cwd=missing)
    e = info.value
    assert (e.kind, e.pattern, e.reason) == ("Io", None, None)
    assert e.path == str(missing)
    assert isinstance(e.__cause__, FileNotFoundError)
    assert e.__cause__.filename == str(missing)


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0,
    reason="needs POSIX permissions as non-root",
)
def test_unreadable_folder(tree: Path) -> None:
    locked = tree / "src" / "lib"
    locked.chmod(0)
    try:
        with pytest.raises(WalkError) as info:
            glob("src/**/*.rs", cwd=tree)
        assert info.value.kind == "Io"
        assert info.value.path == str(locked)
        assert isinstance(info.value.__cause__, PermissionError)
    finally:
        locked.chmod(0o755)
