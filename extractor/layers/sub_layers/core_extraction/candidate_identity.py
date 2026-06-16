from __future__ import annotations

import re

from extractor.text.normalization import normalize_spaces
from extractor.layers.sub_layers.core_extraction.candidate_identifiers import (
    normalize_identifier_value,
)
from extractor.layers.sub_layers.core_extraction.candidate_models import BaseCandidate

_PUNCTUATION_SPACING_RE = re.compile(r"\s*([,.;:|])\s*")


def _normalized_text_key(text: str | None) -> str:
    normalized = normalize_spaces(text).lower()
    normalized = _PUNCTUATION_SPACING_RE.sub(r"\1", normalized)
    return normalized.strip(" ,.;:|")


def _candidate_value_key(candidate: BaseCandidate) -> str:
    """Canonical value identity independent of source location."""
    if candidate.field_name in {"cusip", "isin"}:
        return normalize_identifier_value(candidate.candidate_value)
    return _normalized_text_key(candidate.candidate_value)


def _source_area_key(candidate: BaseCandidate) -> str:
    """Coarse source identity: same block/table/path/order, regardless of span."""
    return "|".join(
        [
            candidate.source_kind or "",
            candidate.block_id or "",
            candidate.table_id or "",
            candidate.source_path or "",
            str(candidate.order),
        ]
    )


def _candidate_has_known_span(candidate: BaseCandidate) -> bool:
    return int(getattr(candidate, "match_start", -1) or -1) >= 0 and int(
        getattr(candidate, "match_end", -1) or -1
    ) >= 0


def _source_span_key(candidate: BaseCandidate) -> str:
    """Fine source identity when regex span is known; otherwise source area."""
    area = _source_area_key(candidate)
    if not _candidate_has_known_span(candidate):
        return area
    return f"{area}|{candidate.match_start}:{candidate.match_end}"


def _same_source_span(left: BaseCandidate, right: BaseCandidate) -> bool:
    """True only when two candidates point to the exact same source coordinates."""
    return (
        _candidate_has_known_span(left)
        and _candidate_has_known_span(right)
        and _source_area_key(left) == _source_area_key(right)
        and left.match_start == right.match_start
        and left.match_end == right.match_end
    )


def _candidate_values_match(left: BaseCandidate, right: BaseCandidate) -> bool:
    """True when two candidates resolve to the same normalized value identity."""
    return _candidate_value_key(left) == _candidate_value_key(right)


def _candidates_overlap(left: BaseCandidate, right: BaseCandidate) -> bool:
    """True when two known spans intersect inside the same source area."""
    if not (_candidate_has_known_span(left) and _candidate_has_known_span(right)):
        return False
    if _source_area_key(left) != _source_area_key(right):
        return False
    return max(left.match_start, right.match_start) < min(left.match_end, right.match_end)


def _same_strategy_source(left: BaseCandidate, right: BaseCandidate) -> bool:
    """True when one strategy found candidates in the same source area."""
    return (
        left.strategy_id == right.strategy_id
        and _source_area_key(left) == _source_area_key(right)
    )
