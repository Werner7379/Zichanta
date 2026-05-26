"""轻量性能计时工具。"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator


@contextmanager
def timed_ms() -> Iterator[dict]:
    holder = {"elapsed_ms": 0}
    start = time.perf_counter()
    try:
        yield holder
    finally:
        holder["elapsed_ms"] = int((time.perf_counter() - start) * 1000)
