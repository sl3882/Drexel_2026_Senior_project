from __future__ import annotations

from functools import lru_cache
import re

from extractor.runtime.config import (
    get_compiled_field_normalization_rules,
    get_compiled_field_value_regexes,
)
from extractor.text.normalization import clean_text_encoding, normalize_spaces
from extractor.layers.sub_layers.core_extraction.resolution_identity import (
    _candidate_region,
    _candidate_value,
)

_BUSINESS_DAY_START_RE = re.compile(
    r"(?:\bA\s+)?[\"'\u201c\u201d]?\s*(?:Business\s+Days?|Legal\s+Holiday)\s*[\"'\u201c\u201d]?\s+"
    r"(?:means|shall\s+mean|has\s+the\s+meaning|shall\s+have\s+the\s+meaning|is)\b",
    re.IGNORECASE,
)
_MATURITY_VALUE_RE = re.compile(
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}"
    r"|\d{1,2}/\d{1,2}/\d{2,4}"
    r"|\d{4}-\d{1,2}-\d{1,2}"
    r"|20\d{2}|21\d{2}",
    re.IGNORECASE,
)
_LEGAL_HOLIDAY_RE = re.compile(r"\bLegal\s+Holiday\b", re.IGNORECASE)
_LEGAL_HOLIDAY_DEFINITION_RE = re.compile(
    r"\bLegal\s+Holiday\b.*\b(?:means|shall\s+mean|is)\b",
    re.IGNORECASE,
)
_ABBREVIATION_TOKEN_RE = re.compile(r"([A-Za-z](?:\.[A-Za-z])+|[A-Za-z]+)$")
_SENTENCE_PUNCT_WORD_RE = re.compile(r"[.;:!?]\s+\w")
_ISSUER_LEADING_STOPWORD_RE = re.compile(
    r"^(?:and|or|to|by|from|for|between|with|of|the|a|an|as|shall|means|is|that)\b",
    re.IGNORECASE,
)
_ISSUER_ENTITY_RE = re.compile(
    r"\b(?:Inc\.?|Incorporated|Corp\.?|Corporation|Company|Ltd\.?|Limited|LLC|L\.L\.C\.|LP|L\.P\.|LLP|L\.L\.P\.|PLC|S\.A\.?|Bancorp|Holdings?)\b",
    re.IGNORECASE,
)
_IDENTIFIER_SPACING_RE = re.compile(r"[\s-]+")
_MONTH_DATE_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s+(\d{4})",
    re.IGNORECASE,
)
_SLASH_DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2,4})")
_ISO_DATE_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_NUMBER_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?")
_SENTENCE_ABBREVIATIONS = {
    "co",
    "corp",
    "etc",
    "inc",
    "ltd",
    "n.a",
    "no",
    "nos",
    "st",
    "u.k",
    "u.s",
}

def _extract_value(field_name: str, candidate) -> str:
    candidate_value = _candidate_value(candidate)
    if field_name == "issuer_name" and _is_clean_issuer_candidate_value(
        candidate_value
    ):
        return candidate_value
    if field_name == "maturity_date" and _MATURITY_VALUE_RE.fullmatch(candidate_value):
        return candidate_value

    if field_name == "business_day_text":
        search_texts = [
            normalize_spaces(getattr(candidate, "expanded_evidence_text", "") or ""),
            normalize_spaces(getattr(candidate, "text", "") or ""),
            _candidate_region(candidate),
            candidate_value,
        ]
        business_day_value = _extract_business_day_value(search_texts)
        if business_day_value:
            return business_day_value
    else:
        search_texts = [candidate_value, _candidate_region(candidate)]
    for pattern in get_compiled_field_value_regexes(field_name):
        for text in search_texts:
            if not text:
                continue
            match = pattern.search(text)
            if not match:
                continue
            value = match.group(match.lastindex) if match.lastindex else match.group(0)
            value = normalize_spaces(value)
            if value:
                return value
    return candidate_value


def _extract_business_day_value(search_texts: list[str]) -> str | None:
    for text in search_texts:
        if not text:
            continue
        match = _BUSINESS_DAY_START_RE.search(text)
        if not match:
            continue
        value = _trim_definition_clause(text[match.start() :])
        if value:
            return _with_delegated_legal_holiday_definition(value, text)
    return None


def _with_delegated_legal_holiday_definition(
    business_day_value: str,
    source_text: str,
) -> str:
    if not _LEGAL_HOLIDAY_RE.search(business_day_value):
        return business_day_value
    if _LEGAL_HOLIDAY_DEFINITION_RE.search(business_day_value):
        return business_day_value

    delegate = _extract_definition_clause(source_text, "Legal Holiday")
    if not delegate:
        return business_day_value
    if normalize_spaces(delegate).casefold() in normalize_spaces(business_day_value).casefold():
        return business_day_value
    return normalize_spaces(f"{business_day_value} {delegate}")


def _extract_definition_clause(text: str, term: str) -> str | None:
    pattern = _definition_clause_pattern(term)
    match = pattern.search(text)
    if not match:
        return None
    value = _trim_definition_clause(text[match.start() :])
    return value or None


@lru_cache(maxsize=16)
def _definition_clause_pattern(term: str):
    return re.compile(
        rf"(?:\bA\s+)?[\"'\u201c\u201d]?\s*{re.escape(term)}\s*[\"'\u201c\u201d]?\s+"
        r"(?:means|shall\s+mean|has\s+the\s+meaning|shall\s+have\s+the\s+meaning|is)\b",
        re.IGNORECASE,
    )


def _trim_definition_clause(text: str, *, max_chars: int = 1400) -> str:
    value = normalize_spaces(text)
    if not value:
        return ""
    limit = min(len(value), max_chars)
    for index, char in enumerate(value[:limit]):
        if char != ".":
            continue
        if _period_ends_abbreviation(value, index):
            continue
        next_char = value[index + 1] if index + 1 < len(value) else ""
        if not next_char or next_char.isspace() or next_char in "\"'\u201c\u201d)]":
            return normalize_spaces(value[: index + 1])
    return normalize_spaces(value[:limit])


def _period_ends_abbreviation(text: str, period_index: int) -> bool:
    prefix = text[:period_index]
    token_match = _ABBREVIATION_TOKEN_RE.search(prefix)
    if not token_match:
        return False
    token = token_match.group(1).casefold()
    return token in _SENTENCE_ABBREVIATIONS or (
        len(token) == 1 and token.isalpha()
    )


def _is_clean_issuer_candidate_value(value: str) -> bool:
    text = normalize_spaces(value)
    if not text or len(text) > 180:
        return False
    if _SENTENCE_PUNCT_WORD_RE.search(text):
        return False
    if _ISSUER_LEADING_STOPWORD_RE.match(text):
        return False
    return bool(_ISSUER_ENTITY_RE.search(text))


def _normalize_value(field_name: str, value: str | None) -> str | None:
    if value is None:
        return None
    normalized = clean_text_encoding(value) or value
    for rule in get_compiled_field_normalization_rules(field_name):
        normalized = rule.regex.sub(rule.replacement, normalized)
    normalized = normalize_spaces(normalized)
    return normalized or None


def _format_cusip(value: str | None) -> str | None:
    if not value:
        return None
    compact = _IDENTIFIER_SPACING_RE.sub("", value).upper()
    if len(compact) == 9:
        return f"{compact[:6]} {compact[6:]}"
    return compact


def _normalized_identifier_value(field_name: str, value: str | None) -> str | None:
    normalized = _normalize_value(field_name, value)
    if field_name == "cusip":
        return _format_cusip(normalized)
    if normalized:
        return _IDENTIFIER_SPACING_RE.sub("", normalized).upper()
    return normalized


def _compact_identifier(value: str | None) -> str:
    return _IDENTIFIER_SPACING_RE.sub("", value or "").upper()


def _is_invalid_cusip_isin_overlap(
    value: str | None,
    related_isin_values: list[str] | None,
) -> bool:
    if not value or not related_isin_values:
        return False
    cusip = _compact_identifier(value)
    if len(cusip) != 9:
        return False
    for isin_value in related_isin_values:
        isin = _compact_identifier(isin_value)
        if len(isin) != 12 or cusip not in isin:
            continue
        if cusip != isin[2:11]:
            return True
    return False


def _normalize_maturity_date(value: str | None) -> str | None:
    if not value:
        return None
    month_match = _MONTH_DATE_RE.fullmatch(value)
    month_map = {
        "january": "01",
        "february": "02",
        "march": "03",
        "april": "04",
        "may": "05",
        "june": "06",
        "july": "07",
        "august": "08",
        "september": "09",
        "october": "10",
        "november": "11",
        "december": "12",
    }
    if month_match:
        month_name, day, year = month_match.groups()
        return f"{month_map[month_name.lower()]}/{int(day):02d}/{year}"

    slash_match = _SLASH_DATE_RE.fullmatch(value)
    if slash_match:
        month, day, year = slash_match.groups()
        if len(year) == 2:
            year = f"20{year}"
        return f"{int(month):02d}/{int(day):02d}/{year}"

    iso_match = _ISO_DATE_RE.fullmatch(value)
    if iso_match:
        year, month, day = iso_match.groups()
        return f"{int(month):02d}/{int(day):02d}/{year}"
    return value


def _maturity_display_value(value: str | None) -> str | None:
    if not value:
        return None
    normalized = _normalize_maturity_date(value)
    return normalized or value


def _currency_for(value: str | None) -> str | None:
    if not value:
        return None
    stripped = value.strip()
    if stripped.startswith(("C$", "CA$")):
        return "CAD"
    if stripped.startswith("US$") or stripped.startswith("$"):
        return "USD"
    if stripped.startswith("\u20ac"):
        return "EUR"
    if stripped.startswith("\u00a3"):
        return "GBP"
    if "dollars" in stripped.lower():
        return "USD"
    return None


def _unscaled_amount(value: str | None) -> int | None:
    if not value:
        return None
    lower = value.lower()
    number_match = _NUMBER_RE.search(value)
    if not number_match:
        return None
    number = float(number_match.group(0).replace(",", ""))
    if "billion" in lower:
        number *= 1_000_000_000
    elif "million" in lower:
        number *= 1_000_000
    return int(number)
