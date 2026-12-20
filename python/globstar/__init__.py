"""Fast, linear-time glob matching and file walking, backed by Rust."""

from enum import Enum

from globstar._globstar import (
    MAX_BRACE_NESTING,
    MAX_PATTERN_LEN,
    Glob,
    GlobError,
    WalkError,
    escape,
    glob,
)
from globstar._globstar import split_prefix as _split_prefix

__all__ = [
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
]


class DirMatch(Enum):
    """How a glob relates to a folder and the paths below it.

    Each value spells out its answers: "Match", "Descend" and "All".
    """

    MATCH = "Match"
    """The folder matches; nothing below it can."""
    PRUNED = "Pruned"
    """Neither the folder nor anything below it can match."""
    DESCEND = "Descend"
    """The folder does not match; something below it may."""
    DESCEND_AND_MATCH = "DescendAndMatch"
    """The folder matches, and something below it may."""
    DESCEND_ALL = "DescendAll"
    """The folder does not match; everything below it does."""
    DESCEND_ALL_AND_MATCH = "DescendAllAndMatch"
    """The folder and everything below it match."""

    def matches(self) -> bool:
        """Whether the folder itself matches."""
        return "Match" in self._value_

    def may_match_below(self) -> bool:
        """Whether a path below the folder may match."""
        return self._value_.startswith("Descend")

    def matches_all_below(self) -> bool:
        """Whether every path below the folder matches."""
        return "All" in self._value_


# `typing` is left to type checkers
TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import NamedTuple

    class Split(NamedTuple):
        """A pattern cut before its first non-literal segment."""

        negated: bool
        """Whether the pattern starts with an odd number of `!`."""
        prefix: str
        """The literal folders before the cut, unescaped, like `src/lib/`."""
        rest: str
        """The pattern from the cut on, without `!`, like `**/*.rs`."""
else:
    from collections import namedtuple

    Split = namedtuple("Split", ["negated", "prefix", "rest"])  # noqa: PYI024
    Split.__doc__ = "A pattern cut before its first non-literal segment."


def split_prefix(pattern: str) -> Split:
    """Cut `pattern` before its first non-literal segment.

    >>> split_prefix("src/lib/**/*.rs")
    Split(negated=False, prefix='src/lib/', rest='**/*.rs')
    """
    return Split(*_split_prefix(pattern))
