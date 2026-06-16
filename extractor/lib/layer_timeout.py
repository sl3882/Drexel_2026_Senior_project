from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic
from typing import Iterator


@dataclass(frozen=True)
class LayerTimeoutResult:
    layer_name: str
    timeout_seconds: float
    message: str


class LayerTimeout(RuntimeError):
    def __init__(self, layer_name: str, timeout_seconds: float) -> None:
        self.layer_name = layer_name
        self.timeout_seconds = timeout_seconds
        super().__init__(
            f'Layer "{layer_name}" exceeded its {timeout_seconds:g}s timeout.'
        )


@dataclass(frozen=True)
class _LayerDeadline:
    layer_name: str
    timeout_seconds: float
    expires_at: float


_CURRENT_LAYER_DEADLINE: ContextVar[_LayerDeadline | None] = ContextVar(
    "current_layer_deadline",
    default=None,
)


@contextmanager
def layer_timeout(layer_name: str, timeout_seconds: float | None) -> Iterator[None]:
    if timeout_seconds is None or timeout_seconds <= 0:
        yield
        return
    deadline = _LayerDeadline(
        layer_name=layer_name,
        timeout_seconds=float(timeout_seconds),
        expires_at=monotonic() + float(timeout_seconds),
    )
    token = _CURRENT_LAYER_DEADLINE.set(deadline)
    try:
        yield
        check_layer_timeout()
    finally:
        _CURRENT_LAYER_DEADLINE.reset(token)


def check_layer_timeout() -> None:
    deadline = _CURRENT_LAYER_DEADLINE.get()
    if deadline is None:
        return
    if monotonic() >= deadline.expires_at:
        raise LayerTimeout(deadline.layer_name, deadline.timeout_seconds)


def layer_timeout_expired() -> bool:
    deadline = _CURRENT_LAYER_DEADLINE.get()
    return bool(deadline is not None and monotonic() >= deadline.expires_at)


def remaining_layer_timeout_seconds(default: int | float | None = None) -> float | None:
    deadline = _CURRENT_LAYER_DEADLINE.get()
    if deadline is None:
        return float(default) if default is not None else None
    remaining = max(0.001, deadline.expires_at - monotonic())
    if default is None:
        return remaining
    return min(float(default), remaining)
