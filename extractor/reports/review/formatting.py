from __future__ import annotations

from extractor.text.normalization import normalize_spaces
from extractor.lib.reports.single_extraction_report import ExtractionResult
from extractor.reports.review.models import FIELD_MAPPING


def _match_key(value: str) -> str:
    return "".join(ch for ch in normalize_spaces(value).casefold() if ch.isalnum())

def _flag_labels(flags) -> str:
    labels = []
    for flag in list(flags or []):
        label = normalize_spaces(str(getattr(flag, "label", "") or ""))
        if not label:
            label = normalize_spaces(str(getattr(flag, "name", "") or ""))
        if label:
            labels.append(label)
    return _join_values(_ordered_unique(labels))

def _join_values(values) -> str:
    return "; ".join(
        normalize_spaces(str(value))
        for value in values
        if normalize_spaces(str(value))
    )

def _field_label(field_name: str) -> str:
    return FIELD_MAPPING.get(field_name, field_name.replace("_", " ").title())

def _status_text(status) -> str:
    value = str(getattr(status, "value", status or "unknown"))
    return value.replace("_", " ")

def _decision_value(decision) -> str:
    return str(getattr(decision, "value", decision or "")).replace("_", " ")

def _result_text(result) -> str:
    if result == ExtractionResult.SUCCESSFUL_EXTRACTION:
        return "Successful Extraction"
    if result == ExtractionResult.MANUAL_REVIEW:
        return "Manual Review"
    return "Unknown"

def _source_text(single_report) -> str:
    parts = []
    if single_report.source_kind:
        parts.append(single_report.source_kind)
    if single_report.source_file:
        parts.append(single_report.source_file)
    if single_report.source_row_number is not None:
        parts.append(f"row {single_report.source_row_number}")
    return " / ".join(parts)

def _format_duration(duration_ms: float | int | None) -> str:
    if duration_ms is None:
        return ""
    duration = float(duration_ms)
    if duration < 1000:
        return f"{duration:.1f}ms"
    return f"{duration / 1000:.2f}s"

def _format_score(score: float | int | None) -> str:
    if score is None:
        return ""
    return f"{float(score):.3g}"

def _truncate(value: str, max_chars: int) -> str:
    text = normalize_spaces(value)
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."

def _md(value: object) -> str:
    text = normalize_spaces(str(value or ""))
    return text.replace("|", "\\|")

def _ordered_unique(values: list[str]) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        unique.append(value)
    return unique
