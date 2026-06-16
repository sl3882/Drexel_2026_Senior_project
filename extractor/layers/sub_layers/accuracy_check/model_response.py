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
from extractor.layers.sub_layers.accuracy_check.prompt_generation import (
    AccuracyCheckPrompt,
)
from extractor.text.normalization import normalize_spaces
from extractor.text.value_identity import (
    ordered_distinct_values,
    value_identity_key,
)

from extractor.llm.client import call_local_llm
from extractor.llm.parallel import run_llm_tasks_ordered
from extractor.llm.retry import (
    ModelTechnicalFailure,
    run_model_task_with_technical_retries,
)


class AccuracyCheckDecision(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    TECHNICAL_FAILURE = "technical_failure"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class AccuracyCheckValueResult:
    value: str
    decision: AccuracyCheckDecision
    value_id: str = ""
    reason: str = ""


@dataclass
class AccuracyCheckResult:
    field_name: str
    decision: AccuracyCheckDecision
    reason: str = ""
    model: str = ""
    value_results: tuple[AccuracyCheckValueResult, ...] = ()
    flags: list[Flag] = field(default_factory=list)


@dataclass
class AccuracyCheckResponseBundle:
    responses: list[AccuracyCheckResult] = field(default_factory=list)


class AccuracyCheckModelResponseSubLayer(SubLayer):
    def __init__(self, prompts: list[AccuracyCheckPrompt]) -> None:
        self.prompts = list(prompts)

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        results: list[AccuracyCheckResult] = run_llm_tasks_ordered(
            self.prompts,
            _run_prompt,
            _shared_llm_config(self.prompts),
        )
        for result in results:
            if result.decision == AccuracyCheckDecision.VALID:
                flag_store.remove(
                    FlagName.PARTIAL_SEARCH_SELECTED_VALUE.value,
                    result.field_name,
                )
            flag_store.extend(
                result.field_name,
                list(getattr(result, "flags", []) or []),
            )
        return SubLayerReport(
            name="Model Response",
            total_duration_ms=elapsed_ms(started_at),
            results=AccuracyCheckResponseBundle(responses=results),
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def _run_prompt(prompt: AccuracyCheckPrompt) -> AccuracyCheckResult:
    if prompt.skipped:
        return skipped_accuracy_check_result(
            prompt.field_name,
            prompt.skipped_reason or "No prompt was generated.",
            prompt.llm_config,
        )
    return run_accuracy_check_model_response(prompt)


def _shared_llm_config(prompts: list[AccuracyCheckPrompt]) -> dict:
    for prompt in prompts:
        return dict(prompt.llm_config)
    return {}


def skipped_accuracy_check_result(
    field_name: str,
    reason: str,
    llm_config: dict,
) -> AccuracyCheckResult:
    return AccuracyCheckResult(
        field_name=field_name,
        decision=AccuracyCheckDecision.SKIPPED,
        reason=reason,
        model=str(llm_config.get("model", "")),
    )


def run_accuracy_check_model_response(
    prompt: AccuracyCheckPrompt,
) -> AccuracyCheckResult:
    try:
        retry_result = run_model_task_with_technical_retries(
            lambda: _call_and_parse_accuracy_check(prompt),
            prompt.llm_config,
        )
        return retry_result.value
    except KeyboardInterrupt:
        raise
    except ModelTechnicalFailure as exc:
        error_message = str(exc)
        attempts = exc.attempts

    return AccuracyCheckResult(
        field_name=prompt.field_name,
        decision=AccuracyCheckDecision.TECHNICAL_FAILURE,
        model=str(prompt.llm_config.get("model", "")),
        reason=_technical_failure_message(error_message, attempts),
        flags=[
            make_flag(
                name=FlagName.ACCURACY_CHECK_MODEL_FAILED,
                label="Accuracy check model failed",
                message=_technical_failure_message(error_message, attempts),
                flag_type=FlagType.MANUAL_REVIEW,
                source_step="Model Response",
                details={"field": prompt.field_name, "attempts": attempts},
            )
        ],
    )


def _call_and_parse_accuracy_check(prompt: AccuracyCheckPrompt) -> AccuracyCheckResult:
    raw = call_local_llm(list(prompt.messages), prompt.llm_config)
    return _result_from_model_response(prompt, raw, prompt.llm_config)


def _technical_failure_message(message: str, attempts: int) -> str:
    base = message or "Configured model did not return a valid response."
    return f"{base} Attempts: {attempts}."


def _result_from_model_response(
    prompt: AccuracyCheckPrompt,
    raw: dict,
    llm_config: dict,
) -> AccuracyCheckResult:
    parsed = parse_accuracy_check_response(
        prompt.field_name,
        raw,
        selected_value_map=prompt.selected_value_map,
    )
    return AccuracyCheckResult(
        field_name=prompt.field_name,
        decision=parsed.decision,
        reason=parsed.reason,
        model=str(llm_config.get("model", "")),
        value_results=parsed.value_results,
        flags=(
            [_model_reviewed_flag(prompt.field_name)]
            if parsed.decision == AccuracyCheckDecision.VALID
            else []
        ),
    )


@dataclass(frozen=True)
class ParsedAccuracyCheckResponse:
    field_name: str
    decision: AccuracyCheckDecision
    reason: str
    value_results: tuple[AccuracyCheckValueResult, ...] = ()


def parse_accuracy_check_response(
    expected_field_name: str,
    raw: dict[str, Any],
    selected_value_map: dict[str, str] | None = None,
) -> ParsedAccuracyCheckResponse:
    if not isinstance(raw, dict):
        raise ValueError("Accuracy check response must be a JSON object.")
    response_field = normalize_spaces(
        str(raw.get("field", raw.get("field_name", raw.get("f", ""))))
    )
    if response_field != expected_field_name:
        raise ValueError("Accuracy check response field_name does not match request.")
    value_results = _parse_value_results(
        expected_field_name,
        raw,
        selected_value_map=selected_value_map or {},
    )
    raw_decision = normalize_spaces(str(raw.get("decision", raw.get("d", ""))).casefold())
    if value_results:
        decision = (
            AccuracyCheckDecision.INVALID
            if any(item.decision == AccuracyCheckDecision.INVALID for item in value_results)
            else AccuracyCheckDecision.VALID
        )
    else:
        if raw_decision not in {
            AccuracyCheckDecision.VALID.value,
            AccuracyCheckDecision.INVALID.value,
        }:
            raise ValueError(
                'Accuracy check response decision must be "valid" or "invalid".'
            )
        decision = AccuracyCheckDecision(raw_decision)
    reason = normalize_spaces(str(raw.get("reason", raw.get("r", "")) or ""))
    if not reason and value_results:
        reason = _combined_reason(value_results)
    if not reason:
        raise ValueError("Accuracy check response requires a reason.")
    return ParsedAccuracyCheckResponse(
        field_name=response_field,
        decision=decision,
        reason=reason,
        value_results=value_results,
    )


def _parse_value_results(
    field_name: str,
    raw: dict[str, Any],
    selected_value_map: dict[str, str],
) -> tuple[AccuracyCheckValueResult, ...]:
    values = raw.get("values", raw.get("value_results"))
    if values is None:
        if len(selected_value_map) == 1:
            return (_single_value_result_from_top_level(raw, selected_value_map),)
        return ()
    if not isinstance(values, list):
        raise ValueError("Accuracy check response values must be a list.")
    parsed: list[AccuracyCheckValueResult] = []
    seen_values: set[str] = set()
    seen_ids: set[str] = set()
    for item in values:
        if not isinstance(item, dict):
            raise ValueError("Accuracy check response value entries must be objects.")
        value_id = normalize_spaces(str(item.get("id", item.get("i", "")) or ""))
        if selected_value_map:
            if value_id not in selected_value_map:
                raise ValueError("Accuracy check response contains unknown value id.")
            if value_id in seen_ids:
                continue
            seen_ids.add(value_id)
            value = selected_value_map[value_id]
        else:
            value = normalize_spaces(str(item.get("value", item.get("v", "")) or ""))
        decision_text = normalize_spaces(
            str(item.get("decision", item.get("d", ""))).casefold()
        )
        if decision_text not in {
            AccuracyCheckDecision.VALID.value,
            AccuracyCheckDecision.INVALID.value,
        }:
            raise ValueError(
                'Accuracy check value decision must be "valid" or "invalid".'
            )
        distinct = ordered_distinct_values(field_name, (value,))
        if not distinct:
            raise ValueError("Accuracy check value entries require value.")
        key = value_identity_key(field_name, distinct[0])
        if key in seen_values:
            continue
        seen_values.add(key)
        parsed.append(
            AccuracyCheckValueResult(
                value=distinct[0],
                decision=AccuracyCheckDecision(decision_text),
                value_id=value_id,
                reason=normalize_spaces(str(item.get("reason", item.get("r", "")) or "")),
            )
        )
    if selected_value_map and seen_ids != set(selected_value_map):
        raise ValueError("Accuracy check response must include every selected value id.")
    return tuple(parsed)


def _single_value_result_from_top_level(
    raw: dict[str, Any],
    selected_value_map: dict[str, str],
) -> AccuracyCheckValueResult:
    value_id, value = next(iter(selected_value_map.items()))
    decision_text = normalize_spaces(
        str(raw.get("decision", raw.get("d", ""))).casefold()
    )
    if decision_text not in {
        AccuracyCheckDecision.VALID.value,
        AccuracyCheckDecision.INVALID.value,
    }:
        raise ValueError(
            'Accuracy check response decision must be "valid" or "invalid".'
        )
    return AccuracyCheckValueResult(
        value=value,
        decision=AccuracyCheckDecision(decision_text),
        value_id=value_id,
        reason=normalize_spaces(str(raw.get("reason", raw.get("r", "")) or "")),
    )


def _combined_reason(value_results: tuple[AccuracyCheckValueResult, ...]) -> str:
    invalid = [item for item in value_results if item.decision == AccuracyCheckDecision.INVALID]
    if invalid:
        return "; ".join(item.reason or f"{item.value} was not verified" for item in invalid)
    return "; ".join(item.reason or f"{item.value} was verified" for item in value_results)


def _model_reviewed_flag(field_name: str) -> Flag:
    return make_flag(
        name=FlagName.MODEL_REVIEWED,
        label="Model Reviewed",
        message="The configured model reviewed this resolved field value.",
        flag_type=FlagType.INFO,
        source_step="Model Response",
        details={"field": field_name},
    )
