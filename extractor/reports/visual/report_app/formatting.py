from __future__ import annotations

from typing import Any


def field_display_name(field_name: str) -> str:
    cleaned = field_name
    for suffix in ("_text", "_description", "_name", "_date", "_rate"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)]
            break
    if cleaned in {"cusip", "isin"}:
        return cleaned.upper()
    return " ".join(part.capitalize() for part in cleaned.split("_"))


def humanize_signal(signal_id: str) -> str:
    return signal_id.replace("_", " ").strip() or "Unnamed"


def humanize_label(value: str) -> str:
    return value.replace("_", " ").strip().capitalize()


def format_score(score: float | int | None) -> str:
    if score is None:
        return "0"
    rounded = round(float(score), 3)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.3f}".rstrip("0").rstrip(".")


def format_signed_score(score: Any) -> str:
    if score is None:
        return ""
    value = float(score)
    formatted = format_score(value)
    if value > 0:
        return f"+{formatted}"
    return formatted


def truncate(value: object, limit: int) -> str:
    clean = " ".join(str(value).split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3].rstrip() + "..."
