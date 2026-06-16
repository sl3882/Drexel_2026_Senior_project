from __future__ import annotations

import re
from typing import TypeVar

from extractor.runtime.config import get_shared_setting

T = TypeVar("T")

_MOJIBAKE_MARKERS = (
    "\u00c3",
    "\u00c2",
    "\u00e2",
)

_LITERAL_MOJIBAKE_REPLACEMENTS = {
    "\u00c3\u00a2\u00e2\u201a\u00ac\u00c5\u201c": "\u201c",
    "\u00c3\u00a2\u00e2\u201a\u00ac\u009d": "\u201d",
    "\u00e2\u20ac\u0153": "\u201c",
    "\u00e2\u20ac\u009d": "\u201d",
    "\u00e2\u20ac\u02dc": "\u2018",
    "\u00e2\u20ac\u2122": "\u2019",
    "\u00e2\u20ac\u201c": "\u2013",
    "\u00e2\u20ac\u201d": "\u2014",
    "\u00e2\u20ac\u00a6": "\u2026",
    "\u00c2\u00a3": "\u00a3",
    "\u00c2\u00a7": "\u00a7",
    "\u00c2": "",
}


def typed_result(value: object, expected_type: type[T]) -> T:
    if not isinstance(value, expected_type):
        raise TypeError(
            f"Expected {expected_type.__name__}, received {type(value).__name__}."
        )
    return value


def clean_text_encoding(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned = repair_mojibake(text)
    replacements = get_shared_setting("text_normalization_replacements", {})
    for source, target in replacements.items():
        cleaned = cleaned.replace(source, target)
    return repair_mojibake(cleaned)


def normalize_spaces(text: str | None) -> str:
    return re.sub(r"\s+", " ", clean_text_encoding(text) or "").strip()


def repair_mojibake(text: str) -> str:
    repaired = text
    for _ in range(4):
        next_value = _repair_mojibake_once(repaired)
        if next_value == repaired:
            break
        repaired = next_value
    return repaired


def _repair_mojibake_once(text: str) -> str:
    if not any(marker in text for marker in _MOJIBAKE_MARKERS):
        return text
    try:
        repaired = _encode_mojibake_bytes(text).decode("utf-8")
    except UnicodeError:
        repaired = _literal_mojibake_replacements(text)
    return repaired if _mojibake_score(repaired) < _mojibake_score(text) else text


def _encode_mojibake_bytes(text: str) -> bytes:
    encoded = bytearray()
    for character in text:
        codepoint = ord(character)
        if codepoint <= 0xFF:
            encoded.append(codepoint)
        else:
            encoded.extend(character.encode("cp1252"))
    return bytes(encoded)


def _literal_mojibake_replacements(text: str) -> str:
    repaired = text
    for bad, good in _LITERAL_MOJIBAKE_REPLACEMENTS.items():
        repaired = repaired.replace(bad, good)
    return repaired


def _mojibake_score(text: str) -> int:
    return sum(text.count(marker) for marker in _MOJIBAKE_MARKERS)
