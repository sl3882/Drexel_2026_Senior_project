from __future__ import annotations

import copy
from dataclasses import dataclass, field
import re

from extractor.lib.flags import FlagStore
from extractor.lib.flow_manager import SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.text.value_identity import ordered_distinct_values
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedExtractionResult,
    _maturity_display_value,
    compute_overall_confidence,
)
from extractor.layers.sub_layers.core_extraction.resolve_security_bundles import (
    SecurityBundle,
    SecurityBundleResolutionResult,
)

_COUPON_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_YEAR_ONLY_RE = re.compile(r"(20\d{2}|21\d{2})")
_YEAR_RE = re.compile(r"\b(20\d{2}|21\d{2})\b")


@dataclass
class BundleGapRecord:
    exhibit_no: str
    bundle_count: int
    updated_fields: list[str] = field(default_factory=list)
    unresolved_bundle_fields: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class BundleGapSearchResult:
    bundle_resolution: SecurityBundleResolutionResult
    resolved_bundle: ResolvedExtractionResult
    records: list[BundleGapRecord] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


class BundleGapSearchSubLayer(SubLayer):
    name = "Bundle Gap Search"

    def __init__(
        self,
        bundle_resolution: SecurityBundleResolutionResult,
        resolved_bundle: ResolvedExtractionResult,
    ) -> None:
        self.bundle_resolution = bundle_resolution
        self.resolved_bundle = resolved_bundle

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        result = apply_security_bundle_values(
            self.bundle_resolution,
            self.resolved_bundle,
        )
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=result,
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def apply_security_bundle_values(
    bundle_resolution: SecurityBundleResolutionResult,
    resolved_bundle: ResolvedExtractionResult,
) -> BundleGapSearchResult:
    updated = copy.deepcopy(resolved_bundle)
    records_by_exhibit = {
        record.exhibit_no: record for record in list(updated.records or [])
    }
    gap_records: list[BundleGapRecord] = []
    for bundle_record in bundle_resolution.records:
        resolved_record = records_by_exhibit.get(bundle_record.exhibit_no)
        if resolved_record is None:
            continue
        updated_fields = _apply_bundles_to_record(
            resolved_record,
            bundle_record.bundles,
        )
        gap_records.append(
            BundleGapRecord(
                exhibit_no=bundle_record.exhibit_no,
                bundle_count=len(bundle_record.bundles),
                updated_fields=updated_fields,
                unresolved_bundle_fields=_unresolved_bundle_fields(
                    bundle_record.bundles
                ),
            )
        )
        if updated_fields:
            _refresh_record_confidence(resolved_record)
    updated.flags = [flag for record in updated.records for flag in record.flags]
    updated.stats = _resolved_stats(updated.records)
    return BundleGapSearchResult(
        bundle_resolution=bundle_resolution,
        resolved_bundle=updated,
        records=gap_records,
        stats={
            "record_count": len(gap_records),
            "bundle_count": sum(record.bundle_count for record in gap_records),
            "records_with_updates": sum(1 for record in gap_records if record.updated_fields),
        },
    )


def _apply_bundles_to_record(record, bundles: list[SecurityBundle]) -> list[str]:
    if not bundles:
        return []
    updated_fields: list[str] = []

    security_values = [bundle.security_description for bundle in bundles]
    if _patch_security(record, security_values):
        updated_fields.append("security_description")

    coupon_values = [value for value in (bundle.coupon_rate for bundle in bundles) if value]
    if _patch_coupon(record, coupon_values):
        updated_fields.append("coupon_rate")

    maturity_values = [value for value in (bundle.maturity for bundle in bundles) if value]
    if _patch_maturity(record, maturity_values):
        updated_fields.append("maturity_date")

    return updated_fields


def _patch_security(record, values: list[str]) -> bool:
    distinct = list(ordered_distinct_values("security_description", values))
    if not distinct:
        return False
    existing = list(
        ordered_distinct_values(
            "security_description",
            list(record.security_description.values or []),
        )
    )
    if distinct == existing:
        return False
    record.security_description.values = distinct
    record.security_description.resolution_reasons = _append_reason(
        record.security_description.resolution_reasons,
        "security_bundle_resolution",
    )
    return True


def _patch_coupon(record, values: list[str]) -> bool:
    numeric_values: list[float] = []
    proposed = list(ordered_distinct_values("coupon_rate", values))
    if not proposed:
        return False
    for value in proposed:
        match = _COUPON_NUMBER_RE.search(value)
        if match:
            numeric_values.append(float(match.group(0)))
    if not numeric_values:
        return False
    existing = list(
        ordered_distinct_values(
            "coupon_rate",
            [f"{value}%" for value in list(record.coupon_rate.values or [])],
        )
    )
    if proposed == existing:
        return False
    record.coupon_rate.values = numeric_values
    record.coupon_rate.resolution_reasons = _append_reason(
        record.coupon_rate.resolution_reasons,
        "security_bundle_resolution",
    )
    return True


def _patch_maturity(record, values: list[str]) -> bool:
    distinct = _best_maturity_values_by_year(values)
    if not distinct:
        return False
    existing = _best_maturity_values_by_year(list(record.maturity_date.values or []))
    if distinct == existing:
        return False
    record.maturity_date.values = distinct
    record.maturity_date.precision = (
        "full_date"
        if any(not _YEAR_ONLY_RE.fullmatch(value) for value in distinct)
        else "year_only"
    )
    record.maturity_date.resolution_reasons = _append_reason(
        record.maturity_date.resolution_reasons,
        "security_bundle_resolution",
    )
    return True


def _best_maturity_values_by_year(values: list[str]) -> list[str]:
    by_year: dict[str, str] = {}
    order: list[str] = []
    for raw_value in values:
        value = _maturity_display_value(raw_value)
        if not value:
            continue
        year = _year_for_maturity(value)
        if not year:
            continue
        if year not in by_year:
            order.append(year)
            by_year[year] = value
            continue
        if _is_full_date(value) and not _is_full_date(by_year[year]):
            by_year[year] = value
    return [by_year[year] for year in order]


def _year_for_maturity(value: str) -> str | None:
    match = _YEAR_RE.search(value)
    return match.group(1) if match else None


def _is_full_date(value: str) -> bool:
    return bool(not _YEAR_ONLY_RE.fullmatch(value))


def _unresolved_bundle_fields(bundles: list[SecurityBundle]) -> dict[str, list[str]]:
    unresolved: dict[str, list[str]] = {}
    for bundle in bundles:
        missing = []
        if not bundle.coupon_rate:
            missing.append("coupon_rate")
        if not bundle.maturity:
            missing.append("maturity_date")
        if missing:
            unresolved[bundle.security_description] = missing
    return unresolved


def _append_reason(reasons: list[str], reason: str) -> list[str]:
    values = list(reasons or [])
    if reason not in values:
        values.append(reason)
    return values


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
