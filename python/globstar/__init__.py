"""Fast, linear-time glob matching and file walking, backed by Rust."""

from enum import Enum

from globstar._globstar import (
    MAX_BRACE_NESTING,
    MAX_PATTERN_LEN,
    Glob,
    GlobError,
)

__all__ = [
    "MAX_BRACE_NESTING",
    "MAX_PATTERN_LEN",
    "DirMatch",
    "Glob",
    "GlobError",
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
