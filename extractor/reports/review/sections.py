from __future__ import annotations

from extractor.lib.flow_manager import LayerName
from extractor.text.normalization import normalize_spaces
from extractor.reports.review.formatting import (
    _decision_value,
    _field_label,
    _flag_labels,
    _format_duration,
    _format_score,
    _join_values,
    _match_key,
    _md,
    _ordered_unique,
    _status_text,
    _truncate,
)
from extractor.reports.review.models import FIELD_CANDIDATE_ATTR, FIELD_MAPPING


def _layer_timeline_markdown(single_report) -> list[str]:
    lines = [
        "### Layer Timeline",
        "",
        "| Layer | Status | Duration | Sublayers |",
        "| --- | --- | ---: | --- |",
    ]
    for layer_report in single_report.layers:
        sublayers = "; ".join(
            f"{_md(sublayer.name)} ({_status_text(sublayer.extraction_status)}, "
            f"{_format_duration(sublayer.total_duration_ms)})"
            for sublayer in layer_report.ordered_sublayer_reports
        )
        lines.append(
            "| "
            f"{_md(str(layer_report.layer_name))} | "
            f"{_status_text(layer_report.extraction_status)} | "
            f"{_format_duration(layer_report.total_duration_ms)} | "
            f"{_md(sublayers or 'none')} |"
        )
    lines.append("")
    return lines

def _field_results_markdown(single_report) -> list[str]:
    result = _result_layer_result(single_report)
    if result is None:
        return []
    score_by_field = _resolved_scores(getattr(result, "core_extraction", None))
    required_by_field = {
        row.field: bool(row.required_for_acceptance)
        for row in list(getattr(result, "rule_checks", []) or [])
    }
    lines = [
        "### Final Field Values",
        "",
        "| Field | Required | Values | Score | Flags |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for row in list(getattr(result, "result_rows", []) or []):
        lines.append(
            "| "
            f"{_field_label(row.field)} | "
            f"{'yes' if required_by_field.get(row.field, False) else 'no'} | "
            f"{_md(_join_values(row.values) or 'missing')} | "
            f"{_format_score(score_by_field.get(row.field))} | "
            f"{_md(_flag_labels(row.flags) or 'none')} |"
        )
    general_flags = _flag_labels(getattr(result, "general_flags", []) or [])
    if general_flags:
        lines.extend(["", f"- General flags: {_md(general_flags)}"])
    lines.append("")
    return lines

def _final_security_bundles_markdown(single_report) -> list[str]:
    result = _final_security_bundles_result(single_report)
    records = list(getattr(result, "records", []) or [])
    bundles = [
        bundle
        for record in records
        for bundle in list(getattr(record, "bundles", []) or [])
    ]
    if not bundles:
        return []
    lines = [
        "### Final Security Bundles",
        "",
        "| Security | Coupon | Maturity | Status |",
        "| --- | --- | --- | --- |",
    ]
    display_bundles = _prioritized_review_bundles(bundles)
    for bundle in display_bundles[:12]:
        lines.append(
            "| "
            f"{_md(_truncate(getattr(bundle, 'security_description', '') or 'none', 120))} | "
            f"{_md(getattr(bundle, 'coupon_rate', '') or 'none')} | "
            f"{_md(getattr(bundle, 'maturity_date', '') or 'none')} | "
            f"{'complete' if getattr(bundle, 'complete', False) else 'partial'} |"
        )
    if len(display_bundles) > 12:
        lines.append(
            f"| {_md(f'+{len(display_bundles) - 12} more bundles')} |  |  |  |"
        )
    lines.append("")
    return lines

def _prioritized_review_bundles(bundles: list) -> list:
    partial = [bundle for bundle in bundles if not getattr(bundle, "complete", False)]
    complete = [bundle for bundle in bundles if getattr(bundle, "complete", False)]
    return partial + complete

def _field_source_summary_markdown(single_report) -> list[str]:
    result = _result_layer_result(single_report)
    if result is None:
        return []
    rows = list(getattr(result, "result_rows", []) or [])
    if not rows:
        return []
    lines = [
        "### Field Source Summary",
        "",
        "| Field | Source | Candidate Rank | Notes |",
        "| --- | --- | ---: | --- |",
    ]
    source_by_field = _field_sources(single_report)
    notes_by_field = _field_source_notes(single_report)
    for row in rows:
        source = source_by_field.get(row.field, "missing" if not row.values else "Core")
        rank = _candidate_rank(single_report, row.field, row.values)
        lines.append(
            "| "
            f"{_field_label(row.field)} | "
            f"{_md(source)} | "
            f"{rank or ''} | "
            f"{_md(_join_values(notes_by_field.get(row.field, [])) or 'none')} |"
        )
    lines.append("")
    return lines

def _candidate_summary_markdown(single_report) -> list[str]:
    extraction_bundle = _core_extract_candidates(single_report)
    if extraction_bundle is None:
        return []
    exhibits = list(getattr(extraction_bundle, "exhibits", []) or [])
    if not exhibits:
        return []
    lines = [
        "### Top Candidates",
        "",
        "| Field | Value | Score | Signals | Source |",
        "| --- | --- | ---: | --- | --- |",
    ]
    row_count = 0
    for exhibit in exhibits:
        for field_name, attr_name in FIELD_CANDIDATE_ATTR.items():
            candidates = list(getattr(exhibit, attr_name, []) or [])[:3]
            for candidate in candidates:
                row_count += 1
                lines.append(
                    "| "
                    f"{_field_label(field_name)} | "
                    f"{_md(_truncate(_candidate_value(candidate), 120))} | "
                    f"{_format_score(getattr(candidate, 'score', None))} | "
                    f"{_md(_signals(candidate))} | "
                    f"{_md(_candidate_source(candidate))} |"
                )
    if row_count == 0:
        return []
    lines.append("")
    return lines

def _model_review_markdown(single_report) -> list[str]:
    lines: list[str] = []
    partial_rows = _partial_search_rows(single_report)
    accuracy_rows = _accuracy_check_rows(single_report)
    if partial_rows:
        lines.extend(
            [
                "### Partial Search Model Decisions",
                "",
                "| Field | Decision | Values | Reason | Model |",
                "| --- | --- | --- | --- | --- |",
                *partial_rows,
                "",
            ]
        )
    if accuracy_rows:
        lines.extend(
            [
                "### Accuracy Check Model Decisions",
                "",
                "| Field | Decision | Values | Reason | Model |",
                "| --- | --- | --- | --- | --- |",
                *accuracy_rows,
                "",
            ]
        )
    return lines

def _reference_mapping_markdown(single_report) -> list[str]:
    reference_result = _reference_mapping_result(single_report)
    if reference_result is None:
        return []
    lines = [
        "### Reference Mapping",
        "",
        "| Mapping | Status | Known | Unknown | Model reason |",
        "| --- | --- | --- | --- | --- |",
    ]
    for record in list(getattr(reference_result.calendar_mapping, "records", []) or []):
        model_response = getattr(record, "model_response", None)
        lines.append(
            "| Calendar | "
            f"{_md(getattr(record, 'status', ''))} | "
            f"{_md(_join_values(getattr(record, 'mapped_locations', [])) or 'none')} | "
            f"{_md(_join_values(getattr(record, 'unknown_locations', [])) or 'none')} | "
            f"{_md(_truncate(getattr(model_response, 'reason', '') or '', 160) or 'none')} |"
        )
    for record in list(
        getattr(reference_result.governing_law_mapping, "records", []) or []
    ):
        model_response = getattr(record, "model_response", None)
        lines.append(
            "| Governing law | "
            f"{_md(getattr(record, 'status', ''))} | "
            f"{_md(_join_values(getattr(record, 'known_jurisdictions', [])) or 'none')} | "
            f"{_md(_join_values(getattr(record, 'unknown_jurisdictions', [])) or 'none')} | "
            f"{_md(_truncate(getattr(model_response, 'reason', '') or '', 160) or 'none')} |"
        )
    lines.append("")
    return lines

def _technical_failures_markdown(single_report) -> list[str]:
    failures: list[tuple[str, str, str]] = []
    for layer_report in single_report.layers:
        for sublayer in layer_report.ordered_sublayer_reports:
            results = getattr(sublayer, "results", None)
            for response in list(getattr(results, "responses", []) or []):
                if _decision_value(getattr(response, "decision", "")) == "technical failure":
                    failures.append(
                        (
                            str(layer_report.layer_name),
                            getattr(response, "field_name", "")
                            or getattr(response, "mapping_name", "")
                            or "model request",
                            getattr(response, "reason", "") or "technical failure",
                        )
                    )
            if type(results).__name__ == "LayerTimeoutResult":
                failures.append(
                    (
                        str(layer_report.layer_name),
                        sublayer.name,
                        getattr(results, "message", "") or "layer timeout",
                    )
                )
    if not failures:
        return []
    lines = [
        "### Technical Failures",
        "",
        "| Layer | Area | Message |",
        "| --- | --- | --- |",
    ]
    for layer, area, message in failures[:10]:
        lines.append(
            "| "
            f"{_md(layer)} | "
            f"{_md(area or 'unknown')} | "
            f"{_md(_truncate(message, 180))} |"
        )
    if len(failures) > 10:
        lines.append(f"| +{len(failures) - 10} more |  |  |")
    lines.append("")
    return lines

def _optimization_notes_markdown(single_report) -> list[str]:
    result = _result_layer_result(single_report)
    if result is None:
        return []
    notes: list[str] = []
    for row in list(getattr(result, "rule_checks", []) or []):
        if row.required_for_acceptance and not row.found:
            notes.append(f"Missing required field: {_field_label(row.field)}.")
        if row.causes_failure:
            notes.append(f"Manual review cause: {_field_label(row.field)}.")
    notes.extend(_bundle_alignment_notes(single_report))
    notes.extend(_candidate_quality_notes(single_report))
    notes.extend(_performance_notes(single_report))
    notes.extend(_reference_mapping_notes(single_report))
    reviewed_sources = _field_sources(single_report)
    for field_name, score in _resolved_scores(getattr(result, "core_extraction", None)).items():
        if not _final_result_values(result, field_name):
            continue
        if _final_bundle_values(single_report, field_name):
            continue
        if reviewed_sources.get(field_name) in {"Model Reviewed", "Partial Search"}:
            continue
        if score is not None and 0 < score < 0.7:
            notes.append(
                f"Low selected score for {_field_label(field_name)}: "
                f"{_format_score(score)}."
            )
    for result_row in _partial_search_model_results(single_report):
        if _decision_value(getattr(result_row, "decision", "")) == "data exists":
            notes.append(
                f"Partial search recovered {_field_label(result_row.field_name)}."
            )
        if _decision_value(getattr(result_row, "decision", "")) == "technical failure":
            notes.append(
                f"Technical failure in partial search for "
                f"{_field_label(result_row.field_name)}."
            )
    model_selected_fields = _model_selected_fields(single_report)
    for result_row in _accuracy_check_model_results(single_report):
        field_name = str(getattr(result_row, "field_name", ""))
        if field_name in model_selected_fields:
            continue
        if _decision_value(getattr(result_row, "decision", "")) == "invalid":
            notes.append(
                f"Accuracy check removed invalid {_field_label(field_name)} candidate(s)."
            )
        if _decision_value(getattr(result_row, "decision", "")) == "technical failure":
            notes.append(
                f"Technical failure in accuracy check for "
                f"{_field_label(result_row.field_name)}."
            )
    notes = _ordered_unique(notes)
    if not notes:
        return []
    return ["### Review Notes", "", *[f"- {_md(note)}" for note in notes], ""]

def _bundle_alignment_notes(single_report) -> list[str]:
    notes: list[str] = []
    final_bundle = _final_security_bundles_result(single_report)
    partial_count = sum(
        1
        for record in list(getattr(final_bundle, "records", []) or [])
        for bundle in list(getattr(record, "bundles", []) or [])
        if not getattr(bundle, "complete", False)
    )
    if partial_count:
        notes.append(f"Final security bundle check: {partial_count} partial bundle(s).")
    return notes

def _candidate_quality_notes(single_report) -> list[str]:
    extraction_bundle = _core_extract_candidates(single_report)
    exhibits = list(getattr(extraction_bundle, "exhibits", []) or [])
    notes: list[str] = []
    for exhibit in exhibits:
        for field_name, attr_name in FIELD_CANDIDATE_ATTR.items():
            candidates = list(getattr(exhibit, attr_name, []) or [])
            long_count = sum(
                1 for candidate in candidates if len(_candidate_value(candidate)) > 350
            )
            if long_count:
                notes.append(
                    f"Candidate quality: {_field_label(field_name)} has "
                    f"{long_count} long candidate(s)."
                )
            duplicate_count = _duplicate_candidate_count(candidates)
            if duplicate_count >= 10:
                notes.append(
                    f"Candidate quality: {_field_label(field_name)} has "
                    f"{duplicate_count} duplicate/overlapping-looking candidate(s)."
                )
    return notes[:8]

def _performance_notes(single_report) -> list[str]:
    notes: list[str] = []
    for layer_report in single_report.layers:
        if float(layer_report.total_duration_ms or 0.0) >= 5000:
            notes.append(
                f"Performance hotspot: {layer_report.layer_name} took "
                f"{_format_duration(layer_report.total_duration_ms)}."
            )
        for sublayer in layer_report.ordered_sublayer_reports:
            if float(sublayer.total_duration_ms or 0.0) >= 3000:
                notes.append(
                    f"Performance hotspot: {layer_report.layer_name} / "
                    f"{sublayer.name} took {_format_duration(sublayer.total_duration_ms)}."
                )
                if (
                    layer_report.layer_name == LayerName.CORE_EXTRACTION
                    and sublayer.name == "Extract Candidates"
                ):
                    notes.extend(_extract_candidate_field_timing_notes(single_report))
    return notes

def _extract_candidate_field_timing_notes(single_report) -> list[str]:
    extraction_bundle = _core_extract_candidates(single_report)
    durations = dict(getattr(extraction_bundle, "stats", {}).get("field_duration_ms", {}) or {})
    if not durations:
        return []
    slow_fields = [
        (field_name, float(duration_ms))
        for field_name, duration_ms in durations.items()
        if float(duration_ms) >= 1000
    ]
    slow_fields.sort(key=lambda item: item[1], reverse=True)
    return [
        "Performance detail: Extract Candidates / "
        f"{_field_label(field_name)} took {_format_duration(duration_ms)}."
        for field_name, duration_ms in slow_fields[:3]
    ]

def _reference_mapping_notes(single_report) -> list[str]:
    reference_result = _reference_mapping_result(single_report)
    if reference_result is None:
        return []
    notes: list[str] = []
    for record in list(getattr(reference_result.calendar_mapping, "records", []) or []):
        if getattr(record, "unverified", False):
            notes.append(
                "Reference mapping: calendar value(s) were found from configured text "
                "but not model verified."
            )
        unknown = list(getattr(record, "unknown_locations", []) or [])
        if unknown:
            notes.append(
                f"Reference mapping: unknown calendar location(s): {_join_values(unknown)}."
            )
    for record in list(
        getattr(reference_result.governing_law_mapping, "records", []) or []
    ):
        if getattr(record, "unverified", False):
            notes.append(
                "Reference mapping: governing-law value(s) were found from configured "
                "text but not model verified."
            )
        unknown = list(getattr(record, "unknown_jurisdictions", []) or [])
        if unknown:
            notes.append(
                "Reference mapping: unknown governing-law jurisdiction(s): "
                f"{_join_values(unknown)}."
            )
    return notes

def _partial_search_rows(single_report) -> list[str]:
    rows: list[str] = []
    for result in _partial_search_model_results(single_report):
        rows.append(
            "| "
            f"{_field_label(result.field_name)} | "
            f"{_md(_decision_value(result.decision))} | "
            f"{_md(_join_values(getattr(result, 'values', []) or []) or 'none')} | "
            f"{_md(_truncate(getattr(result, 'reason', '') or '', 160) or 'none')} | "
            f"{_md(getattr(result, 'model', '') or 'unknown')} |"
        )
    return rows

def _accuracy_check_rows(single_report) -> list[str]:
    rows: list[str] = []
    model_selected_fields = _model_selected_fields(single_report)
    for result in _accuracy_check_model_results(single_report):
        if str(getattr(result, "field_name", "")) in model_selected_fields:
            continue
        values = [
            f"{item.value}: {_decision_value(item.decision)}"
            for item in list(getattr(result, "value_results", []) or [])
        ]
        rows.append(
            "| "
            f"{_field_label(result.field_name)} | "
            f"{_md(_decision_value(result.decision))} | "
            f"{_md(_join_values(values) or 'none')} | "
            f"{_md(_truncate(getattr(result, 'reason', '') or '', 160) or 'none')} | "
            f"{_md(getattr(result, 'model', '') or 'unknown')} |"
        )
    return rows

def _partial_search_model_results(single_report) -> list:
    results = []
    for layer_report in _layer_reports(single_report, LayerName.PARTIAL_SEARCH):
        sublayer_report = layer_report.get_sublayer_report("Model Response")
        bundle = getattr(sublayer_report, "results", None)
        results.extend(list(getattr(bundle, "responses", []) or []))
    return results

def _accuracy_check_model_results(single_report) -> list:
    results = []
    for layer_report in _layer_reports(single_report, LayerName.ACCURACY_CHECK):
        sublayer_report = layer_report.get_sublayer_report("Model Response")
        bundle = getattr(sublayer_report, "results", None)
        results.extend(list(getattr(bundle, "responses", []) or []))
    return results

def _reference_mapping_result(single_report):
    layer_report = single_report.get_layer_report(LayerName.REFERENCE_MAPPING)
    if layer_report is None:
        return None
    sublayer_report = layer_report.get_sublayer_report("Results")
    return getattr(sublayer_report, "results", None)

def _final_security_bundles_result(single_report):
    layer_report = single_report.get_layer_report(LayerName.EXTRACTION_RESULT)
    if layer_report is None:
        return None
    sublayer_report = layer_report.get_sublayer_report("Final Security Bundles")
    return getattr(sublayer_report, "results", None)

def _final_bundle_values(single_report, field_name: str) -> list[str]:
    if field_name not in {"coupon_rate", "maturity_date"}:
        return []
    result = _final_security_bundles_result(single_report)
    values: list[str] = []
    for record in list(getattr(result, "records", []) or []):
        for bundle in list(getattr(record, "bundles", []) or []):
            value = normalize_spaces(str(getattr(bundle, field_name, "") or ""))
            if value and value not in values:
                values.append(value)
    return values

def _final_result_values(result, field_name: str) -> list[str]:
    for row in list(getattr(result, "result_rows", []) or []):
        if getattr(row, "field", "") != field_name:
            continue
        return [
            normalize_spaces(str(value))
            for value in list(getattr(row, "values", []) or [])
            if normalize_spaces(str(value))
        ]
    return []

def _result_layer_result(single_report):
    layer_report = single_report.get_layer_report(LayerName.EXTRACTION_RESULT)
    if layer_report is None:
        return None
    sublayer_report = layer_report.get_sublayer_report("Results")
    return getattr(sublayer_report, "results", None)

def _core_extract_candidates(single_report):
    layer_report = single_report.get_layer_report(LayerName.CORE_EXTRACTION)
    if layer_report is None:
        return None
    sublayer_report = layer_report.get_sublayer_report("Extract Candidates")
    return getattr(sublayer_report, "results", None)

def _field_sources(single_report) -> dict[str, str]:
    sources: dict[str, str] = {}
    reasons_by_field = _resolution_reasons_by_field(single_report)
    for field_name, reasons in reasons_by_field.items():
        if "security_bundle_resolution" in reasons:
            sources[field_name] = "Bundle Patched"
    for layer_report in single_report.layers:
        if layer_report.layer_name == LayerName.PARTIAL_SEARCH:
            for result in _model_response_results(layer_report):
                if _decision_value(getattr(result, "decision", "")) == "data exists":
                    sources[str(getattr(result, "field_name", ""))] = "Partial Search"
        if layer_report.layer_name == LayerName.ACCURACY_CHECK:
            for result in _model_response_results(layer_report):
                field_name = str(getattr(result, "field_name", ""))
                if _decision_value(getattr(result, "decision", "")) == "valid":
                    sources[field_name] = "Model Reviewed"
                if _decision_value(getattr(result, "decision", "")) == "invalid":
                    reasons = reasons_by_field.get(field_name, [])
                    if "accuracy_check_removed_invalid_values" in reasons:
                        sources[field_name] = "Model Reviewed"
                    else:
                        sources[field_name] = "Accuracy Rejected"
    return {field: source for field, source in sources.items() if field}

def _model_response_results(layer_report) -> list:
    sublayer_report = layer_report.get_sublayer_report("Model Response")
    bundle = getattr(sublayer_report, "results", None)
    return list(getattr(bundle, "responses", []) or [])

def _field_source_notes(single_report) -> dict[str, list[str]]:
    notes: dict[str, list[str]] = {}
    for field_name, reasons in _resolution_reasons_by_field(single_report).items():
        for reason in reasons:
            if reason in {
                "partial_search_selected_value",
                "security_bundle_resolution",
                "accuracy_check_removed_invalid_values",
                "accuracy_check_invalidated_value",
            }:
                notes.setdefault(field_name, []).append(reason)
    return notes

def _model_selected_fields(single_report) -> set[str]:
    selected: set[str] = set()
    for field_name, reasons in _resolution_reasons_by_field(single_report).items():
        if "partial_search_selected_value" in reasons:
            selected.add(field_name)
    result = _result_layer_result(single_report)
    core_extraction = getattr(result, "core_extraction", None)
    records = list(
        getattr(getattr(core_extraction, "resolved_bundle", None), "records", []) or []
    )
    if not records:
        return selected
    resolved = records[0]
    for field_name in FIELD_MAPPING:
        field_object = getattr(resolved, field_name, None)
        if any(
            getattr(flag, "name", "") == "partial_search_selected_value"
            for flag in list(getattr(field_object, "flags", []) or [])
        ):
            selected.add(field_name)
    return selected

def _resolution_reasons_by_field(single_report) -> dict[str, list[str]]:
    result = _result_layer_result(single_report)
    core_extraction = getattr(result, "core_extraction", None)
    records = list(getattr(getattr(core_extraction, "resolved_bundle", None), "records", []) or [])
    if not records:
        return {}
    resolved = records[0]
    reasons: dict[str, list[str]] = {}
    for field_name in FIELD_MAPPING:
        field_object = getattr(resolved, field_name, None)
        field_reasons = [
            normalize_spaces(str(reason))
            for reason in list(getattr(field_object, "resolution_reasons", []) or [])
            if normalize_spaces(str(reason))
        ]
        if field_reasons:
            reasons[field_name] = _ordered_unique(field_reasons)
    return reasons

def _candidate_rank(single_report, field_name: str, values: list[str]) -> str:
    extraction_bundle = _core_extract_candidates(single_report)
    exhibits = list(getattr(extraction_bundle, "exhibits", []) or [])
    attr_name = FIELD_CANDIDATE_ATTR.get(field_name)
    if not exhibits or not attr_name or not values:
        return ""
    candidates = list(getattr(exhibits[0], attr_name, []) or [])
    ranks = []
    for value in values:
        value_key = _match_key(value)
        for index, candidate in enumerate(candidates, start=1):
            candidate_value = _candidate_value(candidate)
            candidate_key = _match_key(candidate_value)
            if value_key and (
                value_key == candidate_key
                or value_key in candidate_key
                or candidate_key in value_key
            ):
                ranks.append(str(index))
                break
    return _join_values(_ordered_unique(ranks))

def _layer_reports(single_report, layer_name: LayerName) -> list:
    return [
        layer_report
        for layer_report in single_report.layers
        if layer_report.layer_name == layer_name
    ]

def _resolved_scores(core_extraction) -> dict[str, float | None]:
    records = list(getattr(getattr(core_extraction, "resolved_bundle", None), "records", []) or [])
    resolved = records[0] if records else None
    if resolved is None:
        return {}
    scores: dict[str, float | None] = {}
    for field_name in FIELD_MAPPING:
        field_object = getattr(resolved, field_name, None)
        scores[field_name] = getattr(field_object, "score", None)
    return scores

def _candidate_value(candidate) -> str:
    for attr_name in (
        "candidate_value",
        "security_description",
        "value",
        "name",
        "raw_value",
        "text",
    ):
        value = normalize_spaces(str(getattr(candidate, attr_name, "") or ""))
        if value:
            return value
    return ""

def _candidate_source(candidate) -> str:
    block_id = getattr(candidate, "block_id", None)
    table_id = getattr(candidate, "table_id", None)
    source = block_id or table_id or getattr(candidate, "source_kind", "") or "source"
    order = getattr(candidate, "order", "")
    return f"{source} order {order}".strip()

def _signals(candidate) -> str:
    reasons = list(getattr(candidate, "score_reasons", []) or [])
    extra = f"; +{len(reasons) - 5} more" if len(reasons) > 5 else ""
    return _join_values(reasons[:5]) + extra

def _duplicate_candidate_count(candidates: list) -> int:
    seen: set[str] = set()
    duplicates = 0
    for candidate in candidates:
        key = _match_key(_candidate_value(candidate))
        if not key:
            continue
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
    return duplicates
