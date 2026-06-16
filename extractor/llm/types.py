from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LlmRequest:
    messages: list[dict[str, str]]
    config: dict


@dataclass(frozen=True)
class LlmResponse:
    content: str
    raw: dict
    provider: str
    model: str
    finish_reason: str | None = None


class LlmProvider(Protocol):
    def chat(self, request: LlmRequest) -> LlmResponse:
        ...
