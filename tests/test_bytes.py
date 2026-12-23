import threading
import time
from typing import TYPE_CHECKING

import pytest

from globstar import Glob

if TYPE_CHECKING:
    from collections.abc import Callable

    from typing_extensions import Buffer

PATHS = [
    f"pkg{i % 50}/src/{'deep/' * (i % 4)}mod{i}.{('rs', 'py', 'md')[i % 3]}"
    for i in range(60_000)
]
GLOB = Glob(["**/*.rs", "pkg1*/**/*.md"])
EXPECTED = [GLOB.is_match(p) for p in PATHS]


@pytest.mark.parametrize("threads", [None, 1, 2, 7])
@pytest.mark.parametrize("sep", [b"\0", b"\n"])
def test_count_and_mask_agree_with_is_match(
    threads: int | None, sep: bytes
) -> None:
    data = sep.join(p.encode() for p in PATHS)
    assert GLOB.count_bytes(data, sep=sep, threads=threads) == sum(EXPECTED)
    assert GLOB.mask_bytes(data, sep=sep, threads=threads) == bytes(EXPECTED)


@pytest.mark.parametrize(
    "make", [bytes, bytearray, lambda b: memoryview(bytearray(b))]
)
def test_buffer_types(make: "Callable[[bytes], Buffer]") -> None:
    data = make(b"a.rs\0b.py\0c.rs")
    assert GLOB.count_bytes(data) == 2
    assert GLOB.mask_bytes(data) == b"\1\0\1"


def test_record_rules() -> None:
    g = Glob("*")
    assert g.mask_bytes(b"") == b""
    assert g.mask_bytes(b"a\0") == b"\1"
    assert g.mask_bytes(b"a\0\0b") == bytes(
        [1, g.is_match(""), 1]
    )  # the empty record is a record
    assert g.count_bytes(b"a\0b\0", threads=4) == 2


def test_non_utf8_records() -> None:
    assert Glob("*.rs").mask_bytes(b"\xff\xfe.rs\0ok.py") == b"\1\0"


def test_argument_errors() -> None:
    with pytest.raises(ValueError, match="one byte"):
        GLOB.count_bytes(b"a", sep=b"")
    with pytest.raises(ValueError, match="one byte"):
        GLOB.count_bytes(b"a", sep=b"ab")
    with pytest.raises(ValueError, match="zero"):
        GLOB.count_bytes(b"a", threads=0)
    with pytest.raises(TypeError, match="encode"):
        GLOB.count_bytes("a.rs")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="bytes-like"):
        GLOB.count_bytes(123)  # ty: ignore[invalid-argument-type]


def test_mutating_a_bytearray_meanwhile_is_safe() -> None:
    data = bytearray(b"\0".join(p.encode() for p in PATHS))
    stop = threading.Event()

    def scribble() -> None:
        while not stop.is_set():
            data[0:1] = b"x"
            data[0:1] = b"p"
            # GraalPy never hands the GIL back to a thread that detached.
            time.sleep(0)

    t = threading.Thread(target=scribble)
    t.start()
    try:
        for _ in range(20):
            n = GLOB.count_bytes(data, threads=4)
            assert abs(n - sum(EXPECTED)) <= 1
    finally:
        stop.set()
        t.join()


def test_threads_share_one_glob() -> None:
    data = b"\0".join(p.encode() for p in PATHS)
    results: list[int] = []

    def work() -> None:
        results.append(GLOB.count_bytes(data, threads=2))
        results.append(GLOB.count(PATHS))

    ts = [threading.Thread(target=work) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert results == [sum(EXPECTED)] * 16
