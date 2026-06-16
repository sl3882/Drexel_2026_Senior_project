from __future__ import annotations

from typing import Optional

from extractor.runtime.config import get_required_profile_fields, get_shared_setting
from extractor.lib.flags import Flag, FlagName, FlagType, make_flag
from extractor.layers.sub_layers.core_extraction.resolved_models import (
    ResolvedBusinessDay,
    ResolvedCoupon,
    ResolvedGoverningLaw,
    ResolvedIdentifiers,
    ResolvedIssuer,
    ResolvedIssueSize,
    ResolvedSecurity,
)

def _score_or_zero(value: Optional[float]) -> float:
    return float(value or 0.0)


def _average_found_scores(items: list[tuple[bool, float | None]]) -> float | None:
    scores = [float(score) for found, score in items if found and score is not None]
    if not scores:
        return None
    return sum(scores) / len(scores)


def _required_confidence_items(
    field_scores: dict[str, tuple[bool, float | None]],
) -> list[tuple[bool, float | None]]:
    required_fields = set(get_required_profile_fields())
    return [
        item
        for field_name, item in field_scores.items()
        if field_name in required_fields
    ]


def _optional_confidence_items(
    field_scores: dict[str, tuple[bool, float | None]],
) -> list[tuple[bool, float | None]]:
    required_fields = set(get_required_profile_fields())
    return [
        item
        for field_name, item in field_scores.items()
        if field_name not in required_fields
    ]


def compute_overall_confidence(
    business_day: ResolvedBusinessDay,
    security: ResolvedSecurity,
    issuer: ResolvedIssuer,
    maturity_precision: Optional[str],
    maturity_score: float | None,
    identifiers: ResolvedIdentifiers,
    coupon: ResolvedCoupon,
    issue_size: ResolvedIssueSize,
    governing_law: ResolvedGoverningLaw | None = None,
) -> tuple[float, list[str], list[Flag]]:
    field_scores = {
        "business_day_text": (bool(business_day.text), business_day.score),
        "security_description": (
            bool(security.security_description),
            security.score,
        ),
        "issuer_name": (bool(issuer.name), issuer.score),
        "maturity_date": (bool(maturity_precision), maturity_score),
        "cusip": (bool(identifiers.cusip), identifiers.cusip_score),
        "isin": (bool(identifiers.isin), identifiers.isin_score),
        "coupon_rate": (bool(coupon.values), coupon.score),
        "issue_size": (bool(issue_size.values), issue_size.score),
    }
    if governing_law is not None:
        field_scores["governing_law"] = (
            bool(governing_law.values),
            governing_law.score,
        )
    required_average = _average_found_scores(_required_confidence_items(field_scores))
    optional_average = _average_found_scores(_optional_confidence_items(field_scores))
    if required_average is None:
        overall = 0.0
    elif optional_average is None:
        overall = required_average
    else:
        overall = ((required_average * 10) + optional_average) / 11
    overall = min(1.0, round(overall, 4))

    reasons: list[str] = []
    flags: list[Flag] = []
    if business_day.text:
        reasons.append("business_day_present")
    if security.security_description:
        reasons.append("security_present")
    if issuer.name:
        reasons.append("issuer_present")
    if maturity_precision:
        reasons.append("maturity_present")
    if identifiers.cusip or identifiers.isin:
        reasons.append("identifier_present")
    if coupon.values:
        reasons.append("coupon_present")
    if issue_size.values:
        reasons.append("issue_size_present")
    if governing_law is not None and governing_law.values:
        reasons.append("governing_law_present")

    low_threshold = get_shared_setting("overall_confidence_thresholds", {}).get(
        "low_overall_confidence", 0.6
    )
    if overall < low_threshold:
        flags.append(
            make_flag(
                name=FlagName.LOW_OVERALL_CONFIDENCE,
                label="Low overall confidence",
                message="The resolved fields produced a low overall confidence score.",
                flag_type=FlagType.WARNING,
                source_step="Resolve Fields",
                details={"overall_confidence": overall, "threshold": low_threshold},
            )
        )
    return overall, reasons, flags
