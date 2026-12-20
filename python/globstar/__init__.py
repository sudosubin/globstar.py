"""Fast, linear-time glob matching and file walking, backed by Rust."""

from globstar._globstar import (
    MAX_BRACE_NESTING,
    MAX_PATTERN_LEN,
    Glob,
    GlobError,
)

__all__ = [
    "MAX_BRACE_NESTING",
    "MAX_PATTERN_LEN",
    "Glob",
    "GlobError",
]
