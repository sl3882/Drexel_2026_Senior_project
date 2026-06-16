from __future__ import annotations

from dataclasses import dataclass

from extractor.layers.sub_layers.core_extraction.result import resolved_field_object


@dataclass(frozen=True)
class CandidateView:
    value: str
    meta: str
    source_rows: tuple[tuple[str, str], ...]


def candidate_view(candidate) -> CandidateView:
    value = candidate.candidate_value or candidate.region_text or "No value"
    return CandidateView(
        value=value,
        meta=candidate_source_meta(candidate),
        source_rows=candidate_popup_rows(candidate),
    )


def candidate_source_meta(candidate) -> str:
    meta_parts = []
    if candidate.block_id:
        meta_parts.append(f"block {candidate.block_id}")
    elif candidate.table_id:
        meta_parts.append(f"table {candidate.table_id}")
    if candidate.order is not None:
        meta_parts.append(f"order {candidate.order}")
    return " | ".join(meta_parts) or "source unavailable"


def candidate_popup_rows(candidate) -> tuple[tuple[str, str], ...]:
    rows = [
        ("Raw Text", candidate.expanded_evidence_text or candidate.region_text or candidate.candidate_value),
        ("Strategy", candidate.strategy_id),
        ("Search Scope", candidate.search_scope),
        ("Search Mode", candidate.search_mode),
        ("Source Kind", candidate.source_kind),
        ("Block ID", candidate.block_id or ""),
        ("Table ID", candidate.table_id or ""),
        ("Order", "" if candidate.order is None else str(candidate.order)),
        ("Source Path", candidate.source_path or ""),
    ]
    return tuple(
        (label, str(value))
        for label, value in rows
        if str(value).strip()
    )


@dataclass(frozen=True)
class ResolvedFieldView:
    values: tuple[str, ...]
    signals: tuple[str, ...]
    source: str
    score: object
    flags: tuple[object, ...]


def resolved_field_view(resolved_field) -> ResolvedFieldView:
    return ResolvedFieldView(
        values=tuple(resolved_field_values(resolved_field)),
        signals=tuple(resolved_field_signals(resolved_field)),
        source=resolved_field_source(resolved_field),
        score=getattr(resolved_field, "score", 0.0),
        flags=tuple(getattr(resolved_field, "flags", []) or []),
    )


def resolved_field_values(resolved_field) -> list[str]:
    values = list(getattr(resolved_field, "values", []) or [])
    return [str(value) for value in values if str(value).strip()]


def resolved_field_signals(resolved_field) -> list[str]:
    return list(getattr(resolved_field, "resolution_reasons", []) or [])


def resolved_field_source(resolved_field) -> str:
    return (
        getattr(resolved_field, "source_path", None)
        or getattr(resolved_field, "source", None)
        or ""
    )


def format_resolved_values(values: list[str] | tuple[str, ...]) -> str:
    return "; ".join(values)


def resolved_record_field_values(
    resolved_record: object | None,
    field_name: str,
) -> list[str]:
    if resolved_record is None:
        return []
    field_object = resolved_field_object(resolved_record, field_name)
    values = [
        format_field_value(field_name, value)
        for value in list(getattr(field_object, "values", []) or [])
    ]
    return [value for value in values if value]


def format_field_value(field_name: str, value: object) -> str:
    if field_name == "coupon_rate":
        try:
            number = float(value)
            return f"{number:g}%"
        except (TypeError, ValueError):
            text = str(value or "").strip()
            return text if text.endswith("%") else f"{text}%"
    return str(value or "").strip()
