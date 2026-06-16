from __future__ import annotations

from functools import lru_cache
import re

from extractor.runtime.config import load_reference_mapping_config
from extractor.text.normalization import normalize_spaces

_COUPON_RATE_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")
_YEAR_RE = re.compile(r"\b(20\d{2}|21\d{2})\b")
_SECURITY_INSTRUMENT_RE = re.compile(
    r"\b(notes?|bonds?|debentures?|capital\s+notes?)\b"
)
_SECURITY_DESCRIPTOR_PATTERNS = (
    ("first_lien", re.compile(r"\bfirst\s+lien\b")),
    ("second_lien", re.compile(r"\bsecond\s+lien\b")),
    ("senior", re.compile(r"\bsenior\b")),
    ("secured", re.compile(r"\bsecured\b")),
    ("unsecured", re.compile(r"\bunsecured\b")),
    ("subordinated", re.compile(r"\bsubordinated\b")),
    ("fixed_rate_reset", re.compile(r"\bfixed\s+rate\s+reset\b")),
    ("limited_recourse", re.compile(r"\blimited\s+recourse\b")),
    ("global", re.compile(r"\bglobal\b")),
)
_SERIES_RE = re.compile(r"\bseries\s+([a-z0-9-]+)\b")
_NOTES_RE = re.compile(r"\bnotes\b")
_BONDS_RE = re.compile(r"\bbonds\b")
_DEBENTURES_RE = re.compile(r"\bdebentures\b")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_IDENTIFIER_SPACING_RE = re.compile(r"[\s-]+")


@lru_cache(maxsize=512)
def _location_name_re(location: str):
    return re.compile(rf"\b{re.escape(location)}\b", re.IGNORECASE)


def _candidate_value(candidate) -> str:
    return normalize_spaces(
        getattr(candidate, "candidate_value", "")
        or getattr(candidate, "text", "")
        or getattr(candidate, "raw_value", "")
        or getattr(candidate, "name", "")
        or getattr(candidate, "security_description", "")
        or getattr(candidate, "value", "")
    )


def _candidate_region(candidate) -> str:
    return normalize_spaces(
        getattr(candidate, "region_text", "") or _candidate_value(candidate)
    )


def _security_identity_key(text: str | None) -> str:
    normalized = normalize_spaces(text).lower()
    rate_match = _COUPON_RATE_RE.search(normalized)
    year_match = _YEAR_RE.search(normalized)
    instrument_match = _SECURITY_INSTRUMENT_RE.search(normalized)

    if rate_match and year_match and instrument_match:
        rate = rate_match.group(1).rstrip("0").rstrip(".") or "0"
        year = year_match.group(1)
        instrument_text = instrument_match.group(1)
        if "capital" in instrument_text:
            instrument = "capital_note"
        elif instrument_text.startswith("bond"):
            instrument = "bond"
        elif instrument_text.startswith("debenture"):
            instrument = "debenture"
        else:
            instrument = "note"

        descriptors = [
            label
            for label, pattern in _SECURITY_DESCRIPTOR_PATTERNS
            if pattern.search(normalized)
        ]
        series_match = _SERIES_RE.search(normalized)
        series = series_match.group(1) if series_match else ""
        return "|".join(
            part
            for part in [
                f"rate:{rate}",
                f"instrument:{instrument}",
                f"year:{year}",
                f"series:{series}" if series else "",
                "descriptors:" + ",".join(descriptors) if descriptors else "",
            ]
            if part
        )

    singularized = _NOTES_RE.sub("note", normalized)
    singularized = _BONDS_RE.sub("bond", singularized)
    singularized = _DEBENTURES_RE.sub("debenture", singularized)
    return _NON_ALNUM_RE.sub("", singularized)


def _security_rate_year_key(text: str | None) -> tuple[str, str]:
    normalized = normalize_spaces(text)
    rate_match = _COUPON_RATE_RE.search(normalized)
    year_match = _YEAR_RE.search(normalized)
    return (
        rate_match.group(1) if rate_match else "",
        year_match.group(1) if year_match else "",
    )


def _coupon_identity_key(text: str | None) -> str:
    normalized = normalize_spaces(text)
    match = _COUPON_RATE_RE.search(normalized)
    if not match:
        return ""
    value = match.group(1).rstrip("0").rstrip(".")
    return value or "0"


def _maturity_identity_key(text: str | None) -> str:
    normalized = normalize_spaces(text)
    year_match = _YEAR_RE.search(normalized)
    if not year_match:
        return normalized.lower()
    return year_match.group(1)


def _issue_size_identity_key(text: str | None) -> str:
    from extractor.layers.sub_layers.core_extraction.resolution_values import (
        _currency_for,
        _unscaled_amount,
    )

    unscaled = _unscaled_amount(text)
    currency = _currency_for(text) or ""
    if unscaled is None:
        return normalize_spaces(text).lower()
    return f"{currency}:{unscaled}"


def _field_identity_key(field_name: str, value: str | None) -> str:
    if field_name in {"cusip", "isin"}:
        return _IDENTIFIER_SPACING_RE.sub("", normalize_spaces(value)).casefold()
    if field_name == "coupon_rate":
        return _coupon_identity_key(value)
    if field_name == "maturity_date":
        return _maturity_identity_key(value)
    if field_name == "security_description":
        return _security_identity_key(value)
    if field_name == "issue_size":
        return _issue_size_identity_key(value)
    return normalize_spaces(value).lower()


def _has_reason(candidate, reason: str) -> bool:
    return reason in getattr(candidate, "score_reasons", [])


def _mapped_business_day_locations(text: str | None) -> list[str]:
    if not text:
        return []
    mapping = load_reference_mapping_config("calendar").get("location_mapping", {})
    if not isinstance(mapping, dict):
        return []
    return [
        location
        for location in mapping
        if isinstance(location, str)
        and _location_name_re(location).search(text)
    ]
