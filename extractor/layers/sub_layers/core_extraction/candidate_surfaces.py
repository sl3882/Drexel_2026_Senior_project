from __future__ import annotations

import re

from extractor.runtime.config import (
    get_compiled_strategy_patterns,
    get_field_definition,
    get_field_definition_map,
    get_section_definition,
    get_shared_setting,
)
from extractor.text.normalization import normalize_spaces
from extractor.lib.layer_timeout import check_layer_timeout
from extractor.layers.sub_layers.core_extraction.candidate_models import (
    FIELD_OUTPUT,
    SearchSurface,
    StrategyMatch,
)
from extractor.layers.sub_layers.preprocess.parse_structure import (
    BlockRecord,
    StructuredDocument,
    TableRecord,
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_SENTENCE_PUNCT_RE = re.compile(r"[.;:](?:\s|$)")
_LEGAL_ABBREVIATION_PERIOD_RE = re.compile(
    r"\b(?:Inc|Corp|Co|Ltd|L\.L\.C|L\.P|L\.L\.P|N\.A|S\.A|S\.A\.B|C\.V|S\.A\.B\.\s+de\s+C\.V|S\.A\.\s+de\s+C\.V)\.$",
    re.IGNORECASE,
)


def iter_regex_values(patterns: list[re.Pattern], text: str) -> list[tuple[str, str]]:
    values: list[tuple[str, str]] = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            values.append(
                (
                    match.group(match.lastindex) if match.lastindex else match.group(0),
                    pattern.pattern,
                )
            )
    return values


def dedupe_regex_values(values: list[tuple[str, str]]) -> list[tuple[str, str]]:
    seen: set[str] = set()
    deduped: list[tuple[str, str]] = []
    for value, pattern in values:
        normalized = normalize_spaces(value)
        if not normalized:
            continue
        key = normalized.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append((normalized, pattern))
    return deduped


def _active_field_names() -> list[str]:
    return [
        field_name
        for field_name in get_field_definition_map()
        if field_name in FIELD_OUTPUT
    ]


def _max_candidates_per_field() -> int:
    defaults = get_shared_setting("candidate_defaults", {}) or {}
    return int(defaults.get("max_candidates_per_field", 10) or 10)


def _get_blocks_for_section(
    structured_doc: StructuredDocument, section_name: str | None
) -> list[BlockRecord]:
    if not section_name:
        return structured_doc.blocks
    definition = get_section_definition(section_name)
    selector_type = definition.get("selector_type", "all_blocks")
    if selector_type == "all_blocks":
        return structured_doc.blocks
    if selector_type == "block_slice":
        start = int(definition.get("start", 0) or 0)
        limit = int(definition.get("limit", len(structured_doc.blocks)) or 0)
        return structured_doc.blocks[start : start + limit]
    if selector_type == "block_tail":
        limit = int(definition.get("limit", len(structured_doc.blocks)) or 0)
        return structured_doc.blocks[-limit:]
    return structured_doc.blocks


def _order_bounds_for_section(
    structured_doc: StructuredDocument, section_name: str | None
) -> tuple[int | None, int | None]:
    blocks = _get_blocks_for_section(structured_doc, section_name)
    if not blocks:
        return None, None
    return min(block.order for block in blocks), max(block.order for block in blocks)


def _table_in_scope(
    structured_doc: StructuredDocument, table: TableRecord, section_name: str | None
) -> bool:
    if not section_name:
        return True
    start, end = _order_bounds_for_section(structured_doc, section_name)
    if start is None or end is None:
        return False
    return start <= table.order <= end


def _document_text(structured_doc: StructuredDocument) -> str:
    parts: list[str] = []
    for block in structured_doc.blocks:
        text = block.normalized_text
        if text and text != "[TABLE]":
            parts.append(text)
    for table in structured_doc.tables:
        for row in table.rows:
            row_text = normalize_spaces(
                " | ".join(
                    cell.normalized_text
                    for cell in row.cells
                    if cell.normalized_text
                )
            )
            if row_text:
                parts.append(row_text)
    return normalize_spaces(" ".join(parts))


def _iter_surfaces(
    structured_doc: StructuredDocument, section_name: str | None
) -> list[SearchSurface]:
    surfaces: list[SearchSurface] = []
    document_text = _document_text(structured_doc)
    blocks = _get_blocks_for_section(structured_doc, section_name)
    text_blocks = [
        block
        for block in blocks
        if block.normalized_text and block.normalized_text != "[TABLE]"
    ]
    block_index_by_id = {
        block.block_id: index for index, block in enumerate(text_blocks)
    }
    for block in blocks:
        text = block.normalized_text
        if not text or text == "[TABLE]":
            continue
        block_index = block_index_by_id.get(block.block_id, 0)
        neighborhood = " | ".join(
            neighbor.normalized_text
            for neighbor in text_blocks[
                max(0, block_index - 2) : min(len(text_blocks), block_index + 3)
            ]
            if neighbor.normalized_text
        )
        surfaces.append(
            SearchSurface(
                text=text,
                lower_text=block.lower_text,
                compact_text=block.compact_text,
                document_text=document_text,
                layout_neighborhood_text=neighborhood,
                source_kind="block",
                order=block.order,
                block_id=block.block_id,
                table_id=None,
                source_path=block.source_path,
                block_type=block.block_type,
                style_hints=dict(block.style_hints or {}),
            )
        )

    for table in structured_doc.tables:
        if not _table_in_scope(structured_doc, table, section_name):
            continue
        row_texts = [
            normalize_spaces(
                " | ".join(
                    cell.normalized_text
                    for cell in row.cells
                    if cell.normalized_text
                )
            )
            for row in table.rows
        ]
        for row in table.rows:
            row_text = (
                row_texts[row.row_index] if row.row_index < len(row_texts) else ""
            )
            if not row_text:
                continue
            neighborhood = " | ".join(
                text
                for text in row_texts[
                    max(0, row.row_index - 2) : min(len(row_texts), row.row_index + 3)
                ]
                if text
            )
            source_path = row.cells[0].source_path if row.cells else table.source_path
            surfaces.append(
                SearchSurface(
                    text=row_text,
                    lower_text=row_text.casefold(),
                    compact_text=_NON_ALNUM_RE.sub("", row_text.casefold()),
                    document_text=document_text,
                    layout_neighborhood_text=neighborhood,
                    source_kind="table",
                    order=table.order,
                    block_id=None,
                    table_id=table.table_id,
                    source_path=source_path,
                    block_type="table_row",
                    style_hints={"tag_name": "tr", "text_length": len(row_text)},
                )
            )
    return surfaces


def _strategy_scope(strategy: dict, field_config: dict) -> str | None:
    return (
        strategy.get("search_region")
        or strategy.get("block_region")
        or field_config.get("search_section")
    )


def _clean_window(text: str, relation: str) -> str:
    if relation == "same_block_after_label":
        return text.lstrip(" |:-\t\r\n")
    if relation == "same_block_before_label":
        return text.rstrip(" |:-\t\r\n")
    return text


def _window_for_relation(
    text: str,
    start: int,
    end: int,
    relation: str,
    window_chars: int,
) -> str:
    if relation == "same_block_after_label":
        return _clean_window(text[end : min(len(text), end + window_chars)], relation)
    if relation == "same_block_before_label":
        return _clean_window(text[max(0, start - window_chars) : start], relation)
    return text


def _context_window(
    text: str, start: int, end: int, direction: str, window_chars: int
) -> str:
    if direction == "after":
        return text[end : min(len(text), end + window_chars)].lstrip(" |:-\t\r\n")
    if direction == "before":
        return text[max(0, start - window_chars) : start].rstrip(" |:-\t\r\n")
    return text[max(0, start - window_chars) : min(len(text), end + window_chars)]


def _make_match(
    field_name: str,
    strategy: dict,
    surface: SearchSurface,
    matched_text: str,
    region_text: str,
    matched_regex: str = "",
    label_text: str = "",
    phrase_text: str = "",
    evidence_text: str | None = None,
    match_start: int = -1,
    match_end: int = -1,
) -> StrategyMatch:
    return StrategyMatch(
        field_name=field_name,
        strategy_id=strategy.get("strategy_id", ""),
        search_mode=strategy.get("search_mode", ""),
        search_scope=_strategy_scope(strategy, get_field_definition(field_name))
        or "all_blocks",
        source_kind=surface.source_kind,
        matched_text=normalize_spaces(matched_text),
        region_text=normalize_spaces(region_text),
        evidence_text=normalize_spaces(
            evidence_text if evidence_text is not None else surface.text
        ),
        document_text=surface.document_text,
        layout_neighborhood_text=normalize_spaces(surface.layout_neighborhood_text),
        block_id=surface.block_id,
        table_id=surface.table_id,
        order=surface.order,
        source_path=surface.source_path,
        block_type=surface.block_type,
        style_hints=dict(surface.style_hints or {}),
        matched_regex=matched_regex,
        label_text=label_text,
        phrase_text=phrase_text,
        candidate_kind=strategy.get("candidate_kind", ""),
        match_start=match_start,
        match_end=match_end,
    )


def _match_value_and_span(match: re.Match) -> tuple[str, int, int]:
    if match.lastindex:
        return match.group(match.lastindex), *match.span(match.lastindex)
    return match.group(0), *match.span(0)


def _local_evidence(text: str, start: int, end: int, radius: int = 60) -> str:
    if start < 0 or end < 0:
        return text
    return text[max(0, start - radius) : min(len(text), end + radius)]


def _search_surface(
    field_name: str, strategy: dict, surface: SearchSurface
) -> list[StrategyMatch]:
    search_mode = strategy.get("search_mode", "")
    matches: list[StrategyMatch] = []
    text = surface.text

    if search_mode == "block_regex":
        regexes = get_compiled_strategy_patterns(
            field_name, strategy.get("strategy_id", ""), "match_regexes"
        )
        seen: set[str] = set()
        for regex in regexes:
            check_layer_timeout()
            for regex_match in regex.finditer(text):
                check_layer_timeout()
                value, start, end = _match_value_and_span(regex_match)
                value = normalize_spaces(value)
                if not value:
                    continue
                key = value.lower()
                if key in seen:
                    continue
                seen.add(key)
                matches.append(
                    _make_match(
                        field_name,
                        strategy,
                        surface,
                        value,
                        text,
                        regex.pattern,
                        evidence_text=_local_evidence(text, start, end),
                        match_start=start,
                        match_end=end,
                    )
                )
        return matches

    if search_mode == "regex_near_label":
        label_patterns = get_compiled_strategy_patterns(
            field_name, strategy.get("strategy_id", ""), "label_patterns"
        )
        value_patterns = get_compiled_strategy_patterns(
            field_name, strategy.get("strategy_id", ""), "match_regexes"
        )
        relation = strategy.get("relation", "same_block_after_label")
        window_chars = int(strategy.get("window_chars", 180) or 180)
        for label_pattern in label_patterns:
            for label_match in label_pattern.finditer(text):
                window_text = _window_for_relation(
                    text,
                    *label_match.span(),
                    relation=relation,
                    window_chars=window_chars,
                )
                for value, pattern in dedupe_regex_values(
                    iter_regex_values(value_patterns, window_text)
                ):
                    matches.append(
                        _make_match(
                            field_name,
                            strategy,
                            surface,
                            value,
                            text,
                            matched_regex=pattern,
                            label_text=label_match.group(0),
                            evidence_text=f"{label_match.group(0)} {window_text}",
                        )
                    )
        return matches

    if search_mode == "regex_near_phrase":
        phrase_patterns = get_compiled_strategy_patterns(
            field_name, strategy.get("strategy_id", ""), "phrase_patterns"
        )
        value_patterns = get_compiled_strategy_patterns(
            field_name, strategy.get("strategy_id", ""), "match_regexes"
        )
        direction = strategy.get("direction", "both")
        window_chars = int(
            strategy.get("window_chars") or strategy.get("phrase_window_chars") or 180
        )
        for phrase_pattern in phrase_patterns:
            for phrase_match in phrase_pattern.finditer(text):
                window_text = _context_window(
                    text,
                    *phrase_match.span(),
                    direction=direction,
                    window_chars=window_chars,
                )
                for value, pattern in dedupe_regex_values(
                    iter_regex_values(value_patterns, window_text)
                ):
                    matches.append(
                        _make_match(
                            field_name,
                            strategy,
                            surface,
                            value,
                            text,
                            matched_regex=pattern,
                            phrase_text=phrase_match.group(0),
                            evidence_text=f"{phrase_match.group(0)} {window_text}",
                        )
                    )
        return matches

    if search_mode == "keyword_context":
        context = strategy.get("context", {}) or {}
        direction = context.get("direction", "both")
        window_chars = int(context.get("window_chars", 240) or 240)
        lower_text = surface.lower_text
        for keyword in strategy.get("keywords", []):
            if not keyword:
                continue
            start = lower_text.find(str(keyword).lower())
            while start >= 0:
                end = start + len(str(keyword))
                region = _context_window(
                    text,
                    start,
                    end,
                    direction=direction,
                    window_chars=window_chars,
                )
                matches.append(
                    _make_match(
                        field_name,
                        strategy,
                        surface,
                        region,
                        text,
                        phrase_text=str(keyword),
                    )
                )
                start = lower_text.find(str(keyword).lower(), end)
        return matches

    return matches


def _collect_strategy_matches(
    structured_doc: StructuredDocument, field_name: str, strategy: dict
) -> list[StrategyMatch]:
    field_config = get_field_definition(field_name)
    scope = _strategy_scope(strategy, field_config)
    matches: list[StrategyMatch] = []
    for surface in _iter_surfaces(structured_doc, scope):
        check_layer_timeout()
        if not _surface_matches_strategy_prefilter(surface, strategy):
            continue
        if not _surface_matches_filters(
            surface, strategy.get("source_filters", {}) or {}
        ):
            continue
        matches.extend(_search_surface(field_name, strategy, surface))
    return matches


def _surface_matches_strategy_prefilter(
    surface: SearchSurface, strategy: dict
) -> bool:
    terms = [
        str(term).casefold()
        for term in strategy.get("prefilter_terms", []) or []
        if str(term).strip()
    ]
    if not terms:
        return True
    haystack = surface.lower_text or surface.text.casefold()
    mode = str(strategy.get("prefilter_mode", "any") or "any").casefold()
    if mode == "all":
        return all(term in haystack for term in terms)
    return any(term in haystack for term in terms)


def _surface_matches_filters(surface: SearchSurface, filters: dict) -> bool:
    source_kinds = filters.get("source_kinds")
    if source_kinds and surface.source_kind not in source_kinds:
        return False

    block_types = filters.get("block_types")
    if block_types and surface.block_type not in block_types:
        return False

    if filters.get("require_centered") and not surface.style_hints.get("is_centered"):
        return False

    if filters.get("require_all_caps") and not surface.style_hints.get("is_all_caps"):
        return False

    max_text_length = filters.get("max_text_length")
    if max_text_length is not None and len(surface.text) > int(max_text_length):
        return False

    if filters.get("reject_sentence_like") and _looks_sentence_like(surface.text):
        return False

    return True


def _looks_sentence_like(text: str) -> bool:
    cleaned = normalize_spaces(text)
    if not cleaned:
        return False
    if _ends_with_legal_abbreviation_period(cleaned):
        return False
    return bool(_SENTENCE_PUNCT_RE.search(cleaned))


def _ends_with_legal_abbreviation_period(text: str) -> bool:
    return bool(_LEGAL_ABBREVIATION_PERIOD_RE.search(text))
