from __future__ import annotations

from dataclasses import dataclass, field
import re

from extractor.lib.flags import FlagStore
from extractor.lib.flow_manager import SubLayer
from extractor.text.normalization import normalize_spaces
from extractor.text.value_identity import ordered_distinct_values
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer


@dataclass
class AccuracyCheckExcerptBlock:
    block_id: str
    order: int | None
    block_type: str
    text: str
    source_path: str


@dataclass
class AccuracyCheckExcerptPart:
    block: AccuracyCheckExcerptBlock | None = None
    skipped_block_count: int = 0


@dataclass
class AccuracyCheckExcerptResult:
    field_name: str
    target: str
    task: str
    selected_values: tuple[str, ...]
    config: dict
    payload: dict
    document_parts: tuple[AccuracyCheckExcerptPart, ...]
    excerpt_char_count: int
    document_char_count: int
    skipped: bool
    skipped_reason: str = ""

    @property
    def selected_value(self) -> str:
        return self.selected_values[0] if self.selected_values else ""


@dataclass
class AccuracyCheckExcerptBundle:
    excerpts: list[AccuracyCheckExcerptResult] = field(default_factory=list)


class BuildAccuracyCheckExcerptSubLayer(SubLayer):
    def __init__(self, core_extraction, fields: list[tuple[str, dict]]) -> None:
        self.core_extraction = core_extraction
        self.fields = list(fields)

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        excerpts: list[AccuracyCheckExcerptResult] = []
        for field_name, config in self.fields:
            values = _field_values(self.core_extraction, field_name)
            if not values:
                continue
            for value_group in _value_groups_for_accuracy_check(
                field_name, config, values
            ):
                excerpts.append(
                    build_accuracy_check_excerpt(
                        self.core_extraction,
                        field_name,
                        config,
                        value_group,
                        _field_source_path(self.core_extraction, field_name),
                    )
                )
        return SubLayerReport(
            name="Build Excerpt",
            total_duration_ms=elapsed_ms(started_at),
            results=AccuracyCheckExcerptBundle(excerpts=excerpts),
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def build_accuracy_check_excerpt(
    core_extraction_result,
    field_name: str,
    config: dict,
    values: tuple[str, ...],
    source_path: str = "",
) -> AccuracyCheckExcerptResult:
    excerpt_data = _resolved_value_excerpt(
        core_extraction_result, field_name, values, config, source_path
    )
    skipped = not bool(normalize_spaces(excerpt_data["excerpt"]))
    payload = {
        "task": config.get(
            "task", "Check whether the selected value is accurate for the target field."
        ),
        "field": field_name,
        "target": config.get("target", config.get("display_name", field_name)),
        "selected_values": list(values),
        "excerpt": excerpt_data["excerpt"],
        "_source_blocks": excerpt_data["source_blocks"],
        "_excerpt_char_count": excerpt_data["excerpt_char_count"],
        "_document_char_count": excerpt_data["document_char_count"],
    }
    return AccuracyCheckExcerptResult(
        field_name=field_name,
        target=payload["target"],
        task=payload["task"],
        selected_values=tuple(values),
        config=config,
        payload=payload,
        document_parts=tuple(excerpt_data["document_parts"]),
        excerpt_char_count=payload["_excerpt_char_count"],
        document_char_count=payload["_document_char_count"],
        skipped=skipped,
        skipped_reason=(
            "No source excerpt was available for the selected value."
            if skipped
            else ""
        ),
    )


def _resolved_value_excerpt(
    core_extraction_result,
    field_name: str,
    values: tuple[str, ...],
    config: dict,
    source_path: str = "",
) -> dict:
    blocks = list(getattr(core_extraction_result.structured_doc, "blocks", []) or [])
    if not blocks or not values:
        return {
            "excerpt": "",
            "source_blocks": [],
            "document_parts": (),
            "excerpt_char_count": 0,
            "document_char_count": 0,
        }
    selected_indices = _source_block_indices(blocks, field_name, values, source_path)
    if not selected_indices:
        return {
            "excerpt": "",
            "source_blocks": [],
            "document_parts": (),
            "excerpt_char_count": 0,
            "document_char_count": _document_chars(blocks),
        }
    included: set[int] = set()
    budget = _excerpt_policy(config, "window_char_budget", 1800)
    for selected_index in selected_indices:
        included.update(_neighbor_indices(blocks, selected_index, budget))
    source_blocks: list[dict] = []
    document_parts: list[AccuracyCheckExcerptPart] = []
    chunks: list[str] = []
    total_chars = 0
    max_excerpt_chars = _excerpt_policy(config, "max_excerpt_chars", 4500)
    last_index: int | None = None
    for index in sorted(included):
        if last_index is not None and index > last_index + 1:
            document_parts.append(
                AccuracyCheckExcerptPart(skipped_block_count=index - last_index - 1)
            )
            chunks.append("[...]")
        rendered = _render_block(
            blocks[index], field_name, values if index in selected_indices else ()
        )
        if not rendered:
            continue
        if total_chars + len(rendered) > max_excerpt_chars:
            break
        chunks.append(rendered)
        total_chars += len(rendered)
        source_blocks.append(
            {
                "block_id": getattr(blocks[index], "block_id", ""),
                "order": getattr(blocks[index], "order", None),
                "block_type": getattr(blocks[index], "block_type", ""),
                "text": _rendered_text_for_stats(rendered),
                "source_path": getattr(blocks[index], "source_path", ""),
            }
        )
        document_parts.append(
            AccuracyCheckExcerptPart(
                block=AccuracyCheckExcerptBlock(
                    block_id=str(getattr(blocks[index], "block_id", "")),
                    order=getattr(blocks[index], "order", None),
                    block_type=str(getattr(blocks[index], "block_type", "")),
                    text=_rendered_text_for_stats(rendered),
                    source_path=str(getattr(blocks[index], "source_path", "")),
                )
            )
        )
        last_index = index
    excerpt = "\n\n".join(chunks).strip()
    return {
        "excerpt": excerpt,
        "source_blocks": source_blocks,
        "document_parts": tuple(document_parts),
        "excerpt_char_count": sum(
            len(str(block.get("text") or "")) for block in source_blocks
        ),
        "document_char_count": _document_chars(blocks),
    }


def _source_block_indices(
    blocks: list[object],
    field_name: str,
    values: tuple[str, ...],
    source_path: str = "",
) -> list[int]:
    value_texts = _search_texts_for_values(field_name, values)
    indices: list[int] = []
    for index, block in enumerate(blocks):
        block_text = normalize_spaces(getattr(block, "text", "")).casefold()
        if any(value_text and value_text in block_text for value_text in value_texts):
            if index not in indices:
                indices.append(index)
    if not indices and source_path:
        for index, block in enumerate(blocks):
            if str(getattr(block, "source_path", "")) == source_path:
                indices.append(index)
                break
    return indices


def _neighbor_indices(blocks: list[object], center: int, budget: int) -> set[int]:
    included: set[int] = {center}
    total_chars = _block_text_length(blocks[center])
    for direction in (-1, 1):
        for distance in range(1, 6):
            index = center + (distance * direction)
            if index < 0 or index >= len(blocks):
                break
            block_chars = _block_text_length(blocks[index])
            if distance == 1:
                if block_chars > 300:
                    break
            elif block_chars > 100:
                break
            if total_chars + block_chars > budget:
                break
            included.add(index)
            total_chars += block_chars
    return included


def _render_block(
    block,
    field_name: str,
    selected_values: tuple[str, ...] = (),
) -> str:
    text = normalize_spaces(getattr(block, "text", ""))
    if not text:
        return ""
    text = _trim_source_text(text, field_name, selected_values)
    block_type = normalize_spaces(
        str(getattr(block, "block_type", "")).replace("_", " ")
    )
    heading = f"[{block_type}]" if block_type else "[block]"
    return f"{heading}\n{text}"


def _trim_source_text(
    text: str,
    field_name: str,
    selected_values: tuple[str, ...],
) -> str:
    if len(text) <= 1400 or not selected_values:
        return text
    positions = _matched_value_positions(text, field_name, selected_values)
    if not positions:
        return text[:1400].rstrip() + " [...]"
    return _combined_source_windows(text, positions)


def _matched_value_positions(
    text: str,
    field_name: str,
    selected_values: tuple[str, ...],
) -> list[int]:
    folded = text.casefold()
    positions: list[int] = []
    seen: set[int] = set()
    for value in _search_texts_for_values(field_name, selected_values):
        start = 0
        while value:
            position = folded.find(value, start)
            if position < 0:
                break
            if position not in seen:
                seen.add(position)
                positions.append(position)
            start = position + max(1, len(value))
    return sorted(positions)


def _combined_source_windows(text: str, positions: list[int]) -> str:
    max_chars = 2400
    if len(positions) <= 1:
        before, after = 650, 750
    else:
        per_value_budget = max(120, min(420, max_chars // len(positions)))
        before = max(50, per_value_budget // 2)
        after = max(70, per_value_budget - before)
    windows = _merge_windows(
        (max(0, position - before), min(len(text), position + after))
        for position in positions
    )
    snippets: list[str] = []
    total_chars = 0
    for start, end in windows:
        snippet = text[start:end].strip()
        if not snippet:
            continue
        if start > 0:
            snippet = "[...] " + snippet
        if end < len(text):
            snippet += " [...]"
        if snippets and total_chars + len(snippet) > max_chars:
            break
        snippets.append(snippet)
        total_chars += len(snippet)
    return "\n[...]\n".join(snippets) if snippets else text[:1400].rstrip() + " [...]"


def _merge_windows(windows) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(windows):
        if not merged or start > merged[-1][1] + 80:
            merged.append((start, end))
            continue
        previous_start, previous_end = merged[-1]
        merged[-1] = (previous_start, max(previous_end, end))
    return merged


def _block_text_length(block) -> int:
    return len(normalize_spaces(getattr(block, "text", "")))


def _document_chars(blocks: list[object]) -> int:
    return sum(_block_text_length(block) for block in blocks)


def _rendered_text_for_stats(rendered: str) -> str:
    lines = str(rendered or "").splitlines()
    if len(lines) <= 1:
        return normalize_spaces(rendered)
    return normalize_spaces("\n".join(lines[1:]))


def _excerpt_policy(config: dict, key: str, default: int) -> int:
    excerpt = config.get("excerpt")
    if not isinstance(excerpt, dict):
        return default
    try:
        return int(excerpt.get(key, default) or default)
    except (TypeError, ValueError):
        return default


def _field_values(core_extraction, field_name: str) -> tuple[str, ...]:
    from extractor.layers.sub_layers.core_extraction.result import (
        resolved_field_object,
    )

    records = list(getattr(core_extraction.resolved_bundle, "records", []) or [])
    if not records:
        return ()
    field_object = resolved_field_object(records[0], field_name)
    values = list(getattr(field_object, "values", []) or [])
    return ordered_distinct_values(field_name, values)


def _field_source_path(core_extraction, field_name: str) -> str:
    from extractor.layers.sub_layers.core_extraction.result import (
        resolved_field_object,
    )

    records = list(getattr(core_extraction.resolved_bundle, "records", []) or [])
    if not records:
        return ""
    field_object = resolved_field_object(records[0], field_name)
    return str(
        getattr(field_object, "source_path", None)
        or getattr(field_object, "source", None)
        or ""
    )


def _value_groups_for_accuracy_check(
    field_name: str,
    config: dict,
    values: tuple[str, ...],
) -> list[tuple[str, ...]]:
    distinct = ordered_distinct_values(
        str(config.get("field_name", field_name) or field_name), values
    )
    return [distinct] if distinct else []


def _search_texts_for_values(field_name: str, values: tuple[str, ...]) -> list[str]:
    seen: set[str] = set()
    texts: list[str] = []
    for value in values:
        for variant in _search_variants_for_value(field_name, str(value)):
            normalized = normalize_spaces(variant).casefold()
            if normalized and normalized not in seen:
                seen.add(normalized)
                texts.append(normalized)
    return texts


def _search_variants_for_value(field_name: str, value: str) -> tuple[str, ...]:
    normalized = normalize_spaces(value)
    if field_name != "maturity_date":
        return (normalized,)
    variants = [normalized]
    variants.extend(_month_name_date_variants(normalized))
    return tuple(variants)


def _month_name_date_variants(value: str) -> tuple[str, ...]:
    match = re.fullmatch(r"0?(\d{1,2})/0?(\d{1,2})/(\d{4})", value)
    if not match:
        return ()
    month_number, day_number, year = match.groups()
    month_index = int(month_number)
    day = int(day_number)
    if month_index < 1 or month_index > 12:
        return ()
    month = _MONTH_NAMES[month_index - 1]
    return (
        f"{month} {day}, {year}",
        f"{month} {day} {year}",
    )


_MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
