"""Print rough per-path timings of the matching APIs.

usage: python scripts/bench.py [N_PATHS]
"""

import os
import random
import sys
import timeit
from collections.abc import Callable
from pathlib import Path

from globstar import Glob, _globstar

DIRS = [
    "src",
    "lib",
    "tests",
    "docs",
    "node_modules/pkg",
    "build/out",
    "packages/app/src",
    ".github/workflows",
]
EXTS = ["rs", "py", "ts", "tsx", "md", "json", "lock", "yml", "o", "map"]

LIGHT = Glob("src/**/*.rs")
# A 98-pattern union.
HEAVY = Glob(
    [
        *(f"**/*.{e}" for e in ("o", "map", "lock")),
        *(
            f"{d}/**/d{k}/*.ts"
            for d in ("src", "lib", "packages/app/src")
            for k in range(30)
        ),
        "**/node_modules/**",
        "build/**",
        ".github/**/*.yml",
        "**/{test,tests}/**/*_test.py",
        "docs/**/*.{md,mdx}",
    ]
)


def paths(n: int) -> list[str]:
    """Return `n` random paths, the same ones on every run."""
    rng = random.Random(7)

    def path(i: int) -> str:
        sub = "".join(f"d{rng.randrange(40)}/" for _ in range(rng.randrange(4)))
        return f"{rng.choice(DIRS)}/{sub}f{i}.{rng.choice(EXTS)}"

    return [path(i) for i in range(n)]


def ns(stmt: Callable[[], object], n: int, repeat: int = 3) -> float:
    """Return the best time of `stmt` in nanoseconds per path."""
    return min(timeit.repeat(stmt, number=1, repeat=repeat)) / n * 1e9


def main() -> None:
    """Time each API on a light and a heavy glob, then the thread cutoff."""
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1_000_000
    ps = paths(n)
    data = b"\0".join(p.encode() for p in ps)
    # A stable-ABI build is `_globstar.abi3.so`, or `_globstar.pyd` on Windows.
    ext = Path(_globstar.__file__).name
    abi3 = ".abi3." in ext or ext == "_globstar.pyd"
    print(f"# {n:,} paths, abi3={abi3}, cpus={os.cpu_count()}")

    for name, g in [("light", LIGHT), ("heavy", HEAVY)]:
        m = g.is_match
        few = ps[:200_000]
        for label, stmt, size in [
            ("loop m(p)", lambda: [m(p) for p in few], len(few)),
            ("filter(list)", lambda: g.filter(ps), n),
            ("count(list)", lambda: g.count(ps), n),
            ("count_bytes t=1", lambda: g.count_bytes(data, threads=1), n),
            ("count_bytes", lambda: g.count_bytes(data), n),
            ("mask_bytes", lambda: g.mask_bytes(data), n),
        ]:
            print(f"{name:5}  {label:16} {ns(stmt, size):7.2f} ns/path")

    # `threads=None` should follow the faster of the two columns.
    print("# count_bytes on the heavy glob: threads=1, all cores, None")
    for k in (1_000, 4_000, 16_000, 64_000):
        d = b"\0".join(p.encode() for p in ps[:k])
        times = [
            ns(lambda t=t: HEAVY.count_bytes(d, threads=t), k, repeat=200)
            for t in (1, os.cpu_count(), None)
        ]
        cols = "  ".join(f"{t:6.2f}" for t in times)
        print(f"{k:6,} paths {len(d) / 1024:5.0f} KiB  {cols} ns/path")


if __name__ == "__main__":
    main()
