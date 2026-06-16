from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from extractor.text.normalization import normalize_spaces


def value_identity_key(field_name: str, value: object) -> str:
    text = normalize_spaces(str(value or ""))
    if not text:
        return ""
    if field_name in {"cusip", "isin"}:
        return re.sub(r"[^A-Za-z0-9]+", "", text).upper()
    if field_name == "coupon_rate":
        return _numeric_percent_key(text)
    if field_name == "security_description":
        return _security_key(text)
    return re.sub(r"[\W_]+", "", text).casefold()


def ordered_distinct_values(field_name: str, values: list[object] | tuple[object, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    distinct: list[str] = []
    for value in values:
        text = normalize_spaces(str(value or ""))
        key = value_identity_key(field_name, text)
        if not text or not key or key in seen:
            continue
        seen.add(key)
        distinct.append(text)
    return tuple(distinct)


def _numeric_percent_key(value: str) -> str:
    match = re.search(r"(\d+(?:\.\d+)?)", value)
    if not match:
        return re.sub(r"[\W_]+", "", value).casefold()
    try:
        number = Decimal(match.group(1)).normalize()
    except InvalidOperation:
        return match.group(1)
    return f"{number}%"


def _security_key(value: str) -> str:
    text = value.casefold()
    text = re.sub(r"\bnotes\b", "note", text)
    text = re.sub(r"\bbonds\b", "bond", text)
    text = re.sub(r"\bdebentures\b", "debenture", text)
    return re.sub(r"[^a-z0-9]+", "", text)
