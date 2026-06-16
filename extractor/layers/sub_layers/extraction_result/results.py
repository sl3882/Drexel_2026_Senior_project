from __future__ import annotations

from dataclasses import dataclass, field

from extractor.runtime.config import get_field_definition_map
from extractor.text.field_value_cleanup import dedupe_governing_law_values
from extractor.lib.flags import Flag, FlagStore
from extractor.lib.flow_manager import SubLayer
from extractor.text.normalization import normalize_spaces
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.state.extraction import latest_core_extraction_view
from extractor.layers.partial_search import CoreExtractionView
from extractor.layers.sub_layers.core_extraction.result import (
    resolved_field_object,
)
from extractor.layers.sub_layers.extraction_result.rule_check import (
    RuleCheckRow,
)
from extractor.layers.sub_layers.extraction_result.final_security_bundles import (
    FinalSecurityBundlesResult,
)


@dataclass
class ExtractionResultFieldRow:
    field: str
    values: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)


@dataclass
class ExtractionResultLayerResult:
    core_extraction: CoreExtractionView | None
    rule_checks: list[RuleCheckRow] = field(default_factory=list)
    result_rows: list[ExtractionResultFieldRow] = field(default_factory=list)
    general_flags: list[Flag] = field(default_factory=list)

    @property
    def successful_extraction(self) -> bool:
        field_flags = [
            flag
            for row in self.result_rows
            for flag in list(getattr(row, "flags", []) or [])
        ]
        return not any(
            bool(getattr(row, "causes_failure", False))
            for row in self.rule_checks
        ) and not (
            _has_manual_review_flag(self.general_flags)
            or _has_manual_review_flag(field_flags)
        )


class ExtractionResultResultsSubLayer(SubLayer):
    name = "Results"

    def __init__(
        self,
        rule_checks: list[RuleCheckRow],
        final_security_bundles: FinalSecurityBundlesResult | None = None,
    ) -> None:
        self.rule_checks = list(rule_checks)
        self.final_security_bundles = final_security_bundles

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
        result = ExtractionResultLayerResult(
            core_extraction=core_extraction,
            rule_checks=self.rule_checks,
            result_rows=_build_result_rows(
                core_extraction,
                single_extraction_report.flag_store.by_field(),
                self.final_security_bundles,
            ),
            general_flags=single_extraction_report.flag_store.general_flags(),
        )
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=result,
            _extraction_status=(
                ExtractionStatus.SUCCESS
                if result.successful_extraction
                else ExtractionStatus.UNRECOVERABLE_FAILURE
            ),
        )


def _build_result_rows(
    core_extraction,
    flags_by_field: dict[str, list[Flag]],
    final_security_bundles: FinalSecurityBundlesResult | None = None,
) -> list[ExtractionResultFieldRow]:
    records = list(
        getattr(getattr(core_extraction, "resolved_bundle", None), "records", []) or []
    )
    resolved = records[0] if records else None
    rows: list[ExtractionResultFieldRow] = []
    for field_name in get_field_definition_map():
        field_object = resolved_field_object(resolved, field_name) if resolved else None
        rows.append(
            ExtractionResultFieldRow(
                field=field_name,
                values=_final_field_values(
                    field_name,
                    field_object,
                    final_security_bundles,
                ),
                flags=list(flags_by_field.get(field_name, []) or []),
            )
        )
    return rows


def _final_field_values(
    field_name: str,
    field_object,
    final_security_bundles: FinalSecurityBundlesResult | None,
) -> list[str]:
    bundle_values = _bundle_field_values(field_name, final_security_bundles)
    if bundle_values:
        return bundle_values
    values = _field_values(field_object)
    if field_name == "governing_law":
        return dedupe_governing_law_values(values)
    return values


def _bundle_field_values(
    field_name: str,
    final_security_bundles: FinalSecurityBundlesResult | None,
) -> list[str]:
    if field_name not in {"security_description", "coupon_rate", "maturity_date"}:
        return []
    values: list[str] = []
    records = list(getattr(final_security_bundles, "records", []) or [])
    for record in records:
        for bundle in list(getattr(record, "bundles", []) or []):
            attr_name = (
                "security_description"
                if field_name == "security_description"
                else field_name
            )
            value = getattr(bundle, attr_name, "")
            clean = normalize_spaces(str(value))
            if clean and clean not in values:
                values.append(clean)
    return values


def _field_values(field_object) -> list[str]:
    values = [
        normalize_spaces(str(value))
        for value in list(getattr(field_object, "values", []) or [])
        if normalize_spaces(str(value))
    ]
    if values:
        return values
    value = normalize_spaces(str(getattr(field_object, "value", "") or ""))
    return [value] if value else []


def _has_manual_review_flag(flags: list[Flag]) -> bool:
    return any(_flag_type_value(flag) == "manual_review" for flag in flags)


def _flag_type_value(flag: Flag) -> str:
    flag_type = getattr(flag, "type", "")
    return str(getattr(flag_type, "value", flag_type))

