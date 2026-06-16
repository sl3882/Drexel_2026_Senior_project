from __future__ import annotations

from time import perf_counter


def start_timer() -> float:
    return perf_counter()


def elapsed_ms(start: float) -> float:
    return (perf_counter() - start) * 1000
