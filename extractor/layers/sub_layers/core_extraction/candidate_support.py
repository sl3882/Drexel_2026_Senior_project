from __future__ import annotations

import re

from extractor.runtime.config import get_candidate_support_rules
from extractor.text.normalization import normalize_spaces
from extractor.layers.sub_layers.core_extraction.candidate_dedupe import (
    _full_date_year,
    _is_year_only,
)
from extractor.layers.sub_layers.core_extraction.candidate_identity import (
    _source_area_key,
)
from extractor.layers.sub_layers.core_extraction.candidate_models import (
    FIELD_CANDIDATE_ATTR,
    BaseCandidate,
    ExhibitExtractionCandidates,
)

_YEAR_RE = re.compile(r"\b(?:20\d{2}|21\d{2})\b")


def _candidate_lists_for(exhibit: ExhibitExtractionCandidates, field_name: str) -> list:
    attr = FIELD_CANDIDATE_ATTR.get(field_name)
    if not attr:
        return []
    return list(getattr(exhibit, attr, []) or [])


def _same_candidate_source_area(left: BaseCandidate, right: BaseCandidate) -> bool:
    return _source_area_key(left) == _source_area_key(right)


def _candidates_are_nearby(
    left: BaseCandidate, right: BaseCandidate, proximity: dict
) -> bool:
    if proximity.get("anywhere"):
        return True

    if _same_candidate_source_area(left, right):
        return True

    if (
        proximity.get("same_table")
        and left.table_id
        and left.table_id == right.table_id
    ):
        return True

    if (
        proximity.get("same_block")
        and left.block_id
        and left.block_id == right.block_id
    ):
        return True

    max_order_distance = proximity.get("max_order_distance")
    if max_order_distance is not None:
        try:
            distance = abs(int(left.order) - int(right.order))
        except (TypeError, ValueError):
            distance = None
        if distance is not None and distance <= int(max_order_distance):
            return True

    return False


def _support_score_factor(supporting_candidate: BaseCandidate, curve: dict) -> float:
    if not curve:
        return 1.0

    supporting_score = float(getattr(supporting_candidate, "score", 0.0) or 0.0)
    start_score = float(curve.get("start_score", 0.0) or 0.0)
    full_score = float(curve.get("full_score", 1.0) or 1.0)
    exponent = float(curve.get("exponent", 2.0) or 2.0)

    if supporting_score <= start_score:
        return 0.0
    if supporting_score >= full_score:
        return 1.0
    if full_score <= start_score:
        return 1.0

    progress = (supporting_score - start_score) / (full_score - start_score)
    return max(0.0, min(1.0, 1 - ((1 - progress) ** exponent)))


def _candidate_full_date_year(candidate: BaseCandidate) -> str | None:
    return _full_date_year(getattr(candidate, "candidate_value", "") or "")


def _candidate_year_only_value(candidate: BaseCandidate) -> str | None:
    value = normalize_spaces(getattr(candidate, "candidate_value", "") or "")
    return value if _is_year_only(value) else None


def _candidate_security_years(candidate: BaseCandidate) -> set[str]:
    value = normalize_spaces(getattr(candidate, "candidate_value", "") or "")
    return set(_YEAR_RE.findall(value))


def _candidates_match_value_relation(
    source: BaseCandidate, target: BaseCandidate, relation: str
) -> bool:
    if not relation:
        return True
    if relation == "full_date_matches_year_candidate":
        source_year = _candidate_full_date_year(source)
        target_year = _candidate_year_only_value(target)
        return bool(source_year and target_year and source_year == target_year)
    if relation == "full_date_matches_security_description_year":
        source_year = _candidate_full_date_year(source)
        return bool(source_year and source_year in _candidate_security_years(target))
    return False


def _candidate_passes_support_filters(candidate: BaseCandidate, filters: dict) -> bool:
    required_kinds = filters.get("candidate_kinds") or []
    if (
        required_kinds
        and getattr(candidate, "candidate_kind", "") not in required_kinds
    ):
        return False

    required_reasons = filters.get("score_reasons") or []
    if required_reasons:
        candidate_reasons = set(getattr(candidate, "score_reasons", []) or [])
        if not all(reason in candidate_reasons for reason in required_reasons):
            return False

    return True


def _apply_candidate_support(
    candidate: BaseCandidate, score: float, reason: str
) -> bool:
    if reason in candidate.score_reasons:
        return False
    candidate.score = max(
        0.0, min(1.0, round(float(candidate.score or 0.0) + score, 4))
    )
    candidate.score_reasons.append(reason)
    return True


def _apply_cross_field_support_rule(
    exhibit: ExhibitExtractionCandidates, rule: dict
) -> int:
    source_candidates = _candidate_lists_for(exhibit, rule.get("source_field", ""))
    target_candidates = _candidate_lists_for(exhibit, rule.get("target_field", ""))
    if not source_candidates or not target_candidates:
        return 0

    proximity = rule.get("proximity", {}) or {}
    value_relation = str(rule.get("value_relation") or "")
    base_score = float(rule.get("score", 0.0) or 0.0)
    support_curve = rule.get("support_score_curve", {}) or {}
    source_filters = rule.get("source_filters", {}) or {}
    target_filters = rule.get("target_filters", {}) or {}
    reason = str(rule.get("reason") or rule.get("support_id") or "candidate_support")
    updated = 0

    for source in source_candidates:
        if not _candidate_passes_support_filters(source, source_filters):
            continue
        nearby_targets = [
            target
            for target in target_candidates
            if target is not source
            and _candidate_passes_support_filters(target, target_filters)
            and _candidates_are_nearby(source, target, proximity)
            and _candidates_match_value_relation(source, target, value_relation)
        ]
        if not nearby_targets:
            continue
        support_factor = max(
            _support_score_factor(target, support_curve) for target in nearby_targets
        )
        effective_score = round(base_score * support_factor, 4)
        if effective_score > 0:
            updated += int(_apply_candidate_support(source, effective_score, reason))

    return updated


def _apply_post_local_cross_field_support(exhibit: ExhibitExtractionCandidates) -> None:
    """Apply every score adjustment that depends on candidates from other fields.

    Local strategy scoring ends before this function runs. Keeping these updates here
    prevents nearby/related-field evidence from leaking into per-field signal scoring.
    """
    rules = get_candidate_support_rules("cross_field_neighborhood")
    updates = sum(_apply_cross_field_support_rule(exhibit, rule) for rule in rules)
    exhibit.stats["cross_field_support_updates"] = updates
