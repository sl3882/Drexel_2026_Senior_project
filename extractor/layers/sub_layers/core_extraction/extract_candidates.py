from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Optional

from extractor.runtime.config import (
    RuntimeConfig,
    get_candidate_support_rules,
    get_compiled_expansion_definition_regexes,
    get_compiled_expansion_trigger_regex,
    get_compiled_field_value_regexes,
    get_compiled_flag_regex,
    get_compiled_signal_regex,
    get_compiled_strategy_patterns,
    get_field_definition,
    get_field_definition_map,
    get_field_scoring_policy,
    get_field_strategies,
    load_reference_mapping_config,
    get_section_definition,
    get_shared_setting,
    use_runtime_config,
)
from extractor.lib.flags import Flag, FlagStore, FlagType, make_flag
from extractor.lib.flow_manager import LayerName, SubLayer
from extractor.lib.layer_timeout import check_layer_timeout
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.preprocess.canonicalize_html import (
    CanonicalizeHtmlResult,
)
from extractor.layers.sub_layers.preprocess.parse_structure import (
    ParseStructureResult,
)
from extractor.text.normalization import normalize_spaces
from extractor.layers.sub_layers.preprocess.parse_structure import (
    BlockRecord,
    StructuredDocument,
    TableRecord,
)
from extractor.layers.sub_layers.core_extraction.candidate_models import (
    FIELD_CANDIDATE_ATTR,
    FIELD_OUTPUT,
    BaseCandidate,
    BusinessDayCandidate,
    CouponCandidate,
    ExhibitExtractionCandidates,
    ExtractionBundle,
    GoverningLawCandidate,
    IdentifierCandidate,
    IssueSizeCandidate,
    IssuerCandidate,
    MaturityCandidate,
    SearchSurface,
    SecurityCandidate,
    StrategyMatch,
)
from extractor.layers.sub_layers.core_extraction.candidate_identifiers import (
    _extract_configured_value,
    _extract_configured_value_or_none,
    _has_identifier_context,
    _has_valid_cusip_check_digit,
    _identifier_checksum_bonus,
    _is_reasonable_identifier_match,
    _requires_configured_value,
    normalize_identifier_value,
)
from extractor.layers.sub_layers.core_extraction.candidate_identity import (
    _candidate_has_known_span,
    _candidate_value_key,
    _candidate_values_match,
    _candidates_overlap,
    _normalized_text_key,
    _same_source_span,
    _same_strategy_source,
    _source_area_key,
    _source_span_key,
)
from extractor.layers.sub_layers.core_extraction.candidate_surfaces import (
    _active_field_names,
    _clean_window,
    _collect_strategy_matches,
    _context_window,
    _document_text,
    _ends_with_legal_abbreviation_period,
    _get_blocks_for_section,
    _iter_surfaces,
    _local_evidence,
    _looks_sentence_like,
    _make_match,
    _match_value_and_span,
    _max_candidates_per_field,
    _order_bounds_for_section,
    _search_surface,
    _strategy_scope,
    _surface_matches_filters,
    _surface_matches_strategy_prefilter,
    _table_in_scope,
    _window_for_relation,
)
from extractor.layers.sub_layers.core_extraction.candidate_scoring import (
    _expanded_evidence_for_match,
    _make_flag,
    _score_match,
    _score_value_text,
    _signal_scores_candidate_value,
    _signal_search_text,
)
from extractor.layers.sub_layers.core_extraction.candidate_dedupe import (
    _business_day_candidate_superset,
    _candidate_sort_key,
    _contains_legal_holiday_definition,
    _dedupe_and_limit,
    _dedupe_key,
    _full_date_year,
    _governing_law_candidate_superset,
    _has_business_day_definition_core,
    _has_governing_law_core,
    _is_year_only,
    _mapped_business_day_locations,
    _overlap_preference_key,
    _remove_business_day_superset_candidates,
    _remove_duplicate_value_candidates,
    _remove_governing_law_superset_candidates,
    _remove_maturity_years_derived_from_full_dates,
    _remove_overlapping_candidates,
    _same_governing_law_value_source,
    _same_source_region,
    _source_rank,
)
from extractor.layers.sub_layers.core_extraction.candidate_support import (
    _apply_candidate_support,
    _apply_cross_field_support_rule,
    _apply_post_local_cross_field_support,
    _candidate_full_date_year,
    _candidate_lists_for,
    _candidate_passes_support_filters,
    _candidate_security_years,
    _candidate_year_only_value,
    _candidates_are_nearby,
    _candidates_match_value_relation,
    _same_candidate_source_area,
    _support_score_factor,
)



class ExtractCandidatesSubLayer(SubLayer):
    name = "Extract Candidates"

    def __init__(self, runtime_config: RuntimeConfig | None = None) -> None:
        self.runtime_config = runtime_config

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        canonicalize_result = _get_canonicalize_html_result(
            single_extraction_report
        )
        parse_result = _get_parse_structure_result(single_extraction_report)
        if self.runtime_config is None:
            results = extract_candidates_from_document(
                canonicalize_result.canonical_document,
                parse_result,
            )
        else:
            with use_runtime_config(self.runtime_config):
                results = extract_candidates_from_document(
                    canonicalize_result.canonical_document,
                    parse_result,
                )
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=results,
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def _get_canonicalize_html_result(
    single_extraction_report: SingleExtractionReport,
) -> CanonicalizeHtmlResult:
    preprocess_report = single_extraction_report.get_layer_report(
        LayerName.PREPROCESS_FILE
    )
    if preprocess_report is None:
        raise ValueError("Extract Candidates requires a Preprocess layer report.")
    canonicalize_report = preprocess_report.get_sublayer_report("Canonicalize HTML")
    if canonicalize_report is None:
        raise ValueError(
            "Extract Candidates requires a Canonicalize HTML sublayer report."
        )
    if not isinstance(canonicalize_report.results, CanonicalizeHtmlResult):
        raise TypeError(
            "Extract Candidates requires CanonicalizeHtmlResult, "
            f"received {type(canonicalize_report.results).__name__}."
        )
    return canonicalize_report.results


def _get_parse_structure_result(
    single_extraction_report: SingleExtractionReport,
) -> ParseStructureResult:
    preprocess_report = single_extraction_report.get_layer_report(
        LayerName.PREPROCESS_FILE
    )
    if preprocess_report is None:
        raise ValueError("Extract Candidates requires a Preprocess layer report.")
    parse_report = preprocess_report.get_sublayer_report("Parse Structure")
    if parse_report is None:
        raise ValueError(
            "Extract Candidates requires a Parse Structure sublayer report."
        )
    if not isinstance(parse_report.results, ParseStructureResult):
        raise TypeError(
            "Extract Candidates requires ParseStructureResult, "
            f"received {type(parse_report.results).__name__}."
        )
    return parse_report.results


























































































































def _base_kwargs(
    field_name: str,
    candidate_id: str,
    exhibit_no: str,
    match: StrategyMatch,
    score: float,
    reasons: list[str],
    flags: list[Flag],
) -> dict:
    flag_reasons = [f"flag:{flag.name or flag.label}" for flag in flags]
    return {
        "candidate_id": candidate_id,
        "exhibit_no": exhibit_no,
        "field_name": field_name,
        "candidate_value": match.matched_text,
        "region_text": match.region_text,
        "source_kind": match.source_kind,
        "block_id": match.block_id,
        "table_id": match.table_id,
        "order": match.order,
        "score": score,
        "score_reasons": reasons + flag_reasons,
        "flags": flags,
        "source_path": match.source_path,
        "strategy_id": match.strategy_id,
        "search_scope": match.search_scope,
        "search_mode": match.search_mode,
        "candidate_kind": match.candidate_kind,
        "matched_regex": match.matched_regex,
        "expanded_evidence_text": _expanded_evidence_for_match(
            field_name,
            match,
            match.evidence_text or match.region_text or match.matched_text,
        )[0],
        "match_start": match.match_start,
        "match_end": match.match_end,
    }


def _candidate_from_match(
    field_name: str, exhibit_no: str, counter: int, match: StrategyMatch
):
    extracted_value = _extract_configured_value_or_none(
        field_name, match.matched_text or ""
    )
    if _requires_configured_value(field_name):
        if not extracted_value:
            return None
        if not _is_reasonable_identifier_match(field_name, match, extracted_value):
            return None

    prefix, _ = FIELD_OUTPUT[field_name]
    score, reasons, flags = _score_match(field_name, match)
    candidate_id = f"{prefix}_{counter:04d}"
    kwargs = _base_kwargs(
        field_name, candidate_id, exhibit_no, match, score, reasons, flags
    )

    if field_name == "business_day_text":
        text = (
            kwargs.get("expanded_evidence_text")
            or match.region_text
            or match.matched_text
        )
        return BusinessDayCandidate(
            **kwargs,
            text=text,
            contains_multiple_locations=len(_mapped_business_day_locations(text)) >= 2,
        )
    if field_name == "security_description":
        value = _extract_configured_value("security_description", match.matched_text)
        kwargs["candidate_value"] = value
        return SecurityCandidate(**kwargs, security_description=value)
    if field_name == "cusip":
        value = extracted_value or ""
        normalized = normalize_identifier_value(value)
        kwargs["candidate_value"] = value
        return IdentifierCandidate(
            **kwargs,
            id_type="CUSIP",
            value=value,
            normalized_value=normalized,
        )
    if field_name == "isin":
        value = extracted_value or ""
        normalized = normalize_identifier_value(value)
        kwargs["candidate_value"] = value
        return IdentifierCandidate(
            **kwargs,
            id_type="ISIN",
            value=value,
            normalized_value=normalized,
        )
    if field_name == "issuer_name":
        return IssuerCandidate(**kwargs, name=match.matched_text)
    if field_name == "coupon_rate":
        return CouponCandidate(**kwargs, raw_value=match.matched_text)
    if field_name == "maturity_date":
        return MaturityCandidate(**kwargs, raw_value=match.matched_text)
    if field_name == "issue_size":
        return IssueSizeCandidate(**kwargs, raw_value=match.matched_text)
    if field_name == "governing_law":
        value = _extract_configured_value("governing_law", match.matched_text)
        kwargs["candidate_value"] = value
        return GoverningLawCandidate(**kwargs, text=value)
    raise ValueError(f"Unsupported field: {field_name}")


def _build_field_candidates(
    structured_doc: StructuredDocument, exhibit_no: str, field_name: str
) -> list:
    candidates: list[BaseCandidate] = []
    counter = 0
    for strategy in get_field_strategies(field_name):
        check_layer_timeout()
        for match in _collect_strategy_matches(structured_doc, field_name, strategy):
            check_layer_timeout()
            counter += 1
            candidate = _candidate_from_match(field_name, exhibit_no, counter, match)
            if candidate is not None:
                candidates.append(candidate)
    return _dedupe_and_limit(candidates)


def extract_candidates_from_structured_exhibit(
    parsed_exhibit,
) -> ExhibitExtractionCandidates:
    if parsed_exhibit.structured_doc is None:
        flags = [
            _make_flag(
                name="missing_structured_doc",
                label="Missing structured document",
                message="No structured document was available for candidate extraction.",
                source_step="Extract Candidates",
            )
        ]
        return ExhibitExtractionCandidates(
            parsed_exhibit.exhibit_no,
            parsed_exhibit.description,
            parsed_exhibit.resolved_url,
            None,
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            {},
            flags,
        )

    structured_doc = parsed_exhibit.structured_doc
    field_candidates = {}
    field_duration_ms = {}
    for field_name in _active_field_names():
        field_started_at = start_timer()
        field_candidates[field_name] = _build_field_candidates(
            structured_doc, parsed_exhibit.exhibit_no, field_name
        )
        field_duration_ms[field_name] = elapsed_ms(field_started_at)
    flags: list[Flag] = []
    stats = {
        "candidate_counts": {
            field_name: len(candidates)
            for field_name, candidates in field_candidates.items()
        },
        "field_duration_ms": field_duration_ms,
        "flagged_candidate_counts": {
            field_name: sum(1 for candidate in candidates if candidate.flags)
            for field_name, candidates in field_candidates.items()
        },
    }
    for field_name, candidates in field_candidates.items():
        output_name = FIELD_OUTPUT[field_name][1]
        stats[f"{output_name[:-1]}_count"] = len(candidates)

    exhibit = ExhibitExtractionCandidates(
        parsed_exhibit.exhibit_no,
        parsed_exhibit.description,
        parsed_exhibit.resolved_url,
        structured_doc,
        field_candidates.get("business_day_text", []),
        field_candidates.get("security_description", []),
        field_candidates.get("cusip", []),
        field_candidates.get("isin", []),
        field_candidates.get("issuer_name", []),
        field_candidates.get("coupon_rate", []),
        field_candidates.get("maturity_date", []),
        field_candidates.get("issue_size", []),
        field_candidates.get("governing_law", []),
        stats,
        flags,
    )
    _apply_post_local_cross_field_support(exhibit)
    return exhibit


def extract_candidates_from_parsed_exhibits(parsed_exhibit_bundle) -> ExtractionBundle:
    exhibits = [
        extract_candidates_from_structured_exhibit(parsed_exhibit)
        for parsed_exhibit in parsed_exhibit_bundle.exhibits
    ]
    stats = {
        "exhibit_count": len(exhibits),
        "total_candidates": sum(
            sum(exhibit.stats.get("candidate_counts", {}).values())
            for exhibit in exhibits
        ),
        "cross_field_support_updates": sum(
            exhibit.stats.get("cross_field_support_updates", 0) for exhibit in exhibits
        ),
        "field_duration_ms": _aggregate_field_duration_ms(exhibits),
    }
    for field_name, (_, attr_name) in FIELD_OUTPUT.items():
        stats[f"exhibits_with_{field_name}"] = sum(
            1 for exhibit in exhibits if getattr(exhibit, attr_name)
        )
    flags = [flag for exhibit in exhibits for flag in getattr(exhibit, "flags", [])]
    return ExtractionBundle(exhibits=exhibits, stats=stats, flags=flags)


def _aggregate_field_duration_ms(exhibits: list[ExhibitExtractionCandidates]) -> dict[str, float]:
    durations: dict[str, float] = {}
    for exhibit in exhibits:
        for field_name, duration_ms in dict(
            exhibit.stats.get("field_duration_ms", {}) or {}
        ).items():
            durations[field_name] = durations.get(field_name, 0.0) + float(duration_ms)
    return durations


def extract_candidates_from_document(canonical_doc, structured_doc) -> ExtractionBundle:
    parsed_exhibit = type(
        "DirectParsedExhibit",
        (),
        {
            "exhibit_no": "",
            "description": "",
            "resolved_url": canonical_doc.final_url,
            "structured_doc": structured_doc,
            "canonical_doc": canonical_doc,
        },
    )()
    extraction_bundle = extract_candidates_from_parsed_exhibits(
        type("DirectParsedExhibitBundle", (), {"exhibits": [parsed_exhibit]})()
    )
    extraction_bundle.stats = {
        "route": "direct_document",
        "target_count": 1,
        **extraction_bundle.stats,
    }
    return extraction_bundle


def iter_regex_values(patterns: list[re.Pattern], text: str) -> list[tuple[str, str]]:
    values: list[tuple[str, str]] = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            values.append(
                (
                    match.group(match.lastindex) if match.lastindex else match.group(0),
                    pattern.pattern,
                )
            )
    return values


def dedupe_regex_values(values: list[tuple[str, str]]) -> list[tuple[str, str]]:
    seen: set[str] = set()
    deduped: list[tuple[str, str]] = []
    for value, pattern in values:
        normalized = normalize_spaces(value)
        if not normalized:
            continue
        key = normalized.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append((normalized, pattern))
    return deduped

