from __future__ import annotations

import re

from extractor.runtime.config import (
    get_compiled_field_value_regexes,
)
from extractor.text.normalization import normalize_spaces

_CUSIP_VALUE_RE = re.compile(r"[A-Z0-9]{8}\d")
_IDENTIFIER_CONTEXT_RE = re.compile(
    r"\b(?:CUSIP|ISIN|Common\s+Code)\b",
    re.IGNORECASE,
)
_IDENTIFIER_SPACING_RE = re.compile(r"[\s-]+")


def normalize_identifier_value(value: str) -> str:
    return (
        normalize_spaces(value)
        .upper()
        .strip(".,;:()[]{}")
        .replace(" ", "")
        .replace("-", "")
    )


def _extract_configured_value_or_none(field_name: str, text: str) -> str | None:
    cleaned = normalize_spaces(text)
    for pattern in get_compiled_field_value_regexes(field_name):
        match = pattern.search(cleaned)
        if not match:
            continue
        value = match.group(match.lastindex) if match.lastindex else match.group(0)
        value = normalize_spaces(value)
        if value:
            return value
    return None


def _extract_configured_value(field_name: str, text: str) -> str:
    return _extract_configured_value_or_none(field_name, text) or normalize_spaces(text)


def _cusip_check_digit(value: str) -> int | None:
    normalized = normalize_identifier_value(value)
    if not _CUSIP_VALUE_RE.fullmatch(normalized):
        return None

    total = 0
    for index, char in enumerate(normalized[:8], start=1):
        char_value = int(char) if char.isdigit() else ord(char) - ord("A") + 10
        if index % 2 == 0:
            char_value *= 2
        total += (char_value // 10) + (char_value % 10)
    return (10 - (total % 10)) % 10


def _has_valid_cusip_check_digit(value: str) -> bool:
    normalized = normalize_identifier_value(value)
    expected = _cusip_check_digit(normalized)
    return expected is not None and expected == int(normalized[-1])


def _identifier_checksum_bonus(field_name: str, value: str) -> tuple[float, str] | None:
    if field_name == "cusip" and _has_valid_cusip_check_digit(value):
        return 0.25, "cusip_check_digit_valid"
    return None


def _requires_configured_value(field_name: str) -> bool:
    return field_name in {"cusip", "isin"}


def _has_identifier_context(text: str) -> bool:
    return bool(_IDENTIFIER_CONTEXT_RE.search(text))


def _is_reasonable_identifier_match(
    field_name: str, match: StrategyMatch, value: str
) -> bool:
    if field_name != "cusip":
        return True
    if match.strategy_id != "cusip_loose_identifier_shape":
        return True

    context_text = " ".join(
        [
            match.evidence_text or "",
            match.region_text or "",
            match.layout_neighborhood_text or "",
        ]
    )
    if _has_identifier_context(context_text):
        return True

    visible_identifier = _IDENTIFIER_SPACING_RE.sub("", value or "")
    has_lowercase_letter = any(
        character.isalpha() and character.islower()
        for character in visible_identifier
    )
    return not has_lowercase_letter and _has_valid_cusip_check_digit(value)
