from __future__ import annotations

import re

from extractor.lib.flow_manager import LayerName
from extractor.text.normalization import normalize_spaces, repair_mojibake
from extractor.reports.highlighted_html.models import (
    FIELD_COLORS,
    FIELD_LABELS,
    MONTH_ABBREVIATIONS,
    MONTH_NAMES,
    HighlightedField,
    HighlightedHtmlDocument,
    HighlightedSource,
    HighlightedValue,
)


def _highlighted_document(single_report) -> HighlightedHtmlDocument | None:
    raw_html = _raw_html(single_report)
    if not raw_html:
        return None
    fields = tuple(_highlighted_fields(single_report))
    return HighlightedHtmlDocument(
        source_url=str(single_report.input_link or ""),
        title=str(single_report.title or single_report.input_link or "extraction"),
        raw_html=raw_html,
        fields=fields,
    )


def _raw_html(single_report) -> str:
    entry_report = single_report.get_layer_report(LayerName.ENTRY)
    fetch_report = entry_report.get_sublayer_report("Fetch HTML") if entry_report else None
    fetch_result = getattr(fetch_report, "results", None)
    return str(getattr(fetch_result, "raw_html", "") or "")


def _highlighted_fields(single_report) -> list[HighlightedField]:
    result_layer = single_report.get_layer_report(LayerName.EXTRACTION_RESULT)
    result_sublayer = result_layer.get_sublayer_report("Results") if result_layer else None
    result = getattr(result_sublayer, "results", None)
    result_rows = list(getattr(result, "result_rows", []) or [])
    source_text_by_block, source_text_by_path = _source_text_maps(single_report)
    source_map = _highlight_source_map(result, source_text_by_block, source_text_by_path)
    _merge_source_map(
        source_map,
        _security_bundle_source_map(
            single_report,
            source_text_by_block,
            source_text_by_path,
        ),
    )
    fields: list[HighlightedField] = []
    for row in result_rows:
        field_name = str(getattr(row, "field", "") or "")
        values = tuple(
            HighlightedValue(
                value=_clean_display_text(value),
                variants=tuple(_variants(field_name, value)),
                source=_source_for_value(source_map, field_name, value),
            )
            for value in _distinct_values(getattr(row, "values", []) or [])
        )
        if values:
            fields.append(
                HighlightedField(
                    field=field_name,
                    label=FIELD_LABELS.get(field_name, field_name.replace("_", " ").title()),
                    color=FIELD_COLORS.get(field_name, "#334155"),
                    values=values,
                )
            )
    return fields


def _highlight_source_map(
    result,
    source_text_by_block: dict[str, str],
    source_text_by_path: dict[str, str],
) -> dict[str, dict[str, HighlightedSource]]:
    core_extraction = getattr(result, "core_extraction", None)
    records = list(
        getattr(getattr(core_extraction, "resolved_bundle", None), "records", []) or []
    )
    resolved = records[0] if records else None
    if resolved is None:
        return {}

    source_map: dict[str, dict[str, HighlightedSource]] = {}
    for field_name in FIELD_LABELS:
        field_object = getattr(resolved, field_name, None)
        source = _source_from_field_object(
            field_object,
            source_text_by_block,
            source_text_by_path,
        )
        if source is None:
            continue
        field_sources = source_map.setdefault(field_name, {})
        field_sources["__field__"] = source
        for value in list(getattr(field_object, "values", []) or []):
            _add_value_source(field_sources, field_name, value, source)
    return source_map


def _security_bundle_source_map(
    single_report,
    source_text_by_block: dict[str, str],
    source_text_by_path: dict[str, str],
) -> dict[str, dict[str, HighlightedSource]]:
    core_layer = single_report.get_layer_report(LayerName.CORE_EXTRACTION)
    bundle_report = (
        core_layer.get_sublayer_report("Resolve Security Bundles")
        if core_layer
        else None
    )
    bundle_result = getattr(bundle_report, "results", None)
    source_map: dict[str, dict[str, HighlightedSource]] = {}
    for record in list(getattr(bundle_result, "records", []) or []):
        for bundle in list(getattr(record, "bundles", []) or []):
            _add_bundle_value_source(
                source_map,
                "security_description",
                getattr(bundle, "security_description", ""),
                getattr(bundle, "security_source", None),
                source_text_by_block,
                source_text_by_path,
            )
            _add_bundle_value_source(
                source_map,
                "coupon_rate",
                getattr(bundle, "coupon_rate", ""),
                getattr(bundle, "coupon_source", None),
                source_text_by_block,
                source_text_by_path,
            )
            _add_bundle_value_source(
                source_map,
                "maturity_date",
                getattr(bundle, "maturity", ""),
                getattr(bundle, "maturity_source", None),
                source_text_by_block,
                source_text_by_path,
            )
    return source_map


def _add_bundle_value_source(
    source_map: dict[str, dict[str, HighlightedSource]],
    field_name: str,
    value,
    source_object,
    source_text_by_block: dict[str, str],
    source_text_by_path: dict[str, str],
) -> None:
    source = _source_from_source_object(
        source_object,
        source_text_by_block,
        source_text_by_path,
    )
    if source is None:
        return
    field_sources = source_map.setdefault(field_name, {})
    _add_value_source(field_sources, field_name, value, source)


def _merge_source_map(
    target: dict[str, dict[str, HighlightedSource]],
    source: dict[str, dict[str, HighlightedSource]],
) -> None:
    for field_name, field_sources in source.items():
        target_sources = target.setdefault(field_name, {})
        for value, highlighted_source in field_sources.items():
            if value == "__field__":
                target_sources.setdefault(value, highlighted_source)
            else:
                target_sources[value] = highlighted_source


def _add_value_source(
    field_sources: dict[str, HighlightedSource],
    field_name: str,
    value,
    source: HighlightedSource,
) -> None:
    for key in _source_keys_for_value(field_name, value):
        field_sources[key] = source


def _source_keys_for_value(field_name: str, value) -> list[str]:
    clean_value = normalize_spaces(str(value))
    if not clean_value:
        return []
    keys = [clean_value]
    if field_name == "coupon_rate":
        if clean_value.endswith("%"):
            without_percent = normalize_spaces(clean_value[:-1])
            if without_percent:
                keys.append(without_percent)
        else:
            keys.append(f"{clean_value}%")
    return _ordered_unique(keys)


def _source_text_maps(single_report) -> tuple[dict[str, str], dict[str, str]]:
    preprocess_report = single_report.get_layer_report(LayerName.PREPROCESS_FILE)
    parse_report = (
        preprocess_report.get_sublayer_report("Parse Structure")
        if preprocess_report
        else None
    )
    parse_result = getattr(parse_report, "results", None)
    by_block: dict[str, str] = {}
    by_path: dict[str, str] = {}
    for block in getattr(parse_result, "blocks", ()) or ():
        source_text = normalize_spaces(str(getattr(block, "normalized_text", "") or ""))
        if not source_text:
            source_text = normalize_spaces(str(getattr(block, "text", "") or ""))
        if not source_text:
            continue
        block_id = str(getattr(block, "block_id", "") or "").strip()
        source_path = str(getattr(block, "source_path", "") or "").strip()
        if block_id:
            by_block[block_id] = source_text
        if source_path:
            by_path[source_path] = source_text
    for table in getattr(parse_result, "tables", ()) or ():
        table_parts: list[str] = []
        table_path = str(getattr(table, "source_path", "") or "").strip()
        for row in getattr(table, "rows", ()) or ():
            cells = list(getattr(row, "cells", []) or [])
            row_text = normalize_spaces(
                " ".join(cell_text for cell_text in (_cell_text(cell) for cell in cells) if cell_text)
            )
            if row_text:
                table_parts.append(row_text)
            first_cell_path = (
                str(getattr(cells[0], "source_path", "") or "").strip()
                if cells
                else ""
            )
            for cell in cells:
                cell_text = _cell_text(cell)
                cell_path = str(getattr(cell, "source_path", "") or "").strip()
                if cell_path and cell_text:
                    by_path[cell_path] = row_text if row_text and cell_path == first_cell_path else cell_text
        if table_path and table_parts:
            by_path[table_path] = normalize_spaces(" ".join(table_parts))
    return by_block, by_path


def _cell_text(cell) -> str:
    return normalize_spaces(
        str(getattr(cell, "normalized_text", "") or getattr(cell, "text", "") or "")
    )


def _source_from_field_object(
    field_object,
    source_text_by_block: dict[str, str],
    source_text_by_path: dict[str, str],
) -> HighlightedSource | None:
    if field_object is None:
        return None
    source_path = (
        getattr(field_object, "source_path", None)
        or getattr(field_object, "source", None)
        or ""
    )
    source_path = str(source_path or "").strip()
    if not source_path:
        return None
    block_id = str(getattr(field_object, "block_id", "") or "")
    return HighlightedSource(
        source_path=source_path,
        source_kind=str(getattr(field_object, "source_kind", "") or ""),
        block_id=block_id,
        table_id=str(getattr(field_object, "table_id", "") or ""),
        source_text=source_text_by_block.get(block_id, "")
        or source_text_by_path.get(source_path, ""),
    )


def _source_from_source_object(
    source_object,
    source_text_by_block: dict[str, str],
    source_text_by_path: dict[str, str],
) -> HighlightedSource | None:
    if source_object is None:
        return None
    source_path = str(getattr(source_object, "source_path", "") or "").strip()
    if not source_path:
        return None
    block_id = str(getattr(source_object, "block_id", "") or "")
    return HighlightedSource(
        source_path=source_path,
        source_kind=str(getattr(source_object, "source_kind", "") or ""),
        block_id=block_id,
        table_id=str(getattr(source_object, "table_id", "") or ""),
        source_text=source_text_by_block.get(block_id, "")
        or source_text_by_path.get(source_path, ""),
    )


def _source_for_value(
    source_map: dict[str, dict[str, HighlightedSource]],
    field_name: str,
    value: str,
) -> HighlightedSource | None:
    clean_value = normalize_spaces(str(value))
    field_sources = source_map.get(field_name, {})
    source = field_sources.get(clean_value) or field_sources.get("__field__")
    if source is not None:
        return source
    if field_name in {"coupon_rate", "maturity_date"}:
        return source_map.get("security_description", {}).get("__field__")
    return None


def _distinct_values(values) -> list[str]:
    distinct: list[str] = []
    for value in values:
        clean = normalize_spaces(str(value))
        if clean and clean not in distinct:
            distinct.append(clean)
    return distinct


def _variants(field_name: str, value: str) -> list[str]:
    clean_value = _clean_display_text(value)
    variants = [clean_value]
    if field_name == "maturity_date":
        variants.extend(_date_variants(value))
    if field_name == "coupon_rate":
        variants.extend(_coupon_variants(value))
    variants.extend(_phrase_anchor_variants(value))
    return _ordered_unique(
        normalize_spaces(variant)
        for variant in variants
        if normalize_spaces(variant) and len(normalize_spaces(variant)) >= 3
    )


def _date_variants(value: str) -> list[str]:
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", value.strip())
    if not match:
        return []
    month = int(match.group(1))
    day = int(match.group(2))
    year = match.group(3)
    if month < 1 or month > 12:
        return []
    month_name = MONTH_NAMES[month - 1]
    variants = [
        f"{month_name} {day}, {year}",
        f"{month_name} {day:02d}, {year}",
        f"{month_name} {day} {year}",
        f"{month_name} {day:02d} {year}",
        f"{month_name} {day},{year}",
        f"{month_name} {day:02d},{year}",
        f"{day} {month_name} {year}",
        f"{day:02d} {month_name} {year}",
    ]
    for abbreviation in MONTH_ABBREVIATIONS[month - 1]:
        variants.extend(
            [
                f"{abbreviation}. {day}, {year}",
                f"{abbreviation}. {day:02d}, {year}",
                f"{abbreviation} {day}, {year}",
                f"{abbreviation} {day:02d}, {year}",
                f"{abbreviation}. {day} {year}",
                f"{abbreviation}. {day:02d} {year}",
                f"{abbreviation} {day} {year}",
                f"{abbreviation} {day:02d} {year}",
                f"{day} {abbreviation}. {year}",
                f"{day:02d} {abbreviation}. {year}",
                f"{day} {abbreviation} {year}",
                f"{day:02d} {abbreviation} {year}",
            ]
        )
    return variants


def _coupon_variants(value: str) -> list[str]:
    text = value.strip()
    if text.endswith("%"):
        return [text.replace("%", " %")]
    return []


def _phrase_anchor_variants(value: str) -> list[str]:
    clean = _clean_display_text(value)
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9.$%,-]*", clean)
    if len(words) < 5:
        return []
    variants = [
        " ".join(words[: min(12, len(words))]),
        " ".join(words[: min(8, len(words))]),
    ]
    if len(words) > 14:
        middle = len(words) // 2
        variants.append(" ".join(words[middle : min(middle + 10, len(words))]))
    return variants


def _ordered_unique(values) -> list[str]:
    distinct: list[str] = []
    for value in values:
        if value and value not in distinct:
            distinct.append(value)
    return distinct


def _clean_display_text(value: str) -> str:
    text = normalize_spaces(str(value))
    text = repair_mojibake(text)
    replacements = {
        "\u00c3\u00a2\u00e2\u201a\u00ac\u00c5\u201c": "\u201c",
        "\u00c3\u00a2\u00e2\u201a\u00ac\u009d": "\u201d",
        "\u00c3\u00a2\u00e2\u201a\u00ac\u02dc": "\u2018",
        "\u00c3\u00a2\u00e2\u201a\u00ac\u00e2\u201e\u00a2": "\u2019",
        "\u00c3\u00a2\u00e2\u201a\u00ac\u00e2\u20ac\u0153": "\u2013",
        "\u00c3\u00a2\u00e2\u201a\u00ac\u00e2\u20ac\u009d": "\u2014",
        "\u00c3\u00a2\u20ac\u00c5\u201c": "\u201c",
        "\u00c3\u00a2\u20ac\u009d": "\u201d",
        "\u00c3\u00a2\u20ac\u02dc": "\u2018",
        "\u00c3\u00a2\u20ac\u2122": "\u2019",
        "\u00c3\u00a2\u20ac\u201c": "\u2013",
        "\u00c3\u00a2\u20ac\u201d": "\u2014",
        "ÃƒÂ¢Ã¢â€šÂ¬Ã…â€œ": "Ã¢â‚¬Å“",
        "ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â": "Ã¢â‚¬Â",
        "ÃƒÂ¢Ã¢â€šÂ¬Ã‹Å“": "Ã¢â‚¬Ëœ",
        "ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢": "Ã¢â‚¬â„¢",
        "ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Å“": "Ã¢â‚¬â€œ",
        "ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â": "Ã¢â‚¬â€",
        "Ãƒâ€šÃ‚Â£": "Ã‚Â£",
        "ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬": "Ã¢â€šÂ¬",
        "Ãƒâ€šÃ‚Â§": "Ã‚Â§",
        "Ãƒâ€š": "",
    }
    for bad, good in replacements.items():
        text = text.replace(bad, good)
    return normalize_spaces(text)


def _repair_mojibake(value: str) -> str:
    text = value
    for _ in range(3):
        if not any(marker in text for marker in ("ÃƒÆ’", "Ãƒâ€š", "ÃƒÂ¢Ã¢â€šÂ¬", "ÃƒÂ¢Ã¢â€šÂ¬Ã…â€œ", "ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â", "ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬")):
            break
        try:
            repaired = text.encode("cp1252").decode("utf-8")
        except UnicodeError:
            break
        if repaired == text:
            break
        text = repaired
    return text


