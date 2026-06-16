from __future__ import annotations

from dataclasses import dataclass, field
import re

from extractor.lib.flags import Flag, FlagName, FlagType, FlagStore, make_flag
from extractor.lib.flow_manager import SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.partial_search import CoreExtractionView
from extractor.layers.sub_layers.accuracy_check.excerpt import (
    AccuracyCheckExcerptResult,
)
from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckDecision,
    AccuracyCheckResult,
)
from extractor.layers.sub_layers.accuracy_check.prompt_generation import (
    AccuracyCheckPrompt,
)
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedExtractionResult,
    _currency_for,
    _maturity_display_value,
    _unscaled_amount,
)
from extractor.layers.sub_layers.core_extraction.result import (
    decide_result,
    resolved_field_object,
)


@dataclass
class AccuracyCheckLayerResult:
    original_core_extraction: CoreExtractionView
    core_extraction: CoreExtractionView
    accuracy_check_excerpts: list[AccuracyCheckExcerptResult] = field(
        default_factory=list
    )
    accuracy_check_prompts: list[AccuracyCheckPrompt] = field(default_factory=list)
    accuracy_check_results: list[AccuracyCheckResult] = field(default_factory=list)

    @property
    def verified(self) -> bool:
        return all(
            result.decision == AccuracyCheckDecision.VALID
            for result in self.accuracy_check_results
        )


class AccuracyCheckResultsSubLayer(SubLayer):
    def __init__(
        self,
        original_core_extraction: CoreExtractionView,
        core_extraction: CoreExtractionView,
        excerpts: list[AccuracyCheckExcerptResult],
        prompts: list[AccuracyCheckPrompt],
        model_results: list[AccuracyCheckResult],
    ) -> None:
        self.original_core_extraction = original_core_extraction
        self.core_extraction = core_extraction
        self.excerpts = list(excerpts)
        self.prompts = list(prompts)
        self.model_results = list(model_results)

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        apply_accuracy_check_results(
            self.core_extraction,
            self.model_results,
            flag_store=flag_store,
        )
        result = AccuracyCheckLayerResult(
            original_core_extraction=self.original_core_extraction,
            core_extraction=self.core_extraction,
            accuracy_check_excerpts=self.excerpts,
            accuracy_check_prompts=self.prompts,
            accuracy_check_results=self.model_results,
        )
        return SubLayerReport(
            name="Results",
            total_duration_ms=elapsed_ms(started_at),
            results=result,
            _extraction_status=_result_status(
                self.model_results,
                self.core_extraction.successful_extraction,
            ),
        )


def _has_technical_failure(results: list[AccuracyCheckResult]) -> bool:
    return any(
        result.decision == AccuracyCheckDecision.TECHNICAL_FAILURE
        for result in results
    )


def _result_status(
    results: list[AccuracyCheckResult],
    successful_extraction: bool,
) -> ExtractionStatus:
    if successful_extraction:
        return ExtractionStatus.SUCCESS
    if _has_technical_failure(results):
        return ExtractionStatus.RECOVERABLE_FAILURE
    return ExtractionStatus.RECOVERABLE_FAILURE


def apply_accuracy_check_results(
    core_extraction,
    results: list[AccuracyCheckResult],
    flag_store: FlagStore | None = None,
):
    records = list(getattr(core_extraction.resolved_bundle, "records", []) or [])
    if not records:
        return core_extraction
    record = records[0]
    changed = False
    for result in _results_for_application(results):
        field_object = resolved_field_object(record, result.field_name)
        if field_object is None:
            continue
        if result.decision == AccuracyCheckDecision.INVALID:
            changed = (
                _apply_invalid_accuracy_result(field_object, result, record) or changed
            )
            continue
        if result.decision == AccuracyCheckDecision.TECHNICAL_FAILURE:
            invalid_flag = _result_flag(result)
            if flag_store is not None:
                flag_store.append(result.field_name, invalid_flag)
            field_object.flags = [
                *list(getattr(field_object, "flags", []) or []),
                invalid_flag,
            ]
            changed = True
    if not changed:
        return core_extraction

    flags = [flag for item in records for flag in getattr(item, "flags", []) or []]
    core_extraction.resolved_bundle = ResolvedExtractionResult(
        records=records,
        stats=getattr(core_extraction.resolved_bundle, "stats", {}),
        flags=flags,
    )
    core_extraction.result_bundle = decide_result(
        resolved_bundle=core_extraction.resolved_bundle
    )
    return core_extraction


def _results_for_application(
    results: list[AccuracyCheckResult],
) -> list[AccuracyCheckResult]:
    grouped: dict[str, list[AccuracyCheckResult]] = {}
    ordered_fields: list[str] = []
    for result in results:
        if result.field_name not in grouped:
            grouped[result.field_name] = []
            ordered_fields.append(result.field_name)
        grouped[result.field_name].append(result)
    return [_merge_field_results(grouped[field_name]) for field_name in ordered_fields]


def _merge_field_results(
    results: list[AccuracyCheckResult],
) -> AccuracyCheckResult:
    if len(results) == 1:
        return results[0]
    field_name = results[0].field_name
    flags = [flag for result in results for flag in list(result.flags or [])]
    technical = [
        result
        for result in results
        if result.decision == AccuracyCheckDecision.TECHNICAL_FAILURE
    ]
    if technical:
        return AccuracyCheckResult(
            field_name=field_name,
            decision=AccuracyCheckDecision.TECHNICAL_FAILURE,
            reason="; ".join(
                result.reason for result in technical if str(result.reason).strip()
            )
            or "One or more model checks failed.",
            model=_first_model(results),
            flags=flags,
        )

    value_results = tuple(
        item
        for result in results
        for item in tuple(result.value_results or ())
    )
    if value_results:
        return AccuracyCheckResult(
            field_name=field_name,
            decision=(
                AccuracyCheckDecision.INVALID
                if any(item.decision == AccuracyCheckDecision.INVALID for item in value_results)
                else AccuracyCheckDecision.VALID
            ),
            reason=_combined_value_result_reason(value_results),
            model=_first_model(results),
            value_results=value_results,
            flags=flags,
        )

    return AccuracyCheckResult(
        field_name=field_name,
        decision=(
            AccuracyCheckDecision.INVALID
            if any(result.decision == AccuracyCheckDecision.INVALID for result in results)
            else AccuracyCheckDecision.VALID
        ),
        reason="; ".join(
            result.reason for result in results if str(result.reason).strip()
        ),
        model=_first_model(results),
        flags=flags,
    )


def _first_model(results: list[AccuracyCheckResult]) -> str:
    return next((str(result.model) for result in results if str(result.model).strip()), "")


def _combined_value_result_reason(
    value_results,
) -> str:
    invalid = [
        item.reason
        for item in value_results
        if item.decision == AccuracyCheckDecision.INVALID and str(item.reason).strip()
    ]
    if invalid:
        return "; ".join(invalid)
    valid = [item.reason for item in value_results if str(item.reason).strip()]
    return "; ".join(valid)


def _apply_invalid_accuracy_result(
    field_object,
    result: AccuracyCheckResult,
    record,
) -> bool:
    if result.value_results:
        return _keep_valid_value_results(field_object, result)
    _invalidate_field_object(field_object)
    return True


def _keep_valid_value_results(
    field_object,
    result: AccuracyCheckResult,
) -> bool:
    values = [
        _value_for_field(result.field_name, item.value)
        for item in result.value_results
        if item.decision == AccuracyCheckDecision.VALID
    ]
    values = [value for value in values if value not in {None, ""}]
    if not values:
        _invalidate_field_object(field_object)
        return True
    current_values = list(getattr(field_object, "values", []) or [])
    if current_values == values:
        return False

    if hasattr(field_object, "values"):
        field_object.values = values
    if result.field_name == "maturity_date" and hasattr(field_object, "precision"):
        field_object.precision = (
            "year_only"
            if all(_is_year_only_maturity(value) for value in values)
            else "full_date"
        )
    if result.field_name == "issue_size":
        if hasattr(field_object, "unscaled"):
            field_object.unscaled = _unscaled_amount(str(values[0]))
        if hasattr(field_object, "currency"):
            field_object.currency = _currency_for(str(values[0]))
    if hasattr(field_object, "resolution_reasons"):
        _append_resolution_reason(field_object, "accuracy_check_removed_invalid_values")
    return True


def _value_for_field(field_name: str, value: str):
    if field_name == "coupon_rate":
        try:
            return float(str(value).rstrip("%"))
        except (TypeError, ValueError):
            return value
    if field_name == "maturity_date":
        return _maturity_display_value(value)
    return value


def _is_year_only_maturity(value: object) -> bool:
    return bool(re.fullmatch(r"(20\d{2}|21\d{2})", str(value)))


def _append_resolution_reason(field_object, reason: str) -> None:
    if not hasattr(field_object, "resolution_reasons"):
        return
    reasons = list(getattr(field_object, "resolution_reasons", []) or [])
    if reason not in reasons:
        reasons.append(reason)
    field_object.resolution_reasons = reasons


def _invalidate_field_object(field_object) -> None:
    if hasattr(field_object, "values"):
        field_object.values = []
    if hasattr(field_object, "precision"):
        field_object.precision = None
    if hasattr(field_object, "unscaled"):
        field_object.unscaled = None
    if hasattr(field_object, "currency"):
        field_object.currency = None
    if hasattr(field_object, "resolution_reasons"):
        _append_resolution_reason(field_object, "accuracy_check_invalidated_value")


def _result_flag(result: AccuracyCheckResult) -> Flag:
    if result.decision == AccuracyCheckDecision.TECHNICAL_FAILURE:
        return make_flag(
            name=FlagName.ACCURACY_CHECK_MODEL_FAILED,
            label="Accuracy check model failed",
            message=result.reason or "The model request failed or returned unusable data.",
            flag_type=FlagType.MANUAL_REVIEW,
            source_step="Results",
            details={"field": result.field_name},
        )
    raise ValueError(f"Unsupported accuracy check flag decision: {result.decision}")
