from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Optional

from extractor.runtime.config import (
    RuntimeConfig,
    get_compiled_field_normalization_rules,
    get_compiled_field_value_regexes,
    get_field_definition,
    get_field_definition_map,
    get_field_scoring_policy,
    get_required_profile_fields,
    get_shared_setting,
    load_reference_mapping_config,
    use_runtime_config,
)
from extractor.text.normalization import clean_text_encoding, normalize_spaces

from extractor.lib.flags import Flag, FlagName, FlagStore, FlagType, make_flag
from extractor.lib.flow_manager import SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.core_extraction.extract_candidates import (
    ExtractionBundle,
)
from extractor.layers.sub_layers.core_extraction.resolved_models import (
    ResolvedBusinessDay,
    ResolvedCoupon,
    ResolvedCusip,
    ResolvedExtractionRecord,
    ResolvedExtractionResult,
    ResolvedGoverningLaw,
    ResolvedIdentifiers,
    ResolvedIsin,
    ResolvedIssuer,
    ResolvedIssueSize,
    ResolvedMaturity,
    ResolvedSecurity,
)
from extractor.layers.sub_layers.core_extraction.resolution_identity import (
    _candidate_region,
    _candidate_value,
    _coupon_identity_key,
    _field_identity_key,
    _has_reason,
    _issue_size_identity_key,
    _mapped_business_day_locations,
    _maturity_identity_key,
    _security_identity_key,
    _security_rate_year_key,
)
from extractor.layers.sub_layers.core_extraction.resolution_selection import (
    _allows_multi_value,
    _best_candidate,
    _best_rejected_candidate,
    _candidate_has_manual_review_flag,
    _distinct_candidates,
    _distinct_issue_size_candidates,
    _max_multi_values,
    _minimum_score_for,
    _missing_reasons,
    _multi_value_config,
    _passes_field_value_constraints,
    _passes_issue_size_amount_floor,
    _sort_key,
    _sort_metadata,
    _source_rank,
    _strong_candidates,
    _strong_score_for,
    _usable_candidates,
)
from extractor.layers.sub_layers.core_extraction.resolution_values import (
    _BUSINESS_DAY_START_RE,
    _SENTENCE_ABBREVIATIONS,
    _compact_identifier,
    _currency_for,
    _extract_business_day_value,
    _extract_definition_clause,
    _extract_value,
    _format_cusip,
    _is_clean_issuer_candidate_value,
    _is_invalid_cusip_isin_overlap,
    _maturity_display_value,
    _normalize_maturity_date,
    _normalize_value,
    _normalized_identifier_value,
    _period_ends_abbreviation,
    _trim_definition_clause,
    _unscaled_amount,
    _with_delegated_legal_holiday_definition,
)
from extractor.layers.sub_layers.core_extraction.resolution_flags import (
    _candidate_flags,
    _field_display_name,
    _multiple_high_score_security_resolution,
    _resolution_reasons,
    _resolved_candidate_flags,
    _selected_flags,
    _too_many_high_score_coupon_resolution,
    _too_many_high_score_issue_size_resolution,
    _too_many_high_score_maturity_resolution,
    _top_score_tie_warning,
)
from extractor.layers.sub_layers.core_extraction.resolution_confidence import (
    _average_found_scores,
    _optional_confidence_items,
    _required_confidence_items,
    _score_or_zero,
    compute_overall_confidence,
)

_NUMERIC_TEXT_RE = re.compile(r"[^\d.]")
_YEAR_ONLY_RE = re.compile(r"(20\d{2}|21\d{2})")


def _best_candidate(field_name: str, candidates: list):
    usable = [
        candidate
        for candidate in candidates
        if float(getattr(candidate, "score", 0.0) or 0.0)
        >= _minimum_score_for(field_name)
        and _passes_field_value_constraints(field_name, candidate)
    ]
    if not usable:
        return None
    strong_unflagged = [
        candidate
        for candidate in usable
        if float(getattr(candidate, "score", 0.0) or 0.0)
        >= _strong_score_for(field_name)
        and not _candidate_has_manual_review_flag(candidate)
    ]
    if strong_unflagged:
        return sorted(
            strong_unflagged, key=lambda item: _sort_key(field_name, item), reverse=True
        )[0]
    return sorted(usable, key=lambda item: _sort_key(field_name, item), reverse=True)[0]


def _distinct_candidates(
    field_name: str, candidates: list, *, strong_only: bool = False
) -> list:
    seen: set[str] = set()
    selected: list = []
    source_candidates = (
        _strong_candidates(field_name, candidates)
        if strong_only
        else _usable_candidates(field_name, candidates)
    )
    for candidate in sorted(
        source_candidates,
        key=lambda item: _sort_key(field_name, item),
        reverse=True,
    ):
        extracted = _normalize_value(field_name, _extract_value(field_name, candidate))
        key = _field_identity_key(field_name, extracted)
        if not key or key in seen:
            continue
        if field_name == "security_description" and any(
            key in existing_key or existing_key in key for existing_key in seen
        ):
            continue
        seen.add(key)
        selected.append(candidate)
    return selected


@dataclass

class ResolveFieldsSubLayer(SubLayer):
    name = "Resolve Fields"

    def __init__(
        self,
        extraction_bundle: ExtractionBundle,
        runtime_config: RuntimeConfig | None = None,
    ) -> None:
        self.extraction_bundle = extraction_bundle
        self.runtime_config = runtime_config

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        if self.runtime_config is None:
            results = resolve_extraction_candidates(self.extraction_bundle)
        else:
            with use_runtime_config(self.runtime_config):
                results = resolve_extraction_candidates(self.extraction_bundle)
        _store_resolved_flags(results, flag_store)
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=results,
            _extraction_status=(
                ExtractionStatus.RECOVERABLE_FAILURE
                if _has_missing_required_fields(results)
                else ExtractionStatus.SUCCESS
            ),
        )




def _has_missing_required_fields(results: ResolvedExtractionResult) -> bool:
    required_fields = set(get_required_profile_fields())
    for record in results.records:
        for field_name in required_fields:
            resolved_field = getattr(record, field_name, None)
            if not list(getattr(resolved_field, "values", []) or []):
                return True
    return False


def _store_resolved_flags(
    results: ResolvedExtractionResult,
    flag_store: FlagStore,
) -> None:
    for flag in list(getattr(results, "flags", []) or []):
        field_name = _flag_field(flag)
        if field_name:
            flag_store.append(field_name, flag)
        else:
            flag_store.append_general(flag)
    for record in list(getattr(results, "records", []) or []):
        for field_name in get_field_definition_map():
            resolved_field = getattr(record, field_name, None)
            for flag in list(getattr(resolved_field, "flags", []) or []):
                flag_store.append(field_name, flag)


def _flag_field(flag: Flag) -> str:
    details = getattr(flag, "details", {}) or {}
    if isinstance(details, dict):
        return str(details.get("field", "") or details.get("field_name", "") or "")
    return ""





























































































def _empty_business_day(candidates: list) -> ResolvedBusinessDay:
    best = _best_rejected_candidate(candidates)
    return ResolvedBusinessDay(
        values=[],
        source_kind=getattr(best, "source_kind", None),
        block_id=getattr(best, "block_id", None),
        table_id=getattr(best, "table_id", None),
        order=getattr(best, "order", None),
        score=float(getattr(best, "score", 0.0) or 0.0),
        source_path=getattr(best, "source_path", None),
        resolution_reasons=_missing_reasons("business_day_text", candidates),
    )


def resolve_business_day(candidates: list) -> ResolvedBusinessDay:
    best = _best_candidate("business_day_text", candidates)
    if best is None:
        return _empty_business_day(candidates)
    extracted = _normalize_value(
        "business_day_text", _extract_value("business_day_text", best)
    )
    return ResolvedBusinessDay(
        values=[extracted] if extracted else [],
        source_kind=best.source_kind,
        block_id=best.block_id,
        table_id=best.table_id,
        order=best.order,
        score=best.score,
        source_path=best.source_path,
        resolution_reasons=_resolution_reasons("business_day_text", best, extracted),
        flags=_resolved_candidate_flags("business_day_text", candidates, best),
    )


def resolve_security(candidates: list) -> ResolvedSecurity:
    if _allows_multi_value("security_description"):
        selected = _distinct_candidates(
            "security_description", candidates, strong_only=True
        )
        if len(selected) > 1:
            extracted_values = [
                _normalize_value(
                    "security_description",
                    _extract_value("security_description", candidate),
                )
                for candidate in selected
            ]
            values = [value for value in extracted_values if value]
            best = selected[0]
            return ResolvedSecurity(
                values=values,
                source_kind=best.source_kind,
                block_id=best.block_id,
                table_id=best.table_id,
                order=best.order,
                score=best.score,
                source_path=best.source_path,
                resolution_reasons=_resolution_reasons(
                    "security_description", best, values[0] if values else None
                ),
                flags=_selected_flags(selected),
            )

    best = _best_candidate("security_description", candidates)
    if best is None:
        rejected = _best_rejected_candidate(candidates)
        return ResolvedSecurity(
            values=[],
            source_kind=getattr(rejected, "source_kind", None),
            block_id=getattr(rejected, "block_id", None),
            table_id=getattr(rejected, "table_id", None),
            order=getattr(rejected, "order", None),
            score=float(getattr(rejected, "score", 0.0) or 0.0),
            source_path=getattr(rejected, "source_path", None),
            resolution_reasons=_missing_reasons("security_description", candidates),
        )
    extracted = _normalize_value(
        "security_description", _extract_value("security_description", best)
    )
    return ResolvedSecurity(
        values=[extracted] if extracted else [],
        source_kind=best.source_kind,
        block_id=best.block_id,
        table_id=best.table_id,
        order=best.order,
        score=best.score,
        source_path=best.source_path,
        resolution_reasons=_resolution_reasons("security_description", best, extracted),
        flags=_resolved_candidate_flags("security_description", candidates, best),
    )




def _resolve_identifier(
    field_name: str,
    candidates: list,
    *,
    related_isin_values: list[str] | None = None,
):
    if _allows_multi_value(field_name):
        selected = _distinct_candidates(field_name, candidates)
        if len(selected) > 1:
            values: list[str] = []
            for candidate in selected[: _max_multi_values(field_name)]:
                normalized = _normalized_identifier_value(
                    field_name,
                    _extract_value(field_name, candidate),
                )
                if _is_invalid_cusip_isin_overlap(normalized, related_isin_values):
                    continue
                if normalized and normalized not in values:
                    values.append(normalized)
            best = selected[0]
            return (
                values,
                best.score,
                best.source_path,
                _resolution_reasons(field_name, best, values[0] if values else None),
                _resolved_candidate_flags(field_name, candidates, best),
                _source_metadata(best),
            )
    best = _best_candidate(field_name, candidates)
    if best is None:
        rejected = _best_rejected_candidate(candidates)
        return (
            [],
            float(getattr(rejected, "score", 0.0) or 0.0),
            getattr(rejected, "source_path", None),
            _missing_reasons(field_name, candidates),
            [],
            _source_metadata(rejected),
        )
    normalized = _normalized_identifier_value(field_name, _extract_value(field_name, best))
    if _is_invalid_cusip_isin_overlap(normalized, related_isin_values):
        normalized = None
    return (
        [normalized] if normalized else [],
        best.score,
        best.source_path,
        _resolution_reasons(field_name, best, normalized),
        _resolved_candidate_flags(field_name, candidates, best),
        _source_metadata(best),
    )


def _source_metadata(candidate) -> dict:
    if candidate is None:
        return {}
    return {
        "source_kind": getattr(candidate, "source_kind", None),
        "block_id": getattr(candidate, "block_id", None),
        "table_id": getattr(candidate, "table_id", None),
        "order": getattr(candidate, "order", None),
    }







def resolve_identifiers(
    cusip_candidates: list, isin_candidates: list
) -> ResolvedIdentifiers:
    isin_values, isin_score, isin_source, isin_reasons, isin_flags, isin_source_meta = (
        _resolve_identifier("isin", isin_candidates)
    )
    cusip_values, cusip_score, cusip_source, cusip_reasons, cusip_flags, cusip_source_meta = (
        _resolve_identifier(
            "cusip",
            cusip_candidates,
            related_isin_values=isin_values,
        )
    )
    return ResolvedIdentifiers(
        cusip_field=ResolvedCusip(
            cusip_values,
            cusip_score,
            cusip_source,
            cusip_reasons,
            cusip_flags,
            **cusip_source_meta,
        ),
        isin_field=ResolvedIsin(
            isin_values,
            isin_score,
            isin_source,
            isin_reasons,
            isin_flags,
            **isin_source_meta,
        ),
    )


def resolve_issuer(candidates: list) -> ResolvedIssuer:
    best = _best_candidate("issuer_name", candidates)
    if best is None:
        rejected = _best_rejected_candidate(candidates)
        return ResolvedIssuer(
            values=[],
            score=float(getattr(rejected, "score", 0.0) or 0.0),
            source=getattr(rejected, "source_path", None),
            resolution_reasons=_missing_reasons("issuer_name", candidates),
            **_source_metadata(rejected),
        )
    extracted = _normalize_value("issuer_name", _extract_value("issuer_name", best))
    return ResolvedIssuer(
        values=[extracted] if extracted else [],
        score=best.score,
        source=best.source_path,
        resolution_reasons=_resolution_reasons("issuer_name", best, extracted),
        flags=_resolved_candidate_flags("issuer_name", candidates, best),
        **_source_metadata(best),
    )


def resolve_coupon(
    candidates: list,
) -> ResolvedCoupon:
    if _allows_multi_value("coupon_rate"):
        selected = _distinct_candidates("coupon_rate", candidates, strong_only=True)
        if len(selected) > 1:
            values: list[float] = []
            for candidate in selected:
                extracted = _normalize_value(
                    "coupon_rate", _extract_value("coupon_rate", candidate)
                )
                numeric = _NUMERIC_TEXT_RE.sub("", extracted or "")
                if numeric:
                    values.append(float(numeric))
            best = selected[0]
            return ResolvedCoupon(
                values=values,
                score=best.score,
                source_path=best.source_path,
                resolution_reasons=_resolution_reasons(
                    "coupon_rate",
                    best,
                    f"{values[0]}%" if values else None,
                ),
                flags=_selected_flags(selected),
                **_source_metadata(best),
            )

    best = _best_candidate("coupon_rate", candidates)
    if best is None:
        rejected = _best_rejected_candidate(candidates)
        return ResolvedCoupon(
            values=[],
            score=float(getattr(rejected, "score", 0.0) or 0.0),
            source_path=getattr(rejected, "source_path", None),
            resolution_reasons=_missing_reasons("coupon_rate", candidates),
            **_source_metadata(rejected),
        )
    extracted = _normalize_value("coupon_rate", _extract_value("coupon_rate", best))
    numeric = _NUMERIC_TEXT_RE.sub("", extracted or "")
    return ResolvedCoupon(
        values=[float(numeric)] if numeric else [],
        score=best.score,
        source_path=best.source_path,
        resolution_reasons=_resolution_reasons("coupon_rate", best, extracted),
        flags=_resolved_candidate_flags("coupon_rate", candidates, best),
        **_source_metadata(best),
    )






def resolve_maturity(
    candidates: list,
) -> ResolvedMaturity:
    if _allows_multi_value("maturity_date"):
        selected = _distinct_candidates("maturity_date", candidates, strong_only=True)
        if len(selected) > 1:
            extracted_values = [
                _normalize_value(
                    "maturity_date", _extract_value("maturity_date", candidate)
                )
                for candidate in selected
            ]
            values = [
                display
                for display in (
                    _maturity_display_value(value) for value in extracted_values
                )
                if display
            ]
            best = selected[0]
            first = extracted_values[0] if extracted_values else None
            reasons = _resolution_reasons("maturity_date", best, first)
            precision = (
                "year_only"
                if first and _YEAR_ONLY_RE.fullmatch(first)
                else ("full_date" if first else None)
            )
            return ResolvedMaturity(
                values=values,
                score=best.score,
                source_path=best.source_path,
                precision=precision,
                resolution_reasons=reasons,
                flags=_selected_flags(selected),
                **_source_metadata(best),
            )

    best = _best_candidate("maturity_date", candidates)
    if best is None:
        rejected = _best_rejected_candidate(candidates)
        return ResolvedMaturity(
            values=[],
            score=float(getattr(rejected, "score", 0.0) or 0.0),
            source_path=getattr(rejected, "source_path", None),
            precision=None,
            resolution_reasons=_missing_reasons("maturity_date", candidates),
            **_source_metadata(rejected),
        )
    extracted = _normalize_value("maturity_date", _extract_value("maturity_date", best))
    reasons = _resolution_reasons("maturity_date", best, extracted)
    if extracted and _YEAR_ONLY_RE.fullmatch(extracted):
        return ResolvedMaturity(
            values=[extracted],
            score=best.score,
            source_path=best.source_path,
            precision="year_only",
            resolution_reasons=reasons,
            flags=_resolved_candidate_flags("maturity_date", candidates, best),
            **_source_metadata(best),
        )
    display_value = _maturity_display_value(extracted)
    return ResolvedMaturity(
        values=[display_value] if display_value else [],
        score=best.score,
        source_path=best.source_path,
        precision="full_date" if extracted else None,
        resolution_reasons=reasons,
        flags=_resolved_candidate_flags("maturity_date", candidates, best),
        **_source_metadata(best),
    )






def resolve_issue_size(
    candidates: list,
) -> ResolvedIssueSize:
    if _allows_multi_value("issue_size"):
        selected = _distinct_issue_size_candidates(candidates)
        if len(selected) > 1:
            values = [
                value
                for value in (
                    _normalize_value(
                        "issue_size", _extract_value("issue_size", candidate)
                    )
                    for candidate in selected
                )
                if value
            ]
            best = selected[0]
            first = values[0] if values else None
            return ResolvedIssueSize(
                values=values,
                score=best.score,
                source_path=best.source_path,
                unscaled=_unscaled_amount(first),
                currency=_currency_for(first),
                resolution_reasons=_resolution_reasons("issue_size", best, first),
                flags=_selected_flags(selected),
                **_source_metadata(best),
            )

    best = _best_candidate("issue_size", candidates)
    if best is None:
        rejected = _best_rejected_candidate(candidates)
        return ResolvedIssueSize(
            values=[],
            score=float(getattr(rejected, "score", 0.0) or 0.0),
            source_path=getattr(rejected, "source_path", None),
            unscaled=None,
            currency=None,
            resolution_reasons=_missing_reasons("issue_size", candidates),
            **_source_metadata(rejected),
        )
    extracted = _normalize_value("issue_size", _extract_value("issue_size", best))
    return ResolvedIssueSize(
        values=[extracted] if extracted else [],
        score=best.score,
        source_path=best.source_path,
        unscaled=_unscaled_amount(extracted),
        currency=_currency_for(extracted),
        resolution_reasons=_resolution_reasons("issue_size", best, extracted),
        flags=_resolved_candidate_flags("issue_size", candidates, best),
        **_source_metadata(best),
    )


def resolve_governing_law(candidates: list) -> ResolvedGoverningLaw:
    if _allows_multi_value("governing_law"):
        selected = _distinct_candidates("governing_law", candidates, strong_only=True)
        if len(selected) > 1:
            values = [
                value
                for value in (
                    _normalize_value(
                        "governing_law", _extract_value("governing_law", candidate)
                    )
                    for candidate in selected
                )
                if value
            ]
            best = selected[0]
            first = values[0] if values else None
            return ResolvedGoverningLaw(
                values=values,
                score=best.score,
                source_path=best.source_path,
                resolution_reasons=_resolution_reasons("governing_law", best, first),
                flags=_selected_flags(selected),
                **_source_metadata(best),
            )

    best = _best_candidate("governing_law", candidates)
    if best is None:
        rejected = _best_rejected_candidate(candidates)
        return ResolvedGoverningLaw(
            values=[],
            score=float(getattr(rejected, "score", 0.0) or 0.0),
            source_path=getattr(rejected, "source_path", None),
            resolution_reasons=_missing_reasons("governing_law", candidates),
            **_source_metadata(rejected),
        )
    extracted = _normalize_value("governing_law", _extract_value("governing_law", best))
    return ResolvedGoverningLaw(
        values=[extracted] if extracted else [],
        score=best.score,
        source_path=best.source_path,
        resolution_reasons=_resolution_reasons("governing_law", best, extracted),
        flags=_resolved_candidate_flags("governing_law", candidates, best),
        **_source_metadata(best),
    )












def resolve_one_exhibit(exhibit_candidates) -> ResolvedExtractionRecord:
    business_day = resolve_business_day(exhibit_candidates.business_day_candidates)
    security = resolve_security(exhibit_candidates.security_candidates)
    identifiers = resolve_identifiers(
        exhibit_candidates.cusip_candidates,
        exhibit_candidates.isin_candidates,
    )
    issuer = resolve_issuer(exhibit_candidates.issuer_candidates)
    coupon = resolve_coupon(exhibit_candidates.coupon_candidates)
    maturity = resolve_maturity(exhibit_candidates.maturity_candidates)
    issue_size = resolve_issue_size(exhibit_candidates.issue_size_candidates)
    governing_law = resolve_governing_law(exhibit_candidates.governing_law_candidates)
    security_resolution_flag = _multiple_high_score_security_resolution(
        exhibit_candidates.security_candidates
    )[3]
    coupon_resolution_flag = _too_many_high_score_coupon_resolution(
        exhibit_candidates.coupon_candidates
    )[3]
    maturity_resolution_flag = _too_many_high_score_maturity_resolution(
        exhibit_candidates.maturity_candidates
    )[3]
    issue_size_resolution_flag = _too_many_high_score_issue_size_resolution(
        exhibit_candidates.issue_size_candidates
    )[3]
    flags = list(getattr(exhibit_candidates, "flags", []) or [])
    if security_resolution_flag is not None:
        flags.append(security_resolution_flag)
    if coupon_resolution_flag is not None:
        flags.append(coupon_resolution_flag)
    if maturity_resolution_flag is not None:
        flags.append(maturity_resolution_flag)
    if issue_size_resolution_flag is not None:
        flags.append(issue_size_resolution_flag)

    overall_confidence, confidence_reasons, confidence_flags = (
        compute_overall_confidence(
            business_day,
            security,
            issuer,
            maturity.precision,
            maturity.score,
            identifiers,
            coupon,
            issue_size,
            governing_law,
        )
    )
    flags.extend(confidence_flags)

    return ResolvedExtractionRecord(
        exhibit_no=exhibit_candidates.exhibit_no,
        exhibit_description=exhibit_candidates.description,
        source_url=exhibit_candidates.source_url,
        business_day_text=business_day,
        security_description=security,
        cusip=identifiers.cusip_field,
        isin=identifiers.isin_field,
        issuer_name=issuer,
        coupon_rate=coupon,
        maturity_date=maturity,
        issue_size=issue_size,
        governing_law=governing_law,
        overall_confidence=overall_confidence,
        confidence_reasons=confidence_reasons,
        flags=flags,
    )


def resolve_extraction_candidates(extraction_bundle) -> ResolvedExtractionResult:
    records = [resolve_one_exhibit(exhibit) for exhibit in extraction_bundle.exhibits]
    low_threshold = get_shared_setting("overall_confidence_thresholds", {}).get(
        "low_overall_confidence", 0.6
    )
    flags = [flag for record in records for flag in getattr(record, "flags", [])]

    return ResolvedExtractionResult(
        records=records,
        stats={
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
                1 for record in records if record.overall_confidence >= low_threshold
            ),
            "low_confidence_count": sum(
                1 for record in records if record.overall_confidence < low_threshold
            ),
        },
        flags=flags,
    )

