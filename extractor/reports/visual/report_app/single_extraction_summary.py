from __future__ import annotations

from html import escape
from typing import Any

from extractor.layers.sub_layers.extraction_result.results import (
    ExtractionResultLayerResult,
)
from extractor.lib.flow_manager import LayerName
from extractor.lib.reports.single_extraction_report import (
    ExtractionResult,
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.reports.visual.report_app.formatting import field_display_name


def render_single_extraction_summary_page(
    single_extraction_report: SingleExtractionReport,
    *,
    single_extraction_index: int = 0,
) -> str:
    layers_html = "\n".join(
        _render_layer_node(layer_report, index, single_extraction_index)
        for index, layer_report in enumerate(single_extraction_report.layers)
    )
    if not layers_html:
        layers_html = '<div class="single-empty-state">No layers recorded</div>'

    return f"""<section class="single-page">
  <header class="single-header">
    <div>
      <button class="single-back-button" type="button" data-back-page="execution-summary">&larr; Back to Exhibits</button>
      <h1 class="single-title">Single Extraction Summary</h1>
    </div>
    <div class="execution-time-pill">{escape(_format_duration(single_extraction_report.total_duration_ms))}</div>
  </header>

  <div class="single-scroll-body">
  {_render_final_status_card(single_extraction_report, single_extraction_index)}

  <div class="single-info-grid">
    {_render_info_card("Total Layers", str(single_extraction_report.total_layers))}
    {_render_info_card("Total Duration MS", _format_raw_ms(single_extraction_report.total_duration_ms))}
  </div>

  <div class="single-info-grid">
    {_render_info_card("Source Type", _source_label(single_extraction_report))}
    {_render_info_card("Input Source", _source_origin(single_extraction_report))}
  </div>

  <div class="single-info-grid is-one-column">
    {_render_info_card("Input Link", single_extraction_report.input_link)}
  </div>

  <section class="layer-flow-section">
    <div class="layer-flow-divider"></div>
    <h2 class="layer-flow-title">Extraction Layers</h2>
    <div class="layer-flow-legend">
      <span><i class="legend-dot is-success"></i>Success</span>
      <span><i class="legend-dot is-recoverable"></i>Recoverable</span>
      <span><i class="legend-dot is-manual-review"></i>Non-recoverable</span>
    </div>
    <div class="layer-flow">{layers_html}</div>
  </section>
  </div>
</section>"""


def _render_final_status_card(
    single_extraction_report: SingleExtractionReport,
    single_extraction_index: int,
) -> str:
    result_data = _latest_extraction_result_data(single_extraction_report)
    reason = _derived_status_reason(single_extraction_report, result_data)
    details_target = _extraction_result_details_target(
        single_extraction_report,
        single_extraction_index,
    )
    button_html = (
        f"""<button class="single-final-details-button" type="button" data-target-page="{escape(details_target[0])}" data-target-panel="{escape(details_target[1])}">See Details</button>"""
        if details_target is not None
        else ""
    )
    return f"""<details class="single-final-status {_final_status_class(single_extraction_report.extraction_result)}">
  <summary class="single-final-status-summary">
    <div class="single-final-status-left">
      <div class="single-card-label">Final Status</div>
      <div class="single-final-status-value">{escape(_final_status_label(single_extraction_report.extraction_result))}</div>
    </div>
    <div class="single-final-status-actions">
      {button_html}
      <span class="single-final-status-arrow" aria-hidden="true"></span>
    </div>
  </summary>
  <div class="single-final-status-details">
    <div class="single-final-reason-card">
      <div class="single-final-reason-label">Review Reason</div>
      <div class="single-final-reason-text">{escape(reason)}</div>
    </div>
  </div>
</details>"""


def _latest_extraction_result_data(
    single_extraction_report: SingleExtractionReport,
) -> ExtractionResultLayerResult | None:
    layer_report = single_extraction_report.get_layer_report(LayerName.EXTRACTION_RESULT)
    if layer_report is None:
        return None
    sublayer_report = layer_report.get_sublayer_report("Results")
    if sublayer_report is None:
        return None
    results = sublayer_report.results
    return results if isinstance(results, ExtractionResultLayerResult) else None


def _extraction_result_details_target(
    single_extraction_report: SingleExtractionReport,
    single_extraction_index: int,
) -> tuple[str, str] | None:
    for layer_index, layer_report in enumerate(single_extraction_report.layers):
        if layer_report.layer_name != LayerName.EXTRACTION_RESULT:
            continue
        for sublayer_index, sublayer_report in enumerate(
            layer_report.ordered_sublayer_reports
        ):
            if sublayer_report.name == "Results":
                return (
                    f"single-extraction-{single_extraction_index}-layer-{layer_index}",
                    f"layer-step-{sublayer_index}",
                )
    return None


def _derived_status_reason(
    single_extraction_report: SingleExtractionReport,
    result_data: ExtractionResultLayerResult | None,
) -> str:
    if single_extraction_report.extraction_result == ExtractionResult.SUCCESSFUL_EXTRACTION:
        return "All required fields and required mappings passed final checks."
    reasons: list[str] = []
    if result_data is not None:
        for row in result_data.rule_checks:
            if getattr(row, "causes_failure", False):
                reasons.append(f"{field_display_name(str(row.field))} did not pass required checks")
        reasons.extend(_flag_reason(flag) for flag in result_data.general_flags)
        for row in result_data.result_rows:
            reasons.extend(_flag_reason(flag, field_name=str(row.field)) for flag in row.flags)
    reasons = _unique_nonempty(reasons)
    if not reasons:
        return "Manual review is required by final extraction checks."
    if len(reasons) == 1:
        return reasons[0]
    return "; ".join(reasons[:3])


def _flag_reason(flag: Any, field_name: str = "") -> str:
    label = str(getattr(flag, "label", "") or "").strip()
    message = str(getattr(flag, "message", "") or "").strip()
    if _flag_type_value(flag) != "manual_review":
        return ""
    if label:
        if field_name:
            return f"{field_display_name(field_name)}: {label}"
        return label
    return message


def _unique_nonempty(values: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        clean = " ".join(str(value).split())
        if not clean or clean in seen:
            continue
        seen.add(clean)
        unique.append(clean)
    return unique


def _flag_type_value(flag: Any) -> str:
    flag_type = getattr(flag, "type", "")
    return str(getattr(flag_type, "value", flag_type))


def _render_info_card(label: str, value: str) -> str:
    return f"""<div class="single-info-card">
  <div class="single-card-label">{escape(label)}</div>
  <div class="single-info-value" title="{escape(value)}">{escape(value)}</div>
</div>"""


def _source_label(single_extraction_report: SingleExtractionReport) -> str:
    source_kind = single_extraction_report.source_kind or _source_kind_from_input(
        single_extraction_report.input_link
    )
    return "Local HTML" if source_kind == "local_html" else "URL"


def _source_origin(single_extraction_report: SingleExtractionReport) -> str:
    if not single_extraction_report.source_file:
        return "Direct input"
    if single_extraction_report.source_row_number is None:
        return single_extraction_report.source_file
    return f"{single_extraction_report.source_file} | row {single_extraction_report.source_row_number}"


def _source_kind_from_input(input_link: str) -> str:
    if input_link.lower().startswith(("http://", "https://")):
        return "url"
    return "local_html"


def _render_layer_node(
    layer_report: Any,
    index: int,
    single_extraction_index: int,
) -> str:
    layer_name = _layer_name(layer_report)
    status = getattr(layer_report, "extraction_status", None)
    duration_ms = float(getattr(layer_report, "total_duration_ms", 0.0) or 0.0)
    target_page = f"single-extraction-{single_extraction_index}-layer-{index}"
    return f"""<div class="layer-flow-node {_layer_status_class(status)} {_layer_color_class(layer_name)}" data-target-page="{escape(target_page)}">
  <div class="layer-flow-node-inner">
    <div class="layer-number">{index + 1}</div>
    <div class="layer-name">{escape(layer_name)}</div>
    <div class="layer-duration-pill">{escape(_format_duration(duration_ms))}</div>
  </div>
</div>"""


def _layer_name(layer_report: Any) -> str:
    layer_name = getattr(layer_report, "layer_name", "")
    if layer_name:
        return _title_from_identifier(str(layer_name))
    return _title_from_identifier(type(layer_report).__name__)


def _title_from_identifier(value: str) -> str:
    cleaned = value.replace("_", " ").replace("-", " ").strip()
    words = cleaned.split()
    if not words:
        return "Unknown Layer"
    return " ".join(word[:1].upper() + word[1:] for word in words)


def _final_status_label(extraction_result: ExtractionResult | None) -> str:
    if extraction_result == ExtractionResult.SUCCESSFUL_EXTRACTION:
        return "Successful Extraction"
    if extraction_result == ExtractionResult.MANUAL_REVIEW:
        return "Manual Review"
    return "Unknown"


def _final_status_class(extraction_result: ExtractionResult | None) -> str:
    if extraction_result == ExtractionResult.SUCCESSFUL_EXTRACTION:
        return "is-success"
    if extraction_result == ExtractionResult.MANUAL_REVIEW:
        return "is-manual-review"
    return "is-neutral"


def _layer_status_class(extraction_status: ExtractionStatus | None) -> str:
    if extraction_status == ExtractionStatus.SUCCESS:
        return "is-success"
    if extraction_status == ExtractionStatus.RECOVERABLE_FAILURE:
        return "is-recoverable"
    if extraction_status == ExtractionStatus.UNRECOVERABLE_FAILURE:
        return "is-manual-review"
    return "is-neutral"


def _layer_color_class(layer_name: str) -> str:
    normalized = layer_name.lower().replace(" ", "-")
    mapping = {
        "entry": "is-layer-entry",
        "preprocess-file": "is-layer-preprocess",
        "core-extraction": "is-layer-core",
        "partial-search": "is-layer-partial-search",
        "accuracy-check": "is-layer-accuracy-check",
        "reference-mapping": "is-layer-reference-mapping",
        "extraction-result": "is-layer-extraction-result",
    }
    return mapping.get(normalized, "is-layer-neutral")


def _format_duration(duration_ms: float) -> str:
    if duration_ms <= 0:
        return "<1ms"
    if duration_ms < 1:
        return "<1ms"
    if duration_ms < 1000:
        return f"{round(duration_ms)}ms"
    duration_seconds = duration_ms / 1000
    return f"{duration_seconds:.2f}".rstrip("0").rstrip(".") + "s"


def _format_raw_ms(duration_ms: float) -> str:
    return f"{duration_ms:.2f}".rstrip("0").rstrip(".")
