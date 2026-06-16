from __future__ import annotations

from dataclasses import dataclass, field

from extractor.runtime.config import (
    get_field_definition_map,
    get_merged_extraction_profile,
    load_accuracy_check_configs,
)
from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckDecision,
)
from extractor.layers.sub_layers.core_extraction.result import resolved_field_object
from extractor.lib.flags import Flag, FlagName, FlagStore, FlagType, make_flag
from extractor.lib.flow_manager import LayerName, SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.state.extraction import (
    latest_accuracy_check_result,
    latest_core_extraction_view,
)
from extractor.layers.sub_layers.reference_mapping.results import (
    ReferenceMappingResult,
)


@dataclass
class RuleCheckRow:
    field: str
    required_for_acceptance: bool
    found: bool
    accuracy_check_required: bool
    model_reviewed: bool
    causes_failure: bool = False
    flags: list[Flag] = field(default_factory=list)


@dataclass
class RuleCheckResult:
    rows: list[RuleCheckRow] = field(default_factory=list)


class ExtractionResultRuleCheckSubLayer(SubLayer):
    name = "Rule Check"

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        try:
            core_extraction = latest_core_extraction_view(single_extraction_report)
        except ValueError:
            core_extraction = None
        reference_mapping_flags = _reference_mapping_flags(
            single_extraction_report,
        )
        for field_name, flag in reference_mapping_flags:
            flag_store.append(field_name, flag)
        identifier_warning = _missing_identifier_warning_from_core(core_extraction)
        if identifier_warning is not None:
            flag_store.append_general(identifier_warning)
        rule_checks = run_extraction_result_rule_check(
            core_extraction,
            accuracy_check_result=latest_accuracy_check_result(single_extraction_report),
        )
        for row in rule_checks:
            flag_store.extend(row.field, row.flags)
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=RuleCheckResult(rows=rule_checks),
            _extraction_status=(
                ExtractionStatus.SUCCESS
                if _rule_check_success(rule_checks, reference_mapping_flags)
                else ExtractionStatus.UNRECOVERABLE_FAILURE
            ),
        )


def run_extraction_result_rule_check(
    core_extraction,
    accuracy_check_result=None,
) -> list[RuleCheckRow]:
    reviewed_fields = _model_reviewed_fields(accuracy_check_result)
    profile = get_merged_extraction_profile()
    required_fields = set(profile.required_fields)
    records = list(getattr(getattr(core_extraction, "resolved_bundle", None), "records", []) or [])
    resolved = records[0] if records else None
    accuracy_configs = load_accuracy_check_configs()
    checks: list[RuleCheckRow] = []
    for field_name, definition in get_field_definition_map().items():
        field_object = resolved_field_object(resolved, field_name) if resolved else None
        found = bool(list(getattr(field_object, "values", []) or []))
        config = accuracy_configs.get(field_name, {})
        accuracy_required = bool(config.get("accuracy_check_required", False))
        model_reviewed = field_name in reviewed_fields or _field_is_model_selected(
            field_object
        )
        flags = []
        if field_name in required_fields and not found:
            flags.append(_missing_required_field_flag(field_name))
        if _accuracy_check_missing(
            field_object,
            found=found,
            model_reviewed=model_reviewed,
            config=config,
        ):
            flags.append(_accuracy_check_not_run_flag(field_name))
        causes_failure = (
            (field_name in required_fields and not found)
            or _has_manual_review_flag(flags)
        )
        checks.append(
            RuleCheckRow(
                field=field_name,
                required_for_acceptance=field_name in required_fields,
                found=found,
                accuracy_check_required=accuracy_required,
                model_reviewed=model_reviewed,
                causes_failure=causes_failure,
                flags=flags,
            )
        )
    return checks


def _rule_check_success(
    rule_checks: list[RuleCheckRow],
    reference_mapping_flags: list[tuple[str, Flag]],
) -> bool:
    if reference_mapping_flags:
        return False
    return not any(row.causes_failure for row in rule_checks)


def _model_reviewed_fields(accuracy_check_result) -> set[str]:
    reviewed: set[str] = set()
    for result in list(
        getattr(accuracy_check_result, "accuracy_check_results", []) or []
    ):
        if getattr(result, "decision", "") in {
            AccuracyCheckDecision.VALID,
            AccuracyCheckDecision.VALID.value,
        }:
            reviewed.add(str(getattr(result, "field_name", "")))
    return {field for field in reviewed if field}


def _field_is_model_selected(field_object) -> bool:
    if field_object is None:
        return False
    if FlagName.PARTIAL_SEARCH_SELECTED_VALUE.value in list(
        getattr(field_object, "resolution_reasons", []) or []
    ):
        return True
    return any(
        getattr(flag, "name", "") == FlagName.PARTIAL_SEARCH_SELECTED_VALUE.value
        for flag in list(getattr(field_object, "flags", []) or [])
    )


def _accuracy_check_missing(
    field_object,
    *,
    found: bool,
    model_reviewed: bool,
    config: dict,
) -> bool:
    if not found or model_reviewed:
        return False
    if not _accuracy_check_needed(field_object, config):
        return False
    return True


def _accuracy_check_needed(field_object, config: dict) -> bool:
    required = bool(config.get("accuracy_check_required", False))
    minimum = config.get("minimum_score_without_check", None)
    score_gate_failed = _score_gate_failed(field_object, minimum)
    if required:
        return minimum is None or score_gate_failed
    return score_gate_failed


def _score_gate_failed(field_object, minimum) -> bool:
    if minimum is None:
        return False
    score = _field_object_score(field_object)
    return score is None or float(score or 0.0) < float(minimum)


def _field_object_score(field_object):
    if field_object is None:
        return None
    return getattr(field_object, "score", None)


def _missing_required_field_flag(field_name: str) -> Flag:
    return make_flag(
        name=FlagName.MISSING_REQUIRED_FIELD,
        label="Missing required field",
        message="The active extraction profile requires this field.",
        flag_type=FlagType.MANUAL_REVIEW,
        source_step="Rule Check",
        details={"field": field_name},
    )


def _accuracy_check_not_run_flag(field_name: str) -> Flag:
    return make_flag(
        name=FlagName.ACCURACY_CHECK_NOT_RUN,
        label="Accuracy check not run",
        message="The field rules require model accuracy review before final acceptance.",
        flag_type=FlagType.MANUAL_REVIEW,
        source_step="Rule Check",
        details={"field": field_name},
    )


def _missing_identifier_warning(resolved) -> Flag | None:
    if _field_found(resolved, "cusip") or _field_found(resolved, "isin"):
        return None
    return make_flag(
        name=FlagName.BOTH_IDENTIFIERS_MISSING,
        label="CUSIP/ISIN missing",
        message="Both CUSIP and ISIN are missing. This does not block extraction acceptance.",
        flag_type=FlagType.WARNING,
        source_step="Rule Check",
        details={"related_fields": ["cusip", "isin"]},
    )


def _missing_identifier_warning_from_core(core_extraction) -> Flag | None:
    records = list(
        getattr(getattr(core_extraction, "resolved_bundle", None), "records", []) or []
    )
    resolved = records[0] if records else None
    return _missing_identifier_warning(resolved)


def _field_found(resolved, field_name: str) -> bool:
    if resolved is None:
        return False
    field_object = resolved_field_object(resolved, field_name)
    return bool(list(getattr(field_object, "values", []) or []))


def _reference_mapping_flags(
    single_extraction_report: SingleExtractionReport,
) -> list[tuple[str, Flag]]:
    required_mappings = get_merged_extraction_profile().required_reference_mappings
    if not required_mappings:
        return []
    reference_mapping_result = _reference_mapping_result(single_extraction_report)
    if reference_mapping_result is None:
        return [
            (_field_for_mapping(mapping_name), _reference_mapping_not_run_flag(mapping_name))
            for mapping_name in required_mappings
        ]
    flags: list[tuple[str, Flag]] = []
    for mapping_name in required_mappings:
        if _mapping_successful(mapping_name, reference_mapping_result):
            continue
        if _mapping_unverified(mapping_name, reference_mapping_result):
            flags.append(
                (
                    _field_for_mapping(mapping_name),
                    _reference_mapping_unverified_flag(mapping_name),
                )
            )
            continue
        flags.append(
            (
                _field_for_mapping(mapping_name),
                _reference_mapping_failed_flag(mapping_name),
            )
        )
    return flags


def _reference_mapping_result(
    single_extraction_report: SingleExtractionReport,
) -> ReferenceMappingResult | None:
    reference_mapping_report = single_extraction_report.get_layer_report(
        LayerName.REFERENCE_MAPPING
    )
    if reference_mapping_report is None:
        return None
    results_report = reference_mapping_report.get_sublayer_report("Results")
    if results_report is None:
        return None
    result = getattr(results_report, "results", None)
    return result if isinstance(result, ReferenceMappingResult) else None


def _mapping_successful(
    mapping_name: str,
    result: ReferenceMappingResult,
) -> bool:
    if mapping_name == "calendar_mapping":
        return result.calendar_mapping.mapped
    if mapping_name == "governing_law_mapping":
        return result.governing_law_mapping.mapped
    return False


def _mapping_unverified(
    mapping_name: str,
    result: ReferenceMappingResult,
) -> bool:
    return result.mapping_unverified(mapping_name)


def _field_for_mapping(mapping_name: str) -> str:
    if mapping_name == "governing_law_mapping":
        return "governing_law"
    return "business_day_text"


def _reference_mapping_not_run_flag(mapping_name: str) -> Flag:
    return make_flag(
        name=FlagName.REFERENCE_MAPPING_NOT_RUN,
        label="Reference mapping not run",
        message="Reference mapping is required before final acceptance but did not run.",
        flag_type=FlagType.MANUAL_REVIEW,
        source_step="Rule Check",
        details={"field": _field_for_mapping(mapping_name), "mapping": mapping_name},
    )


def _reference_mapping_failed_flag(mapping_name: str) -> Flag:
    return make_flag(
        name=FlagName.REFERENCE_MAPPING_FAILED,
        label="Reference mapping incomplete",
        message="A required reference mapping did not produce a configured mapped code.",
        flag_type=FlagType.MANUAL_REVIEW,
        source_step="Rule Check",
        details={"field": _field_for_mapping(mapping_name), "mapping": mapping_name},
    )


def _reference_mapping_unverified_flag(mapping_name: str) -> Flag:
    return make_flag(
        name=FlagName.REFERENCE_MAPPING_UNVERIFIED,
        label="Reference mapping not model verified",
        message=(
            "Reference mapping found configured value(s), but no model selected or "
            "verified them."
        ),
        flag_type=FlagType.MANUAL_REVIEW,
        source_step="Rule Check",
        details={"field": _field_for_mapping(mapping_name), "mapping": mapping_name},
    )


def _has_manual_review_flag(flags: list[Flag]) -> bool:
    return any(_flag_type_value(flag) == FlagType.MANUAL_REVIEW.value for flag in flags)


def _flag_type_value(flag: Flag) -> str:
    flag_type = getattr(flag, "type", "")
    return str(getattr(flag_type, "value", flag_type))

