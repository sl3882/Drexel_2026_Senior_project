from __future__ import annotations

from dataclasses import dataclass, field
import re

from extractor.lib.flags import FlagStore
from extractor.lib.flow_manager import SubLayer
from extractor.text.normalization import normalize_spaces
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.core_extraction.candidate_models import (
    FIELD_CANDIDATE_ATTR,
)

VALUE_ATTRS = (
    "candidate_value",
    "text",
    "security_description",
    "name",
    "raw_value",
    "value",
    "normalized_value",
)


@dataclass
class ExcerptBlock:
    block_id: str
    order: int | None
    block_type: str
    text: str
    source_path: str


@dataclass
class ExcerptPart:
    block: ExcerptBlock | None = None
    skipped_block_count: int = 0


@dataclass
class ExcerptResult:
    field_name: str
    target: str
    task: str
    config: dict
    payload: dict
    document_parts: tuple[ExcerptPart, ...]
    excerpt_char_count: int
    document_char_count: int
    skipped: bool
    skipped_reason: str = ""


@dataclass
class BuildExcerptResult:
    excerpts: list[ExcerptResult] = field(default_factory=list)


class BuildExcerptSubLayer(SubLayer):
    def __init__(
        self,
        core_extraction,
        field_names: list[str],
        partial_search_configs: dict[str, dict],
    ) -> None:
        self.core_extraction = core_extraction
        self.field_names = list(field_names)
        self.partial_search_configs = dict(partial_search_configs)

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        return SubLayerReport(
            name="Build Excerpt",
            total_duration_ms=elapsed_ms(started_at),
            results=BuildExcerptResult(
                excerpts=[
                    build_partial_search_excerpt(
                        self.core_extraction,
                        field_name,
                        self.partial_search_configs.get(
                            field_name,
                            {"version": 1, "field_name": field_name},
                        ),
                    )
                    for field_name in self.field_names
                ]
            ),
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def build_partial_search_excerpt(
    core_extraction_result,
    field_name: str,
    config: dict,
) -> ExcerptResult:
    payload = _build_prompt_payload(core_extraction_result, field_name, config)
    skipped = not bool(normalize_spaces(payload.get("excerpt", "")))
    return ExcerptResult(
        field_name=field_name,
        target=payload.get("target", ""),
        task=payload.get("task", ""),
        config=config,
        payload=payload,
        document_parts=tuple(payload.get("_document_parts", ())),
        excerpt_char_count=int(payload.get("_excerpt_char_count", 0) or 0),
        document_char_count=int(payload.get("_document_char_count", 0) or 0),
        skipped=skipped,
        skipped_reason=(
            "No usable candidates were available to build a model excerpt."
            if skipped
            else ""
        ),
    )


def _build_prompt_payload(
    core_extraction_result, field_name: str, config: dict
) -> dict:
    excerpt_data = _candidate_focused_excerpt(
        core_extraction_result, field_name, config
    )
    return {
        "task": config.get(
            "task",
            "Extract the target field from the excerpt. Return absent if not present.",
        ),
        "field": field_name,
        "target": config.get("target", config.get("display_name", field_name)),
        "excerpt": excerpt_data["excerpt"],
        "_document_parts": excerpt_data["document_parts"],
        "_excerpt_char_count": excerpt_data.get("excerpt_char_count", 0),
        "_document_char_count": excerpt_data.get("document_char_count", 0),
    }


def _candidate_focused_excerpt(
    core_extraction_result, field_name: str, config: dict
) -> dict:
    blocks = list(getattr(core_extraction_result.structured_doc, "blocks", []) or [])
    if not blocks:
        return {"excerpt": "", "document_parts": ()}

    anchors = _candidate_source_anchors(core_extraction_result, field_name, config)
    if not anchors:
        return {"excerpt": "", "document_parts": ()}

    block_by_order = {int(block.order): block for block in blocks}
    table_by_id = {
        getattr(table, "table_id", ""): table
        for table in list(
            getattr(core_extraction_result.structured_doc, "tables", []) or []
        )
        if getattr(table, "table_id", "")
    }
    all_orders = sorted(block_by_order)
    order_index = {order: index for index, order in enumerate(all_orders)}
    windows: list[set[int]] = []
    anchor_values_by_order: dict[int, list[str]] = {}
    for order, value in anchors:
        if order not in order_index:
            continue
        anchor_values_by_order.setdefault(order, []).append(value)
        center = order_index[order]
        included = _neighbor_indices(
            all_orders,
            block_by_order,
            center,
            _excerpt_policy(config, "window_char_budget", 900),
        )
        windows.append(included)

    merged_windows = _merge_windows(windows)
    max_excerpt_chars = _excerpt_policy(config, "max_excerpt_chars", 5000)
    document_parts: list[ExcerptPart] = []
    source_blocks: list[ExcerptBlock] = []
    chunks: list[str] = []
    last_end: int | None = None
    total_chars = 0
    for start, end in merged_windows:
        if last_end is not None and start > last_end + 1:
            skipped_count = start - last_end - 1
            chunks.append("[...]")
            document_parts.append(ExcerptPart(skipped_block_count=skipped_count))
            total_chars += 5
        block_chunks: list[str] = []
        for index in range(start, end + 1):
            block = block_by_order[all_orders[index]]
            rendered = _render_block(
                block,
                table_by_id,
                anchor_values_by_order.get(int(getattr(block, "order", -1)), []),
            )
            if not rendered:
                continue
            if total_chars + len(rendered) > max_excerpt_chars:
                break
            block_chunks.append(rendered)
            total_chars += len(rendered)
            excerpt_block = ExcerptBlock(
                block_id=str(getattr(block, "block_id", "")),
                order=getattr(block, "order", None),
                block_type=str(getattr(block, "block_type", "")),
                text=_rendered_text_for_stats(rendered),
                source_path=str(getattr(block, "source_path", "")),
            )
            source_blocks.append(excerpt_block)
            document_parts.append(ExcerptPart(block=excerpt_block))
        if block_chunks:
            chunks.append("\n\n".join(block_chunks))
        last_end = end
        if total_chars >= max_excerpt_chars:
            break

    excerpt = "\n\n".join(chunk for chunk in chunks if chunk).strip()
    document_char_count = sum(
        len(normalize_spaces(getattr(block, "text", ""))) for block in blocks
    )
    excerpt_char_count = sum(
        len(str(block.text or "")) for block in source_blocks
    )

    return {
        "excerpt": excerpt,
        "document_parts": tuple(document_parts),
        "excerpt_char_count": excerpt_char_count,
        "document_char_count": document_char_count,
    }


def _candidate_source_anchors(
    core_extraction_result, field_name: str, config: dict
) -> list[tuple[int, str]]:
    exhibits = getattr(core_extraction_result.extraction_bundle, "exhibits", []) or []
    if not exhibits:
        return []
    attr = FIELD_CANDIDATE_ATTR.get(field_name)
    if not attr:
        return []
    candidates = list(getattr(exhibits[0], attr, []) or [])
    candidates.sort(
        key=lambda candidate: int(getattr(candidate, "order", 10**9) or 10**9)
    )
    limit = int(config.get("candidate_limit", 30) or 30)
    anchors: list[tuple[int, str]] = _field_specific_layout_anchors(
        core_extraction_result,
        field_name,
    )
    seen_values: set[str] = set()
    for _, value in anchors:
        key = re.sub(r"\W+", "", value).casefold()
        if key:
            seen_values.add(key)
    for candidate in candidates:
        value = candidate_value(candidate)
        key = re.sub(r"\W+", "", value).casefold()
        order = getattr(candidate, "order", None)
        if not value or key in seen_values or order is None:
            continue
        anchors.append((int(order), value))
        seen_values.add(key)
        if len(anchors) >= limit:
            break
    return anchors


def _field_specific_layout_anchors(
    core_extraction_result,
    field_name: str,
) -> list[tuple[int, str]]:
    if field_name != "issuer_name":
        return []

    blocks = list(getattr(core_extraction_result.structured_doc, "blocks", []) or [])
    anchors: list[tuple[int, str]] = []
    for block in blocks:
        order = int(getattr(block, "order", 10**9) or 10**9)
        if order > 20:
            break
        block_type = str(getattr(block, "block_type", "") or "")
        text = normalize_spaces(getattr(block, "text", "") or "")
        if block_type != "title_line" or not _looks_like_front_issuer_title(text):
            continue
        anchors.append((order, text))
        if len(anchors) >= 3:
            break
    return anchors


def _looks_sentence_like(text: str) -> bool:
    cleaned = normalize_spaces(text)
    if not cleaned:
        return False
    if re.search(
        r"(?i)\b(?:Inc|Corp|Co|Ltd|L\.L\.C|L\.P|N\.A|S\.A|S\.A\.B|C\.V|S\.A\.B\.\s+de\s+C\.V|S\.A\.\s+de\s+C\.V)\.$",
        cleaned,
    ):
        return False
    return bool(re.search(r"[.;:](?:\s|$)", cleaned))


def _looks_like_front_issuer_title(text: str) -> bool:
    if not text or len(text) > 140:
        return False
    if _looks_sentence_like(text):
        return False
    if re.fullmatch(r"(?i)(?:the\s+)?(?:company|issuer|trustee|underwriter)s?", text):
        return False
    if re.search(
        r"(?i)\b(?:trustee|underwriter|bookrunner|agent|registrar|depositary)\b",
        text,
    ):
        return False
    return bool(
        re.search(
            r"(?i)\b(?:inc\.?|incorporated|corp\.?|corporation|company|co\.?|ltd\.?|limited|llc|l\.l\.c\.|lp|l\.p\.|plc|s\.a\.b\.\s+de\s+c\.v\.?|s\.a\.\s+de\s+c\.v\.?|s\.\s+de\s+r\.l\.\s+de\s+c\.v\.?|s\.a\.b\.?|s\.a\.?|n\.v\.?|b\.v\.?|a\.g\.?|gmbh|s\.p\.a\.?)\b",
            text,
        )
    )


def _neighbor_indices(
    orders: list[int],
    block_by_order: dict[int, object],
    center: int,
    budget: int,
) -> set[int]:
    source_block = block_by_order[orders[center]]
    included: set[int] = {center}
    if _is_large_paragraph(source_block):
        return included
    total_chars = _block_text_length(source_block)
    for direction in (-1, 1):
        for distance in range(1, 6):
            index = center + (distance * direction)
            if index < 0 or index >= len(orders):
                break
            block = block_by_order[orders[index]]
            block_chars = _block_text_length(block)
            if block_chars > 100:
                break
            if total_chars + block_chars > budget:
                break
            included.add(index)
            total_chars += block_chars
    return included


def _is_large_paragraph(block) -> bool:
    block_type = normalize_spaces(
        str(getattr(block, "block_type", "")).replace("_", " ")
    ).casefold()
    return block_type == "paragraph" and _block_text_length(block) > 300


def _block_text_length(block) -> int:
    return len(normalize_spaces(getattr(block, "text", "")))


def _merge_windows(windows: list[set[int]]) -> list[tuple[int, int]]:
    indices = sorted({index for window in windows for index in window})
    ranges: list[tuple[int, int]] = []
    for index in indices:
        if not ranges or index > ranges[-1][1] + 1:
            ranges.append((index, index))
            continue
        ranges[-1] = (ranges[-1][0], index)
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if not merged or start > merged[-1][1] + 1:
            merged.append((start, end))
            continue
        merged[-1] = (merged[-1][0], max(merged[-1][1], end))
    return merged


def _render_block(
    block,
    table_by_id: dict[str, object] | None = None,
    anchor_values: list[str] | None = None,
) -> str:
    text = normalize_spaces(getattr(block, "text", ""))
    if text == "[TABLE]":
        table_text = _render_table_preview(
            table_by_id or {}, getattr(block, "table_id", "")
        )
        if not table_text:
            return ""
        return f"[table]\n{table_text}"
    if not text:
        return ""
    text = _trim_source_text(text, anchor_values or [])
    block_type = normalize_spaces(
        str(getattr(block, "block_type", "")).replace("_", " ")
    )
    heading = f"[{block_type}]" if block_type else "[block]"
    return f"{heading}\n{text}"


def _trim_source_text(text: str, anchor_values: list[str]) -> str:
    if len(text) <= 1000 or not anchor_values:
        return text
    lower_text = text.casefold()
    positions = [
        lower_text.find(normalize_spaces(value).casefold())
        for value in anchor_values
        if normalize_spaces(value)
    ]
    positions = [position for position in positions if position >= 0]
    if not positions:
        return text[:1000].rstrip() + " [...]"
    center = positions[0]
    start = max(0, center - 450)
    end = min(len(text), center + 550)
    snippet = text[start:end].strip()
    if start > 0:
        snippet = "[...] " + snippet
    if end < len(text):
        snippet = snippet + " [...]"
    return snippet


def _rendered_text_for_stats(rendered: str) -> str:
    lines = str(rendered or "").splitlines()
    if len(lines) <= 1:
        return normalize_spaces(rendered)
    return normalize_spaces("\n".join(lines[1:]))


def _render_table_preview(table_by_id: dict[str, object], table_id: str) -> str:
    table = table_by_id.get(table_id)
    if table is None:
        return ""
    rows: list[str] = []
    for row in list(getattr(table, "rows", []) or [])[:12]:
        cell_values = [
            normalize_spaces(getattr(cell, "text", ""))
            for cell in list(getattr(row, "cells", []) or [])
            if normalize_spaces(getattr(cell, "text", ""))
        ]
        if cell_values:
            rows.append(" | ".join(cell_values))
    return "\n".join(rows)


def _excerpt_policy(config: dict, key: str, default: int) -> int:
    excerpt = config.get("excerpt")
    if not isinstance(excerpt, dict):
        return default
    try:
        return int(excerpt.get(key, default) or default)
    except (TypeError, ValueError):
        return default


def candidate_value(candidate) -> str:
    for attr in VALUE_ATTRS:
        value = getattr(candidate, attr, "")
        if value:
            return normalize_spaces(str(value))
    return ""
