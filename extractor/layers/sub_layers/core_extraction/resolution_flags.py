from __future__ import annotations

from extractor.runtime.config import get_field_definition
from extractor.lib.flags import Flag, FlagType, make_flag
from extractor.layers.sub_layers.core_extraction.resolution_identity import _field_identity_key
from extractor.layers.sub_layers.core_extraction.resolution_selection import (
    _allows_multi_value,
    _max_multi_values,
    _multi_value_config,
    _sort_key,
    _strong_score_for,
    _usable_candidates,
)
from extractor.layers.sub_layers.core_extraction.resolution_values import (
    _extract_value,
    _normalize_value,
)
from extractor.layers.sub_layers.core_extraction.resolution_identity import (
    _coupon_identity_key,
    _issue_size_identity_key,
    _maturity_identity_key,
    _security_identity_key,
    _security_rate_year_key,
)

def _resolution_reasons(
    field_name: str, candidate, extracted_value: str | None
) -> list[str]:
    return list(dict.fromkeys(getattr(candidate, "score_reasons", [])))


def _candidate_flags(candidate) -> list[Flag]:
    return list(getattr(candidate, "flags", []) or [])


def _selected_flags(candidates: list) -> list[Flag]:
    flags: list[Flag] = []
    seen: set[tuple[str, str]] = set()
    for candidate in candidates:
        for flag in _candidate_flags(candidate):
            key = (str(getattr(flag, "name", "")), str(getattr(flag, "label", "")))
            if key in seen:
                continue
            seen.add(key)
            flags.append(flag)
    return flags


def _field_display_name(field_name: str) -> str:
    definition = get_field_definition(field_name)
    configured = str(definition.get("description", "") or "").strip()
    if configured:
        return configured.rstrip(".")
    return field_name.replace("_", " ")


def _top_score_tie_warning(field_name: str, candidates: list, selected) -> Flag | None:
    if selected is None or _allows_multi_value(field_name):
        return None

    selected_score = float(getattr(selected, "score", 0.0) or 0.0)
    usable = _usable_candidates(field_name, candidates)
    tied = [
        candidate
        for candidate in usable
        if abs(float(getattr(candidate, "score", 0.0) or 0.0) - selected_score)
        < 0.000001
    ]
    if len(tied) <= 1:
        return None

    distinct_values: dict[str, str] = {}
    for candidate in tied:
        extracted = _normalize_value(field_name, _extract_value(field_name, candidate))
        key = _field_identity_key(field_name, extracted)
        if key:
            distinct_values.setdefault(key, extracted or "")

    if len(distinct_values) <= 1:
        return None

    label = _field_display_name(field_name)
    return make_flag(
        name=f"tied_top_{field_name}_candidates",
        label=f"Tied top {field_name.replace('_', ' ')} candidates",
        message=(
            f"Multiple distinct {label.lower()} candidates have the same top score; "
            "the earliest/best sorted candidate was selected."
        ),
        flag_type=FlagType.WARNING,
        source_step="Resolve Fields",
        details={
            "field": field_name,
            "score": selected_score,
            "candidates": [value for value in distinct_values.values() if value],
        },
    )


def _resolved_candidate_flags(
    field_name: str, candidates: list, selected
) -> list[Flag]:
    flags = _candidate_flags(selected)
    tie_warning = _top_score_tie_warning(field_name, candidates, selected)
    if tie_warning is not None:
        flags.append(tie_warning)
    return flags


def _multiple_high_score_security_resolution(
    candidates: list,
) -> tuple[bool, list[str], object | None, Flag | None, list[str]]:
    config = _multi_value_config("security_description")
    if not config:
        return False, [], None, None, []

    minimum_score = _strong_score_for("security_description")
    max_values = _max_multi_values("security_description")
    high_score_candidates = [
        candidate
        for candidate in _usable_candidates("security_description", candidates)
        if float(getattr(candidate, "score", 0.0) or 0.0) >= minimum_score
    ]

    distinct_values: dict[str, str] = {}
    rate_year_keys: set[tuple[str, str]] = set()
    for candidate in high_score_candidates:
        extracted = _normalize_value(
            "security_description", _extract_value("security_description", candidate)
        )
        key = _security_identity_key(extracted)
        if key:
            distinct_values.setdefault(key, extracted or "")
        rate_year_key = _security_rate_year_key(extracted)
        if any(rate_year_key):
            rate_year_keys.add(rate_year_key)

    if len(distinct_values) <= max_values or (
        rate_year_keys and len(rate_year_keys) <= max_values
    ):
        return False, [], None, None, []

    best = sorted(
        high_score_candidates,
        key=lambda item: _sort_key("security_description", item),
        reverse=True,
    )[0]
    reason = str(
        config.get("overflow_reason") or "too_many_high_score_security_candidates"
    )
    values = sorted(value for value in distinct_values.values() if value)
    reasons = [
        reason,
        f"security_candidate_count:{len(values)}",
    ]
    flag = make_flag(
        name=reason,
        flag_type=FlagType.MANUAL_REVIEW,
        label="Too many high-score security descriptions",
        message="More security descriptions scored highly than the configured multi-value limit.",
        source_step="Resolve Fields",
        details={
            "field": "security_description",
            "security_candidates": values,
            "max_values": max_values,
        },
    )
    return True, reasons, best, flag, values


def _too_many_high_score_coupon_resolution(
    candidates: list,
) -> tuple[bool, list[str], object | None, Flag | None, list[str]]:
    config = _multi_value_config("coupon_rate")
    if not config:
        return False, [], None, None, []

    minimum_score = _strong_score_for("coupon_rate")
    max_values = _max_multi_values("coupon_rate")
    high_score_candidates = [
        candidate
        for candidate in _usable_candidates("coupon_rate", candidates)
        if float(getattr(candidate, "score", 0.0) or 0.0) >= minimum_score
    ]

    distinct_values: dict[str, str] = {}
    for candidate in high_score_candidates:
        extracted = _normalize_value(
            "coupon_rate", _extract_value("coupon_rate", candidate)
        )
        key = _coupon_identity_key(extracted)
        if key:
            distinct_values.setdefault(key, extracted or "")

    if len(distinct_values) <= max_values:
        return False, [], None, None, []

    best = sorted(
        high_score_candidates,
        key=lambda item: _sort_key("coupon_rate", item),
        reverse=True,
    )[0]
    reason = str(
        config.get("overflow_reason") or "too_many_high_score_coupon_candidates"
    )
    values = sorted(value for value in distinct_values.values() if value)
    reasons = [
        reason,
        f"coupon_candidate_count:{len(values)}",
    ]
    flag = make_flag(
        name=reason,
        flag_type=FlagType.MANUAL_REVIEW,
        label="Too many high-score coupon rates",
        message="More coupon rates scored highly than the configured multi-value limit.",
        source_step="Resolve Fields",
        details={
            "field": "coupon_rate",
            "coupon_candidates": values,
            "max_values": max_values,
        },
    )
    return True, reasons, best, flag, values


def _too_many_high_score_maturity_resolution(
    candidates: list,
) -> tuple[bool, list[str], object | None, Flag | None, list[str]]:
    config = _multi_value_config("maturity_date")
    if not config:
        return False, [], None, None, []

    minimum_score = _strong_score_for("maturity_date")
    max_values = _max_multi_values("maturity_date")
    high_score_candidates = [
        candidate
        for candidate in _usable_candidates("maturity_date", candidates)
        if float(getattr(candidate, "score", 0.0) or 0.0) >= minimum_score
    ]

    distinct_values: dict[str, str] = {}
    for candidate in sorted(
        high_score_candidates,
        key=lambda item: _sort_key("maturity_date", item),
        reverse=True,
    ):
        extracted = _normalize_value(
            "maturity_date", _extract_value("maturity_date", candidate)
        )
        key = _maturity_identity_key(extracted)
        if key:
            distinct_values.setdefault(key, extracted or "")

    if len(distinct_values) <= max_values:
        return False, [], None, None, []

    best = sorted(
        high_score_candidates,
        key=lambda item: _sort_key("maturity_date", item),
        reverse=True,
    )[0]
    reason = str(
        config.get("overflow_reason") or "too_many_high_score_maturity_candidates"
    )
    values = list(distinct_values.values())
    reasons = [
        reason,
        f"maturity_candidate_count:{len(values)}",
    ]
    flag = make_flag(
        name=reason,
        flag_type=FlagType.MANUAL_REVIEW,
        label="Too many high-score maturities",
        message="More maturity values scored highly than the configured multi-value limit.",
        source_step="Resolve Fields",
        details={
            "field": "maturity_date",
            "maturity_candidates": values,
            "max_values": max_values,
        },
    )
    return True, reasons, best, flag, values


def _too_many_high_score_issue_size_resolution(
    candidates: list,
) -> tuple[bool, list[str], object | None, Flag | None, list[str]]:
    config = _multi_value_config("issue_size")
    if not config:
        return False, [], None, None, []

    minimum_score = _strong_score_for("issue_size")
    max_values = _max_multi_values("issue_size")
    high_score_candidates = [
        candidate
        for candidate in _usable_candidates("issue_size", candidates)
        if float(getattr(candidate, "score", 0.0) or 0.0) >= minimum_score
    ]

    distinct_values: dict[str, str] = {}
    for candidate in sorted(
        high_score_candidates,
        key=lambda item: _sort_key("issue_size", item),
        reverse=True,
    ):
        extracted = _normalize_value(
            "issue_size", _extract_value("issue_size", candidate)
        )
        key = _issue_size_identity_key(extracted)
        if key:
            distinct_values.setdefault(key, extracted or "")

    if len(distinct_values) <= max_values:
        return False, [], None, None, []

    best = sorted(
        high_score_candidates,
        key=lambda item: _sort_key("issue_size", item),
        reverse=True,
    )[0]
    reason = str(
        config.get("overflow_reason") or "too_many_high_score_issue_size_candidates"
    )
    values = list(distinct_values.values())
    reasons = [
        reason,
        f"issue_size_candidate_count:{len(values)}",
    ]
    flag = make_flag(
        name=reason,
        flag_type=FlagType.MANUAL_REVIEW,
        label="Too many high-score issue sizes",
        message="More issue size values scored highly than the configured multi-value limit.",
        source_step="Resolve Fields",
        details={
            "field": "issue_size",
            "issue_size_candidates": values,
            "max_values": max_values,
        },
    )
    return True, reasons, best, flag, values
