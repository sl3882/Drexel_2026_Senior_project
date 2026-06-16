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
from extractor.layers.sub_layers.partial_search.excerpt import (
    ExcerptResult,
    FIELD_CANDIDATE_ATTR,
    candidate_value,
)
from extractor.layers.sub_layers.partial_search.model_response import (
    PartialSearchDecision,
    ModelResponseResult,
)
from extractor.layers.sub_layers.partial_search.prompt_generation import (
    PromptGenerationResult,
)
from extractor.text.normalization import normalize_spaces
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedExtractionResult,
    _currency_for,
    _maturity_display_value,
    _unscaled_amount,
    compute_overall_confidence,
)
from extractor.layers.sub_layers.core_extraction.result import decide_result
from extractor.runtime.config import get_field_definition
from extractor.text.value_identity import ordered_distinct_values


@dataclass
class PartialSearchResult:
    original_core_extraction: object
    core_extraction: object
    candidate_excerpts: list[ExcerptResult] = field(default_factory=list)
    candidate_prompts: list[PromptGenerationResult] = field(default_factory=list)
    model_results: list[ModelResponseResult] = field(default_factory=list)


class PartialSearchResultsSubLayer(SubLayer):
    def __init__(
        self,
        original_core_extraction,
        core_extraction,
        contexts: list[ExcerptResult],
        prompts: list[PromptGenerationResult],
        model_results: list[ModelResponseResult],
    ) -> None:
        self.original_core_extraction = original_core_extraction
        self.core_extraction = core_extraction
        self.contexts = list(contexts)
        self.prompts = list(prompts)
        self.model_results = list(model_results)

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        apply_model_results(
            self.core_extraction,
            self.model_results,
            flag_store=flag_store,
        )
        return SubLayerReport(
            name="Results",
            total_duration_ms=elapsed_ms(started_at),
            results=PartialSearchResult(
                original_core_extraction=self.original_core_extraction,
                core_extraction=self.core_extraction,
                candidate_excerpts=self.contexts,
                candidate_prompts=self.prompts,
                model_results=self.model_results,
            ),
            _extraction_status=_result_status(
                self.model_results,
                self.core_extraction.successful_extraction,
            ),
        )


def _has_technical_failure(results: list[ModelResponseResult]) -> bool:
    return any(
        result.decision == PartialSearchDecision.TECHNICAL_FAILURE
        for result in results
    )


def _result_status(
    results: list[ModelResponseResult],
    successful_extraction: bool,
) -> ExtractionStatus:
    if _has_technical_failure(results):
        return ExtractionStatus.UNRECOVERABLE_FAILURE
    if successful_extraction:
        return ExtractionStatus.SUCCESS
    return ExtractionStatus.RECOVERABLE_FAILURE


def apply_model_results(
    core_extraction,
    results: list[ModelResponseResult],
    flag_store: FlagStore | None = None,
):
    records = list(getattr(core_extraction.resolved_bundle, "records", []) or [])
    if not records:
        return core_extraction
    record = records[0]
    changed = False
    for result in results:
        values = _model_values_for_field(result.field_name, result.values)
        if result.decision != PartialSearchDecision.DATA_EXISTS or not values:
            continue
        candidate = _selected_candidate(core_extraction, result, values[0])
        if candidate is None:
            continue
        changed = (
            _patch_record_field(
                record,
                result.field_name,
                values,
                candidate,
                result,
                flag_store,
            )
            or changed
        )

    if not changed:
        return core_extraction

    _refresh_record_confidence(record)
    flags = [flag for item in records for flag in getattr(item, "flags", []) or []]
    core_extraction.resolved_bundle = ResolvedExtractionResult(
        records=records,
        stats=_resolved_stats(records),
        flags=flags,
    )
    core_extraction.result_bundle = decide_result(
        resolved_bundle=core_extraction.resolved_bundle
    )
    return core_extraction


def _match_key(value: str | None) -> str:
    return re.sub(r"[\W_]+", "", normalize_spaces(value)).casefold()


def _selected_candidate(core_extraction, result: ModelResponseResult, selected_value: str):
    exhibits = getattr(core_extraction.extraction_bundle, "exhibits", []) or []
    if not exhibits:
        return None
    attr = FIELD_CANDIDATE_ATTR.get(result.field_name)
    if not attr:
        return None
    candidates = list(getattr(exhibits[0], attr, []) or [])
    selected_key = _match_key(selected_value)
    if not selected_key:
        return None
    for candidate in candidates:
        if _match_key(candidate_value(candidate)) == selected_key:
            return candidate
    best_value = normalize_spaces(selected_value or "")
    for candidate in candidates:
        value = candidate_value(candidate)
        candidate_text = normalize_spaces(
            getattr(candidate, "region_text", "")
            or getattr(candidate, "expanded_evidence_text", "")
            or value
        )
        if best_value and (
            best_value.casefold() in value.casefold()
            or best_value.casefold() in candidate_text.casefold()
        ):
            return candidate
    return _source_block_for_review_value(core_extraction, result)


def _source_block_for_review_value(core_extraction, result: ModelResponseResult, selected_value: str = ""):
    value = normalize_spaces(selected_value or result.best_value or "")
    if not value:
        return None
    for block in list(getattr(core_extraction.structured_doc, "blocks", []) or []):
        block_text = normalize_spaces(getattr(block, "text", ""))
        if value.casefold() not in block_text.casefold():
            continue
        return type(
            "PartialSearchSource",
            (),
            {
                "source_kind": "block",
                "block_id": getattr(block, "block_id", None),
                "table_id": getattr(block, "table_id", None),
                "order": getattr(block, "order", None),
                "source_path": getattr(block, "source_path", None),
                "flags": [],
            },
        )()
    return None


def _review_recovery_flag(field_name: str, result: ModelResponseResult) -> Flag:
    return make_flag(
        name=FlagName.PARTIAL_SEARCH_SELECTED_VALUE,
        label="Model Selected",
        message="The configured model selected this value from unresolved candidates.",
        flag_type=FlagType.INFO,
        source_step="Results",
        details={"field": field_name},
    )


def _candidate_flags(candidate) -> list[Flag]:
    return list(getattr(candidate, "flags", []) or [])


def _patch_record_field(
    record,
    field_name: str,
    values: tuple[str, ...],
    candidate,
    result: ModelResponseResult,
    flag_store: FlagStore | None = None,
) -> bool:
    if not values:
        return False
    score = None
    source_path = getattr(candidate, "source_path", None)
    reasons = ["partial_search_selected_value"]
    recovery_flag = _review_recovery_flag(field_name, result)
    if flag_store is not None:
        flag_store.remove(FlagName.MODEL_REVIEWED.value, field_name)
        flag_store.append(field_name, recovery_flag)
    flags = [
        flag
        for flag in _candidate_flags(candidate)
        if getattr(flag, "name", "") != FlagName.MODEL_REVIEWED.value
    ]
    flags.append(recovery_flag)

    if field_name == "business_day_text":
        record.business_day_text.values = list(values)
        record.business_day_text.score = score
        record.business_day_text.source_kind = getattr(candidate, "source_kind", None)
        record.business_day_text.block_id = getattr(candidate, "block_id", None)
        record.business_day_text.table_id = getattr(candidate, "table_id", None)
        record.business_day_text.order = getattr(candidate, "order", None)
        record.business_day_text.source_path = source_path
        record.business_day_text.resolution_reasons = reasons
        record.business_day_text.flags = flags
        return True

    if field_name == "security_description":
        record.security_description.values = list(values)
        record.security_description.score = score
        record.security_description.source_kind = getattr(
            candidate, "source_kind", None
        )
        record.security_description.block_id = getattr(candidate, "block_id", None)
        record.security_description.table_id = getattr(candidate, "table_id", None)
        record.security_description.order = getattr(candidate, "order", None)
        record.security_description.source_path = source_path
        record.security_description.resolution_reasons = reasons
        record.security_description.flags = flags
        return True

    if field_name == "issuer_name":
        record.issuer_name.values = [values[0]]
        record.issuer_name.score = score
        record.issuer_name.source = source_path
        _apply_source_metadata(record.issuer_name, candidate)
        record.issuer_name.resolution_reasons = reasons
        record.issuer_name.flags = flags
        return True

    if field_name == "maturity_date":
        display_values = [
            display_value
            for display_value in (_maturity_display_value(value) for value in values)
            if display_value
        ]
        if not display_values:
            return False
        record.maturity_date.values = display_values
        record.maturity_date.score = score
        record.maturity_date.source_path = source_path
        _apply_source_metadata(record.maturity_date, candidate)
        record.maturity_date.precision = (
            "year_only"
            if all(re.fullmatch(r"(20\d{2}|21\d{2})", value) for value in values)
            else "full_date"
        )
        record.maturity_date.resolution_reasons = reasons
        record.maturity_date.flags = flags
        return True

    if field_name == "issue_size":
        record.issue_size.values = list(values)
        record.issue_size.score = score
        record.issue_size.source_path = source_path
        _apply_source_metadata(record.issue_size, candidate)
        record.issue_size.unscaled = _unscaled_amount(values[0])
        record.issue_size.currency = _currency_for(values[0])
        record.issue_size.resolution_reasons = reasons
        record.issue_size.flags = flags
        return True

    if field_name == "governing_law":
        record.governing_law.values = list(values)
        record.governing_law.score = score
        record.governing_law.source_path = source_path
        _apply_source_metadata(record.governing_law, candidate)
        record.governing_law.resolution_reasons = reasons
        record.governing_law.flags = flags
        return True

    return False


def _apply_source_metadata(field_object, candidate) -> None:
    field_object.source_kind = getattr(candidate, "source_kind", None)
    field_object.block_id = getattr(candidate, "block_id", None)
    field_object.table_id = getattr(candidate, "table_id", None)
    field_object.order = getattr(candidate, "order", None)


def _model_values_for_field(field_name: str, values: tuple[str, ...]) -> tuple[str, ...]:
    distinct = ordered_distinct_values(field_name, values)
    if _allows_multi_value(field_name):
        return distinct[: _max_multi_values(field_name)]
    return distinct[:1]


def _allows_multi_value(field_name: str) -> bool:
    return bool(
        get_field_definition(field_name)
        .get("resolution", {})
        .get("multi_value", {})
        .get("allowed", False)
    )


def _max_multi_values(field_name: str) -> int:
    try:
        return int(
            get_field_definition(field_name)
            .get("resolution", {})
            .get("multi_value", {})
            .get("max_values", 1)
            or 1
        )
    except (TypeError, ValueError):
        return 1


def _refresh_record_confidence(record) -> None:
    overall, reasons, flags = compute_overall_confidence(
        record.business_day_text,
        record.security_description,
        record.issuer_name,
        record.maturity_date.precision,
        record.maturity_date.score,
        record.identifiers,
        record.coupon_rate,
        record.issue_size,
        record.governing_law,
    )
    record.overall_confidence = overall
    record.confidence_reasons = reasons
    record.flags = [
        flag
        for flag in list(getattr(record, "flags", []) or [])
        if getattr(flag, "name", "") != "low_overall_confidence"
    ]
    record.flags.extend(flags)


def _resolved_stats(records: list[object]) -> dict:
    return {
        "record_count": len(records),
        "records_with_business_day": sum(
            1 for record in records if record.business_day_text.values
        ),
        "records_with_security": sum(
            1 for record in records if record.security_description.values
        ),
        "records_with_cusip": sum(1 for record in records if record.cusip.values),
        "records_with_isin": sum(1 for record in records if record.isin.values),
        "records_with_issuer": sum(
            1 for record in records if record.issuer_name.values
        ),
        "records_with_coupon": sum(
            1 for record in records if record.coupon_rate.values
        ),
        "records_with_maturity": sum(
            1 for record in records if record.maturity_date.precision is not None
        ),
        "records_with_full_maturity_date": sum(
            1 for record in records if record.maturity_date.precision == "full_date"
        ),
        "records_with_year_only_maturity": sum(
            1 for record in records if record.maturity_date.precision == "year_only"
        ),
        "records_with_issue_size": sum(
            1 for record in records if record.issue_size.unscaled is not None
        ),
        "records_with_governing_law": sum(
            1 for record in records if record.governing_law.values
        ),
        "high_confidence_count": sum(
            1 for record in records if record.overall_confidence >= 0.6
        ),
        "low_confidence_count": sum(
            1 for record in records if record.overall_confidence < 0.6
        ),
    }
