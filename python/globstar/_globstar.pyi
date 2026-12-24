import os
from collections.abc import Iterable
from typing import Final, Literal, TypeVar, final

from typing_extensions import Buffer

from globstar import DirMatch

_S = TypeVar("_S", bound=str)

__all__ = [
    "MAX_BRACE_NESTING",
    "MAX_PATTERN_LEN",
    "Glob",
    "GlobError",
    "WalkError",
    "_rebuild",
    "escape",
    "glob",
    "split_prefix",
]

MAX_PATTERN_LEN: Final[int]
"""The longest pattern accepted, in UTF-8 bytes (`"TooLong"`)."""

MAX_BRACE_NESTING: Final[int]
"""How deep braces may nest (`"BraceNestingTooDeep"`)."""

class GlobError(ValueError):
    """A pattern that does not compile. Unused fields are `None`."""

    kind: Literal[
        "Empty",
        "TooLong",
        "UnterminatedClass",
        "UnterminatedBrace",
        "TrailingBackslash",
        "EscapedSeparator",
        "BraceNestingTooDeep",
        "InvalidRange",
        "EmptyPatternSet",
        "NegatedInUnion",
    ]
    at: int | None
    """Where the offending construct starts, as a `str` index."""
    len: int | None
    """The pattern's length in UTF-8 bytes, for `"TooLong"`."""
    max: int | None
    """The limit passed, for `"TooLong"` and `"BraceNestingTooDeep"`."""
    low: int | None
    """The range's start as a code point, for `"InvalidRange"`."""
    high: int | None
    """The range's end as a code point, for `"InvalidRange"`."""
    index: int | None
    """The failing pattern's position in a list; `at` counts within it."""
    pattern: str | None
    """The negated member, for `"NegatedInUnion"`."""

class WalkError(Exception):
    """A walk that failed on an invalid pattern or an unreadable path."""

    kind: Literal["InvalidPattern", "Io"]
    pattern: str | None
    reason: str | None
    path: str | None

@final
class Glob:
    """A compiled glob, or a union that matches when any member does."""

    def __new__(
        cls,
        patterns: str | Iterable[str],
        *,
        dot: bool = True,
        case_insensitive: bool = False,
    ) -> Glob: ...
    @property
    def patterns(self) -> str | tuple[str, ...]:
        """The pattern as given, or a tuple of the union's patterns."""
    @property
    def dot(self) -> bool: ...
    @property
    def case_insensitive(self) -> bool: ...
    def is_match(self, path: str) -> bool:
        """Return whether `path`, relative and with `/`, matches."""
    def match_dir(self, path: str) -> DirMatch:
        """How the glob relates to the folder `path` and the paths below it."""
    def static_prefixes(self) -> list[str]:
        """Return the literal folders every match starts in."""
    def filter(self, paths: Iterable[_S]) -> list[_S]:
        """Return the paths that match, in order, as the same objects."""
    def count(self, paths: Iterable[str]) -> int:
        """How many of the paths match."""
    def count_bytes(
        self,
        data: Buffer,
        *,
        sep: bytes = b"\0",
        threads: int | None = None,
    ) -> int:
        """How many `sep`-separated records of `data` match, without the GIL."""
    def mask_bytes(
        self,
        data: Buffer,
        *,
        sep: bytes = b"\0",
        threads: int | None = None,
    ) -> bytes:
        """One byte per record of `data`: 1 when it matches, else 0."""

def glob(
    patterns: str | Iterable[str],
    *,
    cwd: str | os.PathLike[str] | None = None,
    dot: bool = False,
    case_insensitive: bool = False,
    follow_symlinks: bool = True,
    absolute: bool = False,
    ignore: str | Iterable[str] | None = None,
) -> list[str]:
    """Return the files under `cwd` that match `patterns`.

    With `follow_symlinks=False`, a link that matches is returned as itself,
    and entered only when a pattern goes on below it, like `dist/**`.
    """

def escape(text: str) -> str:
    """Escape the glob syntax in `text`, so the pattern matches only `text`."""

def split_prefix(pattern: str) -> tuple[bool, str, str]: ...
def _rebuild(
    patterns: str | tuple[str, ...], dot: bool, case_insensitive: bool
) -> Glob: ...
