from __future__ import annotations

from functools import lru_cache
import re

from extractor.runtime.config import load_reference_mapping_config
from extractor.text.normalization import normalize_spaces
from extractor.layers.sub_layers.core_extraction.candidate_identity import (
    _candidate_value_key,
    _candidates_overlap,
    _normalized_text_key,
    _source_area_key,
    _source_span_key,
)
from extractor.layers.sub_layers.core_extraction.candidate_models import BaseCandidate
from extractor.layers.sub_layers.core_extraction.candidate_surfaces import (
    _max_candidates_per_field,
)

_BUSINESS_DAY_DEFINITION_CORE_RE = re.compile(
    r"\bBusiness\s+Days?\b.{0,120}\b(?:means|shall\s+mean|has\s+the\s+meaning|shall\s+have\s+the\s+meaning)\b",
    re.IGNORECASE,
)
_LEGAL_HOLIDAY_DEFINITION_RE = re.compile(
    r"\bLegal\s+Holiday\b.{0,120}\b(?:means|shall\s+mean|is)\b",
    re.IGNORECASE,
)
_GOVERNING_LAW_ACTION_RE = re.compile(
    r"\b(?:governed\s+by|construed\s+in\s+accordance\s+with|interpreted\s+in\s+accordance\s+with)\b",
    re.IGNORECASE,
)
_GOVERNING_LAW_JURISDICTION_RE = re.compile(
    r"\blaws?\s+of\b|\b(?:New\s+York|Delaware|Pennsylvania|England|Wales|Germany|Canada|Ontario|California|Texas|Illinois)\b",
    re.IGNORECASE,
)
_YEAR_ONLY_RE = re.compile(r"(20\d{2}|21\d{2})")
_FULL_DATE_YEAR_RE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+(20\d{2}|21\d{2})\b"
    r"|\b\d{1,2}/\d{1,2}/(\d{2,4})\b"
    r"|\b(20\d{2}|21\d{2})-\d{1,2}-\d{1,2}\b",
    re.IGNORECASE,
)


@lru_cache(maxsize=512)
def _location_name_re(location: str):
    return re.compile(rf"\b{re.escape(location)}\b", re.IGNORECASE)


def _source_rank(candidate: BaseCandidate) -> int:
    if candidate.source_kind == "block":
        return 2
    if candidate.source_kind == "table":
        return 1
    return 0


def _candidate_sort_key(candidate: BaseCandidate):
    return (
        candidate.score,
        _source_rank(candidate),
        -candidate.order,
    )


def _overlap_preference_key(candidate: BaseCandidate):
    return (
        *_candidate_sort_key(candidate),
        len(normalize_spaces(candidate.candidate_value)),
    )


def _dedupe_key(candidate: BaseCandidate) -> str:
    """Dedupe exact duplicate occurrences, not all repeated values.

    Same value in a different span remains a distinct occurrence. If a strategy does
    not provide a span, the source area is the narrowest stable occurrence key.
    """
    if candidate.field_name == "business_day_text":
        value_key = _normalized_text_key(candidate.region_text)
    else:
        value_key = _candidate_value_key(candidate)
    return f"{value_key}|{_source_span_key(candidate)}"


def _dedupe_and_limit(candidates: list[BaseCandidate]) -> list[BaseCandidate]:
    deduped: dict[str, BaseCandidate] = {}
    for candidate in candidates:
        key = _dedupe_key(candidate)
        if not key:
            continue
        existing = deduped.get(key)
        if existing is None or _candidate_sort_key(candidate) > _candidate_sort_key(
            existing
        ):
            deduped[key] = candidate
    values = list(deduped.values())
    values = _remove_overlapping_candidates(values)
    if values and values[0].field_name == "business_day_text":
        values = _remove_business_day_superset_candidates(values)
    if values and values[0].field_name == "maturity_date":
        values = _remove_maturity_years_derived_from_full_dates(values)
    if values and values[0].field_name == "governing_law":
        values = _remove_governing_law_superset_candidates(values)
    values = _remove_duplicate_value_candidates(values)
    return sorted(values, key=_candidate_sort_key, reverse=True)[
        : _max_candidates_per_field()
    ]


def _remove_overlapping_candidates(
    candidates: list[BaseCandidate],
) -> list[BaseCandidate]:
    kept: list[BaseCandidate] = []
    for candidate in sorted(candidates, key=_overlap_preference_key, reverse=True):
        if any(_candidates_overlap(candidate, existing) for existing in kept):
            continue
        kept.append(candidate)
    return kept


def _remove_duplicate_value_candidates(
    candidates: list[BaseCandidate],
) -> list[BaseCandidate]:
    best_by_value: dict[str, BaseCandidate] = {}
    for candidate in candidates:
        key = _candidate_value_key(candidate)
        if not key:
            continue
        existing = best_by_value.get(key)
        if existing is None or _candidate_sort_key(candidate) > _candidate_sort_key(
            existing
        ):
            best_by_value[key] = candidate
    return list(best_by_value.values())


def _remove_business_day_superset_candidates(
    candidates: list[BaseCandidate],
) -> list[BaseCandidate]:
    """Prefer the actual definition text over same-source wrapper context."""
    kept: list[BaseCandidate] = []
    for candidate in sorted(candidates, key=_overlap_preference_key, reverse=True):
        if any(
            _business_day_candidate_superset(candidate, existing)
            for existing in kept
        ):
            continue
        kept = [
            existing
            for existing in kept
            if not _business_day_candidate_superset(existing, candidate)
        ]
        kept.append(candidate)
    return kept


def _business_day_candidate_superset(
    left: BaseCandidate, right: BaseCandidate
) -> bool:
    if left.field_name != "business_day_text" or right.field_name != "business_day_text":
        return False
    if _source_area_key(left) != _source_area_key(right):
        return False

    left_text = _normalized_text_key(left.candidate_value)
    right_text = _normalized_text_key(right.candidate_value)
    if not left_text or not right_text or left_text == right_text:
        return False
    if right_text not in left_text:
        return False
    if len(left_text) < len(right_text) + 30:
        return False
    if _contains_legal_holiday_definition(
        left.candidate_value
    ) and not _contains_legal_holiday_definition(
        right.candidate_value
    ):
        return False
    return _has_business_day_definition_core(right.candidate_value)


def _has_business_day_definition_core(text: str) -> bool:
    normalized = normalize_spaces(text)
    return bool(_BUSINESS_DAY_DEFINITION_CORE_RE.search(normalized))


def _contains_legal_holiday_definition(text: str) -> bool:
    return bool(_LEGAL_HOLIDAY_DEFINITION_RE.search(normalize_spaces(text)))


def _remove_governing_law_superset_candidates(
    candidates: list[BaseCandidate],
) -> list[BaseCandidate]:
    """Prefer narrow governing-law clauses over same-source context chunks."""
    kept: list[BaseCandidate] = []
    for candidate in sorted(candidates, key=_overlap_preference_key, reverse=True):
        if any(
            _same_governing_law_value_source(candidate, existing)
            or _governing_law_candidate_superset(candidate, existing)
            for existing in kept
        ):
            continue
        kept = [
            existing
            for existing in kept
            if not _governing_law_candidate_superset(existing, candidate)
        ]
        kept.append(candidate)
    return kept


def _same_governing_law_value_source(
    left: BaseCandidate, right: BaseCandidate
) -> bool:
    return (
        left.field_name == "governing_law"
        and right.field_name == "governing_law"
        and _source_area_key(left) == _source_area_key(right)
        and _candidate_value_key(left) == _candidate_value_key(right)
    )


def _governing_law_candidate_superset(
    left: BaseCandidate, right: BaseCandidate
) -> bool:
    if left.field_name != "governing_law" or right.field_name != "governing_law":
        return False
    if _source_area_key(left) != _source_area_key(right):
        return False

    left_text = _normalized_text_key(left.candidate_value)
    right_text = _normalized_text_key(right.candidate_value)
    if not left_text or not right_text or left_text == right_text:
        return False
    if right_text not in left_text:
        return False
    if len(left_text) < len(right_text) + 80:
        return False
    return _has_governing_law_core(right.candidate_value)


def _has_governing_law_core(text: str) -> bool:
    normalized = normalize_spaces(text)
    has_law_action = bool(_GOVERNING_LAW_ACTION_RE.search(normalized))
    has_jurisdiction = bool(_GOVERNING_LAW_JURISDICTION_RE.search(normalized))
    return has_law_action and has_jurisdiction


def _is_year_only(value: str) -> bool:
    return bool(_YEAR_ONLY_RE.fullmatch(normalize_spaces(value)))


def _full_date_year(value: str) -> str | None:
    match = _FULL_DATE_YEAR_RE.search(normalize_spaces(value))
    if not match:
        return None
    year = next(group for group in match.groups() if group)
    return f"20{year}" if len(year) == 2 else year


def _same_source_region(left: BaseCandidate, right: BaseCandidate) -> bool:
    return (
        left.source_kind == right.source_kind
        and left.block_id == right.block_id
        and left.table_id == right.table_id
        and left.order == right.order
        and _normalized_text_key(left.region_text)
        == _normalized_text_key(right.region_text)
    )


def _remove_maturity_years_derived_from_full_dates(
    candidates: list[BaseCandidate],
) -> list[BaseCandidate]:
    full_dates = [
        candidate
        for candidate in candidates
        if _full_date_year(candidate.candidate_value) is not None
    ]
    filtered: list[BaseCandidate] = []
    for candidate in candidates:
        if not _is_year_only(candidate.candidate_value):
            filtered.append(candidate)
            continue
        derived = any(
            _full_date_year(full_date.candidate_value) == candidate.candidate_value
            and _same_source_region(candidate, full_date)
            for full_date in full_dates
        )
        if not derived:
            filtered.append(candidate)
    return filtered


def _mapped_business_day_locations(text: str) -> list[str]:
    mapping = load_reference_mapping_config("calendar").get("location_mapping", {})
    return [
        location
        for location in mapping
        if _location_name_re(location).search(text)
    ]
