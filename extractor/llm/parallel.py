from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import time
from typing import Callable, Sequence, TypeVar


T = TypeVar("T")
R = TypeVar("R")

_REQUEST_STAGGER_SECONDS = 0.1


def run_llm_tasks_ordered(
    items: Sequence[T],
    worker: Callable[[T], R],
    llm_config: dict,
) -> list[R]:
    tasks = list(items)
    if not tasks:
        return []
    max_workers = min(_max_parallel_requests(llm_config), len(tasks))
    if max_workers <= 1:
        return [worker(item) for item in tasks]

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [
            executor.submit(
                copy_context().run,
                _run_one,
                index,
                item,
                worker,
                max_workers,
                _REQUEST_STAGGER_SECONDS,
            )
            for index, item in enumerate(tasks)
        ]
        return [future.result() for future in futures]


def _run_one(
    index: int,
    item: T,
    worker: Callable[[T], R],
    max_workers: int,
    stagger_seconds: float,
) -> R:
    if stagger_seconds > 0:
        delay = (index % max_workers) * stagger_seconds
        if delay > 0:
            time.sleep(delay)
    return worker(item)


def _max_parallel_requests(llm_config: dict) -> int:
    try:
        return max(1, int(llm_config.get("max_parallel_requests", 1) or 1))
    except (TypeError, ValueError):
        return 1
