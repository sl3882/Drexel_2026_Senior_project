from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Lock
from typing import Iterator


class ResourceLimitExceeded(RuntimeError):
    pass


@dataclass
class ResourceLimits:
    max_llm_requests_per_extraction: int | None = None
    max_llm_requests_per_run: int | None = None
    max_llm_prompt_chars: int | None = None
    max_llm_request_bytes: int | None = None


@dataclass
class ResourceUsage:
    llm_requests_for_run: int = 0
    llm_requests_for_extraction: int = 0
    lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    def reset_extraction(self) -> None:
        with self.lock:
            self.llm_requests_for_extraction = 0


_CURRENT_RESOURCE_LIMITS: ContextVar[ResourceLimits | None] = ContextVar(
    "current_resource_limits",
    default=None,
)
_CURRENT_RESOURCE_USAGE: ContextVar[ResourceUsage | None] = ContextVar(
    "current_resource_usage",
    default=None,
)
_GLOBAL_RESOURCE_USAGE = ResourceUsage()


@contextmanager
def resource_limit_context(
    limits: ResourceLimits,
    usage: ResourceUsage | None = None,
) -> Iterator[ResourceUsage]:
    active_usage = usage or _GLOBAL_RESOURCE_USAGE
    limits_token = _CURRENT_RESOURCE_LIMITS.set(limits)
    usage_token = _CURRENT_RESOURCE_USAGE.set(active_usage)
    try:
        yield active_usage
    finally:
        _CURRENT_RESOURCE_LIMITS.reset(limits_token)
        _CURRENT_RESOURCE_USAGE.reset(usage_token)


@contextmanager
def extraction_resource_scope() -> Iterator[None]:
    usage = _CURRENT_RESOURCE_USAGE.get()
    if usage is not None:
        usage.reset_extraction()
    yield


def reserve_llm_request(*, prompt_chars: int, request_bytes: int) -> None:
    limits = _CURRENT_RESOURCE_LIMITS.get()
    usage = _CURRENT_RESOURCE_USAGE.get()
    if limits is None or usage is None:
        return

    with usage.lock:
        _check_limit(
            limit_name="LLM prompt characters",
            value=prompt_chars,
            limit=limits.max_llm_prompt_chars,
        )
        _check_limit(
            limit_name="LLM request bytes",
            value=request_bytes,
            limit=limits.max_llm_request_bytes,
        )
        _check_limit(
            limit_name="LLM requests per extraction",
            value=usage.llm_requests_for_extraction + 1,
            limit=limits.max_llm_requests_per_extraction,
        )
        _check_limit(
            limit_name="LLM requests per run",
            value=usage.llm_requests_for_run + 1,
            limit=limits.max_llm_requests_per_run,
        )
        usage.llm_requests_for_extraction += 1
        usage.llm_requests_for_run += 1


def llm_request_budget_exhausted() -> bool:
    limits = _CURRENT_RESOURCE_LIMITS.get()
    usage = _CURRENT_RESOURCE_USAGE.get()
    if limits is None or usage is None:
        return False
    with usage.lock:
        return _limit_reached(
            usage.llm_requests_for_extraction,
            limits.max_llm_requests_per_extraction,
        ) or _limit_reached(
            usage.llm_requests_for_run,
            limits.max_llm_requests_per_run,
        )


def _limit_reached(value: int, limit: int | None) -> bool:
    return bool(limit is not None and limit > 0 and value >= limit)


def _check_limit(*, limit_name: str, value: int, limit: int | None) -> None:
    if limit is None or limit <= 0:
        return
    if value > limit:
        raise ResourceLimitExceeded(f"{limit_name} limit exceeded: {value} > {limit}.")
