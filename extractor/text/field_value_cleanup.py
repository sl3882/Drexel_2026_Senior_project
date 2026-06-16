from __future__ import annotations

import re

from extractor.text.normalization import normalize_spaces


def dedupe_security_values(securities: list[str]) -> list[str]:
    kept: list[str] = []
    for security in _ordered_clean_values(securities):
        if not _is_redundant_generic_security(security, securities):
            kept.append(security)
    return kept


def dedupe_governing_law_values(values: list[str]) -> list[str]:
    kept: list[str] = []
    seen_keys: set[str] = set()
    for value in _ordered_clean_values(values):
        key = _governing_law_key(value)
        if key and key in seen_keys:
            continue
        kept.append(value)
        if key:
            seen_keys.add(key)
    return kept


def _ordered_clean_values(values: list[str]) -> list[str]:
    clean_values: list[str] = []
    seen: set[str] = set()
    for value in values:
        clean = normalize_spaces(str(value))
        key = clean.casefold()
        if clean and key not in seen:
            clean_values.append(clean)
            seen.add(key)
    return clean_values


def _is_redundant_generic_security(security: str, securities: list[str]) -> bool:
    key = _security_key(security)
    year = _year(security)
    if not key or not year:
        return False
    for other in _ordered_clean_values(securities):
        if other == security or _year(other) != year:
            continue
        other_key = _security_key(other)
        if key in other_key and _is_more_specific_security(other, security):
            return True
    return False


def _is_more_specific_security(candidate: str, reference: str) -> bool:
    return (
        len(normalize_spaces(candidate)) > len(normalize_spaces(reference))
        and bool(_coupon_key(candidate) or _priority_descriptor(candidate))
    )


def _priority_descriptor(value: str) -> bool:
    return bool(
        re.search(
            r"\b(?:Senior|Secured|Unsecured|Subordinated|First\s+Lien|Second\s+Lien)\b",
            normalize_spaces(value),
            flags=re.IGNORECASE,
        )
    )


def _security_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", normalize_spaces(value).lower()).strip()


def _coupon_key(value: str) -> str:
    match = re.search(r"\b(\d+(?:\.\d+)?)\s*%", normalize_spaces(value))
    if not match:
        return ""
    return f"{float(match.group(1)):.6f}"


def _year(value: str) -> str:
    match = re.search(r"\b(20\d{2}|21\d{2})\b", normalize_spaces(value))
    return match.group(1) if match else ""


def _governing_law_key(value: str) -> str:
    text = normalize_spaces(value).casefold()
    for pattern in (
        r"\b(?:shall|will|is|are)\s+be\s+governed\b",
        r"\bgoverned\s+by\b",
        r"\bconstrued\s+in\s+accordance\s+with\b",
    ):
        match = re.search(pattern, text)
        if match:
            return _compact_key(text[match.start() :])
    return _compact_key(text)


def _compact_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", normalize_spaces(value).casefold())
