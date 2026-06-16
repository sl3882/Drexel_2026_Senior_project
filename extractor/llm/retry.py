from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, TypeVar

from extractor.llm.client import LlmError, LlmResourceLimitError


T = TypeVar("T")


class ModelTechnicalFailure(RuntimeError):
    def __init__(self, message: str, *, attempts: int) -> None:
        super().__init__(message)
        self.attempts = attempts


@dataclass(frozen=True)
class ModelTaskResult:
    value: object
    attempts: int


def run_model_task_with_technical_retries(
    task: Callable[[], T],
    llm_config: dict,
) -> ModelTaskResult:
    retry_count = _technical_failure_retries(llm_config)
    attempts_allowed = retry_count + 1
    last_error: Exception | None = None
    for attempt in range(1, attempts_allowed + 1):
        try:
            return ModelTaskResult(value=task(), attempts=attempt)
        except KeyboardInterrupt:
            raise
        except LlmResourceLimitError as exc:
            raise ModelTechnicalFailure(str(exc), attempts=attempt) from exc
        except (LlmError, ValueError) as exc:
            last_error = exc
            if attempt >= attempts_allowed:
                raise ModelTechnicalFailure(str(exc), attempts=attempt) from exc
    message = str(last_error) if last_error is not None else "Unknown model failure."
    raise ModelTechnicalFailure(message, attempts=attempts_allowed)


def _technical_failure_retries(llm_config: dict) -> int:
    try:
        return max(0, int(llm_config.get("technical_failure_retries", 1) or 0))
    except (TypeError, ValueError):
        return 1
