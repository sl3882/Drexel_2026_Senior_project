from __future__ import annotations

import re

from extractor.runtime.config import get_field_definition, get_field_scoring_policy
from extractor.lib.flags import FlagType
from extractor.layers.sub_layers.core_extraction.resolution_identity import (
    _candidate_region,
    _candidate_value,
    _field_identity_key,
    _mapped_business_day_locations,
)
from extractor.layers.sub_layers.core_extraction.resolution_values import (
    _extract_value,
    _normalize_value,
    _unscaled_amount,
)

_FULL_DATE_RE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}\b"
    r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b"
    r"|\b\d{4}-\d{1,2}-\d{1,2}\b",
    re.IGNORECASE,
)


def _minimum_score_for(field_name: str) -> float:
    policy = get_field_scoring_policy(field_name)
    return float(policy.get("minimum_resolve_score", 0.0) or 0.0)


def _strong_score_for(field_name: str) -> float:
    policy = get_field_scoring_policy(field_name)
    return float(policy.get("strong_candidate_score", 0.9) or 0.9)


def _multi_value_config(field_name: str) -> dict:
    return get_field_definition(field_name).get("resolution", {}).get("multi_value", {})


def _allows_multi_value(field_name: str) -> bool:
    return bool(_multi_value_config(field_name).get("allowed", False))


def _max_multi_values(field_name: str) -> int:
    return int(_multi_value_config(field_name).get("max_values", 1) or 1)


def _source_rank(candidate) -> int:
    source_kind = getattr(candidate, "source_kind", "")
    if source_kind == "block":
        return 2
    if source_kind == "table":
        return 1
    return 0


def _sort_metadata(field_name: str, candidate) -> dict[str, int | float]:
    region = _candidate_region(candidate)
    value = _candidate_value(candidate)
    reasons = set(getattr(candidate, "score_reasons", []))
    return {
        "full_date_desc": (
            1
            if _FULL_DATE_RE.search(value)
            else 0
        ),
        "definition_verb_near_business_day_desc": (
            1 if "definition_verb" in reasons else 0
        ),
        "mapped_location_count_desc": len(_mapped_business_day_locations(region)),
        "source_specificity_desc": _source_rank(candidate),
        "preferred_source_desc": _source_rank(candidate),
        "issuer_role_context_desc": 1 if "as_issuer_role_context" in reasons else 0,
        "label_context_desc": 1 if any("label" in reason for reason in reasons) else 0,
        "company_definition_context_desc": (
            1 if "company_defined_term_context" in reasons else 0
        ),
        "aggregate_principal_context_desc": (
            1 if "aggregate_principal_amount_context" in reasons else 0
        ),
        "security_title_context_desc": (
            1
            if any("title" in reason or "security" in reason for reason in reasons)
            else 0
        ),
        "stated_maturity_context_desc": 1 if "stated_maturity_label" in reasons else 0,
        "maturity_date_context_desc": 1 if "maturity_date_label" in reasons else 0,
        "principal_payment_context_desc": (
            1 if "principal_payment_context" in reasons else 0
        ),
        "specificity_desc": len(reasons),
        "coupon_context_desc": 1 if "coupon_rate_in_title" in reasons else 0,
        "maturity_year_context_desc": 1 if "maturity_year_context" in reasons else 0,
        "security_label_context_desc": 1 if "security_label_context" in reasons else 0,
        "governing_law_context_desc": (
            1
            if any(
                reason
                in {
                    "governed_by_phrase",
                    "construed_in_accordance_phrase",
                    "governing_law_heading",
                }
                for reason in reasons
            )
            else 0
        ),
    }


def _sort_key(field_name: str, candidate):
    sort_policy = (
        get_field_definition(field_name)
        .get("resolution", {})
        .get("sort", ["score_desc", "earlier_order_asc"])
    )
    metadata = _sort_metadata(field_name, candidate)
    parts: list[float | int] = []
    for key in sort_policy:
        if key == "score_desc":
            parts.append(float(getattr(candidate, "score", 0.0) or 0.0))
        elif key == "earlier_order_asc":
            parts.append(-int(getattr(candidate, "order", 10**9) or 10**9))
        else:
            parts.append(metadata.get(key, 0))
    return tuple(parts)


def _candidate_has_manual_review_flag(candidate) -> bool:
    return any(
        getattr(getattr(flag, "type", ""), "value", getattr(flag, "type", ""))
        == FlagType.MANUAL_REVIEW.value
        for flag in getattr(candidate, "flags", []) or []
    )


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


def _usable_candidates(field_name: str, candidates: list) -> list:
    return [
        candidate
        for candidate in candidates
        if float(getattr(candidate, "score", 0.0) or 0.0)
        >= _minimum_score_for(field_name)
        and _passes_field_value_constraints(field_name, candidate)
    ]


def _strong_candidates(field_name: str, candidates: list) -> list:
    return [
        candidate
        for candidate in candidates
        if float(getattr(candidate, "score", 0.0) or 0.0)
        >= _strong_score_for(field_name)
        and _passes_field_value_constraints(field_name, candidate)
    ]


def _passes_field_value_constraints(field_name: str, candidate) -> bool:
    if field_name != "issue_size":
        return True
    extracted = _normalize_value(field_name, _extract_value(field_name, candidate))
    return _passes_issue_size_amount_floor(extracted)


def _passes_issue_size_amount_floor(value: str | None) -> bool:
    minimum = (
        get_field_definition("issue_size")
        .get("resolution", {})
        .get("minimum_unscaled_amount")
    )
    if minimum in {None, ""}:
        return True
    unscaled = _unscaled_amount(value)
    if unscaled is None:
        return False
    return unscaled >= int(minimum)


def _best_rejected_candidate(candidates: list):
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda item: (
            float(getattr(item, "score", 0.0) or 0.0),
            -int(getattr(item, "order", 10**9) or 10**9),
        ),
        reverse=True,
    )[0]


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


def _distinct_issue_size_candidates(candidates: list) -> list:
    strong_selected = _distinct_candidates("issue_size", candidates, strong_only=True)
    if len(strong_selected) > 1:
        return strong_selected

    usable = _usable_candidates("issue_size", candidates)
    if not usable:
        return strong_selected

    sorted_usable = sorted(
        usable,
        key=lambda item: _sort_key("issue_size", item),
        reverse=True,
    )
    best_score = float(getattr(sorted_usable[0], "score", 0.0) or 0.0)
    config = _multi_value_config("issue_size")
    near_strong_delta = float(config.get("near_strong_score_delta", 0.05) or 0.0)
    if best_score < (_strong_score_for("issue_size") - near_strong_delta):
        return strong_selected

    tied_top = [
        candidate
        for candidate in sorted_usable
        if abs(float(getattr(candidate, "score", 0.0) or 0.0) - best_score)
        < 0.000001
    ]
    if len(tied_top) <= 1:
        return strong_selected
    return _distinct_candidates("issue_size", tied_top)


def _missing_reasons(field_name: str, candidates: list) -> list[str]:
    if not candidates:
        return ["no_candidates"]
    best = _best_rejected_candidate(candidates)
    return [
        "best_candidate_below_minimum_score",
        f"minimum_score:{_minimum_score_for(field_name)}",
        f"best_score:{getattr(best, 'score', 0.0) if best else 0.0}",
    ]
