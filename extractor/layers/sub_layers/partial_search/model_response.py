from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from extractor.lib.flags import Flag, FlagName, FlagStore, FlagType, make_flag
from extractor.lib.flow_manager import SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.partial_search.prompt_generation import (
    PromptGenerationResult,
)
from extractor.text.normalization import normalize_spaces
from extractor.llm.client import call_local_llm
from extractor.llm.parallel import run_llm_tasks_ordered
from extractor.llm.retry import (
    ModelTechnicalFailure,
    run_model_task_with_technical_retries,
)
from extractor.text.value_identity import ordered_distinct_values


class PartialSearchDecision(StrEnum):
    ABSENT = "absent"
    DATA_EXISTS = "data_exists"
    TECHNICAL_FAILURE = "technical_failure"
    SKIPPED = "skipped"


@dataclass
class ModelResponseResult:
    field_name: str
    decision: PartialSearchDecision
    values: tuple[str, ...] = ()
    reason: str = ""
    model: str = ""
    flags: list[Flag] = field(default_factory=list)

    @property
    def best_value(self) -> str | None:
        return self.values[0] if self.values else None


@dataclass
class ModelResponseBundle:
    responses: list[ModelResponseResult] = field(default_factory=list)


class ModelResponseSubLayer(SubLayer):
    def __init__(self, prompts: list[PromptGenerationResult]) -> None:
        self.prompts = list(prompts)

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        results = run_llm_tasks_ordered(
            self.prompts,
            run_partial_search_model_response,
            _shared_llm_config(self.prompts),
        )
        for result in results:
            flag_store.extend(result.field_name, list(result.flags or []))
            if result.decision == PartialSearchDecision.TECHNICAL_FAILURE:
                flag_store.append_general(
                    _technical_failure_flag(
                        "Partial Search",
                        result.reason,
                        details={"field": result.field_name},
                    )
                )
        return SubLayerReport(
            name="Model Response",
            total_duration_ms=elapsed_ms(started_at),
            results=ModelResponseBundle(responses=results),
            _extraction_status=(
                ExtractionStatus.UNRECOVERABLE_FAILURE
                if any(
                    result.decision == PartialSearchDecision.TECHNICAL_FAILURE
                    for result in results
                )
                else ExtractionStatus.SUCCESS
            ),
        )


def _shared_llm_config(prompts: list[PromptGenerationResult]) -> dict:
    for prompt in prompts:
        return dict(prompt.llm_config)
    return {}


def skipped_partial_search_result(
    prompt: PromptGenerationResult,
) -> ModelResponseResult:
    return ModelResponseResult(
        field_name=prompt.field_name,
        decision=PartialSearchDecision.SKIPPED,
        reason=prompt.skipped_reason or "No prompt was generated.",
        model=str(prompt.llm_config.get("model", "")),
    )


def run_partial_search_model_response(
    prompt: PromptGenerationResult,
) -> ModelResponseResult:
    if prompt.skipped:
        return skipped_partial_search_result(prompt)
    try:
        retry_result = run_model_task_with_technical_retries(
            lambda: _call_and_parse_partial_search(prompt),
            prompt.llm_config,
        )
        return retry_result.value
    except KeyboardInterrupt:
        raise
    except ModelTechnicalFailure as exc:
        error_message = str(exc)
        attempts = exc.attempts

    return ModelResponseResult(
        field_name=prompt.field_name,
        decision=PartialSearchDecision.TECHNICAL_FAILURE,
        reason=_technical_failure_message(error_message, attempts),
        model=str(prompt.llm_config.get("model", "")),
        flags=[
            make_flag(
                name=FlagName.PARTIAL_SEARCH_MODEL_FAILED,
                label="Partial search model failed",
                message=_technical_failure_message(error_message, attempts),
                flag_type=FlagType.MANUAL_REVIEW,
                source_step="Model Response",
                details={"field": prompt.field_name, "attempts": attempts},
            )
        ],
    )


def _call_and_parse_partial_search(prompt: PromptGenerationResult) -> ModelResponseResult:
    raw = call_local_llm(list(prompt.messages), prompt.llm_config)
    return _result_from_model_response(
        prompt.field_name,
        raw,
        prompt.payload,
        str(prompt.llm_config.get("model", "")),
    )


def _technical_failure_message(message: str, attempts: int) -> str:
    base = message or "Configured model did not return a valid response."
    return f"{base} Attempts: {attempts}."


def _technical_failure_flag(layer_name: str, message: str, details: dict) -> Flag:
    return make_flag(
        name=FlagName.TECHNICAL_FAILURE,
        label=f"Technical failure on {layer_name}",
        message=message or f"{layer_name} had a technical failure.",
        flag_type=FlagType.MANUAL_REVIEW,
        source_step="Model Response",
        details=details,
    )


def _result_from_model_response(
    field_name: str,
    raw: dict,
    payload: dict,
    model: str,
) -> ModelResponseResult:
    parsed = parse_partial_search_response(field_name, raw)
    if parsed.decision == PartialSearchDecision.ABSENT:
        decision = PartialSearchDecision.ABSENT
        values: tuple[str, ...] = ()
    else:
        values = _validated_values(field_name, parsed.values, payload)
        if not values:
            raise ValueError(
                "Partial Search selected data_exists without valid candidate values."
            )
        decision = PartialSearchDecision.DATA_EXISTS
    return ModelResponseResult(
        field_name=field_name,
        decision=decision,
        values=values,
        reason=parsed.reason,
        model=model,
    )


@dataclass(frozen=True)
class ParsedPartialSearchResponse:
    field_name: str
    decision: PartialSearchDecision
    values: tuple[str, ...]
    reason: str

    @property
    def best_value(self) -> str | None:
        return self.values[0] if self.values else None


def parse_partial_search_response(
    expected_field_name: str,
    raw: dict[str, Any],
) -> ParsedPartialSearchResponse:
    if not isinstance(raw, dict):
        raise ValueError("Partial search response must be a JSON object.")
    response_field = normalize_spaces(
        str(raw.get("field", raw.get("field_name", raw.get("f", ""))))
    )
    if response_field != expected_field_name:
        raise ValueError("Partial search response field_name does not match request.")

    raw_decision = normalize_spaces(
        str(raw.get("decision", raw.get("d", ""))).casefold()
    )
    if raw_decision not in {
        PartialSearchDecision.DATA_EXISTS.value,
        PartialSearchDecision.ABSENT.value,
    }:
        raise ValueError(
            'Partial search response decision must be "data_exists" or "absent".'
        )

    values = _response_values(expected_field_name, raw)
    decision = PartialSearchDecision(raw_decision)
    if decision == PartialSearchDecision.DATA_EXISTS and not values:
        raise ValueError("Partial search data_exists response requires values.")
    if decision == PartialSearchDecision.ABSENT and values:
        raise ValueError("Partial search absent response must not include values.")
    reason = _response_reason(raw)
    if not reason:
        raise ValueError("Partial search response requires a reason.")

    return ParsedPartialSearchResponse(
        field_name=response_field,
        decision=decision,
        values=values,
        reason=reason,
    )


def _validated_values(
    field_name: str, raw_values: tuple[str, ...], payload: dict
) -> tuple[str, ...]:
    excerpt = normalize_spaces(str(payload.get("excerpt", "")))
    values = [
        value
        for value in raw_values
        if value and _contains_cleanly(excerpt, value)
    ]
    return ordered_distinct_values(field_name, tuple(values))


def _contains_cleanly(container: str, value: str) -> bool:
    container_text = normalize_spaces(container).casefold()
    value_text = normalize_spaces(value).casefold()
    return bool(value_text and value_text in container_text)


def _response_reason(raw: dict) -> str:
    return normalize_spaces(str(raw.get("reason", raw.get("r", "")) or ""))


def _response_values(field_name: str, raw: dict) -> tuple[str, ...]:
    raw_values = raw.get("values")
    if raw_values is None:
        raw_values = raw.get("best_values")
    if raw_values is None:
        raw_values = raw.get("v")
    if raw_values is None:
        raw_value = raw.get("value", raw.get("best_value"))
        single = _string_or_none(raw_value)
        return (single,) if single else ()
    if isinstance(raw_values, str):
        single = _string_or_none(raw_values)
        return (single,) if single else ()
    if not isinstance(raw_values, list):
        raise ValueError("Partial search response values must be a list.")
    return ordered_distinct_values(
        field_name,
        tuple(value for value in (_string_or_none(item) for item in raw_values) if value),
    )


def _string_or_none(value: object) -> str | None:
    if value is None:
        return None
    text = normalize_spaces(str(value))
    if not text or text.casefold() in {"none", "null"}:
        return None
    return text
