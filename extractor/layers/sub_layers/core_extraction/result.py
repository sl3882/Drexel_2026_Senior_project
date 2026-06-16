from __future__ import annotations

from dataclasses import dataclass, field

from extractor.runtime.config import (
    get_field_definition_map,
    get_required_profile_fields,
)
from extractor.lib.flags import (
    Flag,
    FlagName,
    FlagStore,
    FlagType,
    make_flag,
)
from extractor.lib.flow_manager import SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedExtractionResult,
)

SUCCESSFUL_EXTRACTION = "successful_extraction"
MANUAL_REVIEW = "manual_review"


@dataclass
class FieldStatusRow:
    field: str
    required: bool
    found: bool
    multi_candidate: bool
    status: str
    score: float | None
    flags: list[object] = field(default_factory=list)
    manual_review_flagged: bool = False
    warning_flagged: bool = False
    causes_failure: bool = False


@dataclass
class ResultRecord:
    resolved_record: object | None
    decision: str
    general_flags: list[object] = field(default_factory=list)
    field_status: list[FieldStatusRow] = field(default_factory=list)


class ResultSubLayer(SubLayer):
    name = "Result"

    def __init__(self, resolved_bundle: ResolvedExtractionResult) -> None:
        self.resolved_bundle = resolved_bundle

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        result_bundle = decide_result(resolved_bundle=self.resolved_bundle)
        _store_result_flags(result_bundle, flag_store)
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=result_bundle,
            _extraction_status=_status_from_result_bundle(result_bundle),
        )


def _status_from_result_bundle(result_bundle: ResultBundle) -> ExtractionStatus:
    if result_bundle.successful_records and not result_bundle.manual_review_records:
        return ExtractionStatus.SUCCESS
    return ExtractionStatus.RECOVERABLE_FAILURE


def _store_result_flags(result_bundle: "ResultBundle", flag_store: FlagStore) -> None:
    records = [
        *list(getattr(result_bundle, "successful_records", []) or []),
        *list(getattr(result_bundle, "manual_review_records", []) or []),
    ]
    for record in records:
        for flag in list(getattr(record, "general_flags", []) or []):
            _append_flag_by_scope(flag_store, flag)


def _append_flag_by_scope(flag_store: FlagStore, flag: Flag) -> None:
    field_name = _flag_field(flag)
    if field_name:
        flag_store.append(field_name, flag)
    else:
        flag_store.append_general(flag)


def _flag_field(flag: Flag) -> str:
    details = getattr(flag, "details", {}) or {}
    if isinstance(details, dict):
        return str(details.get("field", "") or details.get("field_name", "") or "")
    return ""


def is_field_found(resolved, field_name: str) -> bool:
    if field_name == "business_day_text":
        return bool(resolved.business_day_text.values)
    if field_name == "security_description":
        return bool(resolved.security_description.values)
    if field_name == "issuer_name":
        return bool(resolved.issuer_name.values)
    if field_name == "coupon_rate":
        return bool(resolved.coupon_rate.values)
    if field_name == "maturity_date":
        return bool(resolved.maturity_date.values)
    if field_name == "issue_size":
        return bool(resolved.issue_size.values)
    if field_name == "governing_law":
        return bool(resolved.governing_law.values)
    if field_name == "cusip":
        return bool(resolved.cusip.values)
    if field_name == "isin":
        return bool(resolved.isin.values)
    if field_name == "exhibit_description":
        return bool(resolved.exhibit_description)
    return False


def is_field_multi_candidate(resolved, field_name: str) -> bool:
    return False


def resolved_field_object(resolved, field_name: str):
    if field_name == "business_day_text":
        return resolved.business_day_text
    if field_name == "security_description":
        return resolved.security_description
    if field_name == "issuer_name":
        return resolved.issuer_name
    if field_name == "coupon_rate":
        return resolved.coupon_rate
    if field_name == "maturity_date":
        return resolved.maturity_date
    if field_name == "issue_size":
        return resolved.issue_size
    if field_name == "governing_law":
        return resolved.governing_law
    if field_name == "cusip":
        return resolved.cusip
    if field_name == "isin":
        return resolved.isin
    return None


def field_score(resolved, field_name: str):
    if field_name == "business_day_text":
        return resolved.business_day_text.score
    if field_name == "security_description":
        return resolved.security_description.score
    if field_name == "issuer_name":
        return resolved.issuer_name.score
    if field_name == "coupon_rate":
        return resolved.coupon_rate.score
    if field_name == "maturity_date":
        return resolved.maturity_date.score
    if field_name == "issue_size":
        return resolved.issue_size.score
    if field_name == "governing_law":
        return resolved.governing_law.score
    if field_name == "cusip":
        return resolved.cusip.score
    if field_name == "isin":
        return resolved.isin.score
    return None


def _flag_details(flag: object) -> dict:
    details = getattr(flag, "details", {}) or {}
    return details if isinstance(details, dict) else {}


def _dedupe_flags(flags: list[object]) -> list[object]:
    deduped: list[object] = []
    seen: set[tuple[str, str]] = set()
    for flag in flags:
        key = (
            str(getattr(flag, "name", "")),
            str(getattr(flag, "label", "")),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(flag)
    return deduped


def field_related_global_flags(resolved, field_name: str) -> list[object]:
    return [
        flag
        for flag in global_flags_for_resolved_record(resolved)
        if _flag_details(flag).get("field") == field_name
    ]


def build_field_status(resolved) -> list[FieldStatusRow]:
    rows: list[FieldStatusRow] = []
    required_fields = set(get_required_profile_fields())
    for field_name, field_definition in get_field_definition_map().items():
        field_object = resolved_field_object(resolved, field_name)
        field_flags = _dedupe_flags(
            [
                *list(getattr(field_object, "flags", []) or []),
                *field_related_global_flags(resolved, field_name),
            ]
        )
        found = is_field_found(resolved, field_name)
        multi_candidate = is_field_multi_candidate(resolved, field_name)
        required = field_name in required_fields
        manual_review_flagged = has_manual_review_flag(field_flags)
        warning_flagged = has_warning_flag(field_flags)
        rows.append(
            FieldStatusRow(
                field=field_name,
                required=required,
                found=found,
                multi_candidate=multi_candidate,
                status=(
                    "multi_candidate"
                    if multi_candidate
                    else ("found" if found else "missing")
                ),
                score=field_score(resolved, field_name),
                flags=field_flags,
                manual_review_flagged=manual_review_flagged,
                warning_flagged=warning_flagged,
                causes_failure=bool(
                    manual_review_flagged
                    or (
                        not found
                        and field_name in required_fields
                    )
                ),
            )
        )
    return rows


def _missing_identifier_warning(resolved) -> Flag | None:
    if is_field_found(resolved, "cusip") or is_field_found(resolved, "isin"):
        return None
    return make_flag(
        name=FlagName.BOTH_IDENTIFIERS_MISSING,
        label="CUSIP/ISIN missing",
        message="Both CUSIP and ISIN are missing. This does not block extraction acceptance.",
        flag_type=FlagType.WARNING,
        source_step="Result",
        details={"related_fields": ["cusip", "isin"]},
    )


@dataclass
class ResultBundle:
    successful_records: list[ResultRecord]
    manual_review_records: list[ResultRecord]
    stats: dict
    failed_stage: str = ""


def _result_flag(
    name: str,
    label: str,
    message: str,
    source_step: str,
    details: dict | None = None,
) -> Flag:
    return make_flag(
        name=name,
        label=label,
        message=message,
        flag_type=FlagType.MANUAL_REVIEW,
        source_step=source_step,
        details=details or {},
    )


def has_blocking_field_status(field_status: list[FieldStatusRow]) -> bool:
    return any(row.causes_failure for row in field_status)


def global_flags_for_resolved_record(resolved) -> list[object]:
    return list(getattr(resolved, "flags", []) or [])


def _flag_type_value(flag: object) -> str:
    flag_type = getattr(flag, "type", "")
    return getattr(flag_type, "value", flag_type)


def has_manual_review_flag(flags: list[object]) -> bool:
    return any(_flag_type_value(flag) == FlagType.MANUAL_REVIEW.value for flag in flags)


def has_warning_flag(flags: list[object]) -> bool:
    return any(_flag_type_value(flag) == FlagType.WARNING.value for flag in flags)


def failed_stage_for_flags(flags: list[object]) -> str:
    for flag in flags:
        if _flag_type_value(flag) == FlagType.MANUAL_REVIEW.value:
            return "Result"
    return ""


def decide_result(*, resolved_bundle=None) -> ResultBundle:
    successful_records: list[ResultRecord] = []
    manual_review_records: list[ResultRecord] = []
    failed_stage = ""

    for resolved in resolved_bundle.records if resolved_bundle is not None else []:
        field_status = build_field_status(resolved)
        global_flags = global_flags_for_resolved_record(resolved)
        identifier_warning = _missing_identifier_warning(resolved)
        if identifier_warning is not None:
            global_flags = _dedupe_flags([*global_flags, identifier_warning])
        has_manual_review = has_manual_review_flag(
            global_flags
        ) or has_blocking_field_status(field_status)
        result_record = ResultRecord(
            resolved_record=resolved,
            decision=MANUAL_REVIEW if has_manual_review else SUCCESSFUL_EXTRACTION,
            general_flags=global_flags,
            field_status=field_status,
        )
        if has_manual_review:
            manual_review_records.append(result_record)
        else:
            successful_records.append(result_record)
        failed_stage = failed_stage or failed_stage_for_flags(global_flags)
        if has_blocking_field_status(field_status):
            failed_stage = failed_stage or "Resolve Fields"

    if not manual_review_records and not successful_records:
        no_record_flag = _result_flag(
            name="no_record_produced",
            label="No record produced",
            message="No resolved extraction record was produced.",
            source_step="Resolve Fields",
        )
        manual_review_records.append(
            ResultRecord(
                resolved_record=None,
                decision=MANUAL_REVIEW,
                general_flags=[no_record_flag],
                field_status=[],
            )
        )

    successful_extraction = bool(successful_records) and not manual_review_records

    return ResultBundle(
        successful_records=successful_records,
        manual_review_records=manual_review_records,
        stats={
            "successful_extraction": successful_extraction,
            "manual_review_required": bool(manual_review_records),
            "failed_stage": "" if successful_extraction else (failed_stage or "Resolve Fields"),
        },
        failed_stage="" if successful_extraction else (failed_stage or "Resolve Fields"),
    )

