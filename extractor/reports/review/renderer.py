from __future__ import annotations

from pathlib import Path

from extractor.lib.reports.execution_report import ExecutionReport
from extractor.reports.review.formatting import (
    _format_duration,
    _md,
    _result_text,
    _source_text,
)
from extractor.reports.review.sections import (
    _candidate_summary_markdown,
    _field_results_markdown,
    _field_source_summary_markdown,
    _final_security_bundles_markdown,
    _layer_timeline_markdown,
    _model_review_markdown,
    _optimization_notes_markdown,
    _reference_mapping_markdown,
    _technical_failures_markdown,
)


def render_review_report_markdown(
    execution_report: ExecutionReport,
    *,
    run_id: str,
    active_profiles: tuple[str, ...] = (),
) -> str:
    stats = execution_report.execution_stats
    lines = [
        "# Extraction Review Report",
        "",
        "## Run Summary",
        "",
        f"- Run ID: `{_md(run_id)}`",
        f"- Active profiles: {_md(', '.join(active_profiles) or 'none')}",
        f"- Total extractions: {stats.total_extracted_report_count}",
        f"- Successful extractions: {stats.successful_extraction_count}",
        f"- Manual review: {stats.manual_review_count}",
    ]
    if execution_report.workbook_path:
        lines.append(f"- Latest workbook path: `{_md(str(execution_report.workbook_path))}`")
    lines.append("")

    for index, single_report in enumerate(execution_report.single_extractions, start=1):
        lines.extend(_single_extraction_markdown(index, single_report))

    return "\n".join(lines).rstrip() + "\n"

def _single_extraction_markdown(index: int, single_report) -> list[str]:
    title = single_report.title or Path(single_report.input_link).name
    lines = [
        f"## {index}. {_md(title)}",
        "",
        f"- Input: `{_md(single_report.input_link)}`",
        f"- Final result: **{_result_text(single_report.extraction_result)}**",
        f"- Duration: {_format_duration(single_report.total_duration_ms)}",
        f"- Layers run: {single_report.total_layers or len(single_report.layers)}",
        "",
    ]
    if single_report.source_file or single_report.source_row_number:
        source = _source_text(single_report)
        if source:
            lines.extend([f"- Source: {_md(source)}", ""])

    lines.extend(_layer_timeline_markdown(single_report))
    lines.extend(_field_results_markdown(single_report))
    lines.extend(_final_security_bundles_markdown(single_report))
    lines.extend(_field_source_summary_markdown(single_report))
    lines.extend(_candidate_summary_markdown(single_report))
    lines.extend(_model_review_markdown(single_report))
    lines.extend(_reference_mapping_markdown(single_report))
    lines.extend(_technical_failures_markdown(single_report))
    lines.extend(_optimization_notes_markdown(single_report))
    lines.append("")
    return lines
