from __future__ import annotations

from html import escape
from typing import Any

from extractor.lib.reports.layer_report import LayerReport
from extractor.lib.reports.single_extraction_report import ExtractionStatus
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.reports.visual.report_app.layer_visuals.registry import (
    build_sublayer_visual,
)


def render_layer_summary_page(
    layer_report: LayerReport,
    *,
    back_page_id: str,
) -> str:
    layer_name = _title_from_identifier(str(layer_report.layer_name))
    sublayer_reports = layer_report.ordered_sublayer_reports
    effective_statuses = _effective_sublayer_statuses(sublayer_reports)
    sublayer_nav = "\n".join(
        _render_sublayer_nav_item(
            sublayer_report,
            index,
            effective_statuses[index],
            has_next=index < len(sublayer_reports) - 1,
        )
        for index, sublayer_report in enumerate(sublayer_reports)
    )
    sublayer_panes = "\n".join(
        _render_sublayer_panel(layer_report, sublayer_report, index)
        for index, sublayer_report in enumerate(sublayer_reports)
    )
    if not sublayer_nav:
        sublayer_nav = '<div class="layer-step-empty">No sublayers recorded</div>'

    return f"""<section class="layer-summary-page" data-layer-summary-page>
  <aside class="layer-summary-sidebar">
    <button class="layer-back-button" type="button" data-back-page="{escape(back_page_id)}">&larr; Back to Layers</button>
    <button class="layer-summary-selector is-active" type="button" data-layer-panel-target="layer-summary">
      Layer Summary
    </button>
    <div class="layer-step-nav">{sublayer_nav}</div>
  </aside>

  <main class="layer-summary-main">
    {_render_panel_header("Layer Summary", layer_name, layer_report.total_duration_ms)}
    {_render_layer_summary_panel(layer_report)}
    {sublayer_panes}
  </main>
</section>"""


def _render_layer_summary_panel(layer_report: LayerReport) -> str:
    layer_name = _title_from_identifier(str(layer_report.layer_name))
    return f"""<section class="layer-panel is-active" data-layer-panel-id="layer-summary" data-panel-eyebrow="Layer Summary" data-panel-title="{escape(layer_name)}" data-panel-duration="{escape(_format_duration(layer_report.total_duration_ms))}">
  <div class="layer-summary-card-grid">
    {_render_info_card("Step Count", str(layer_report.total_sublayer_count))}
    {_render_info_card("Time Used", _format_duration(layer_report.total_duration_ms))}
  </div>
  <div class="layer-description-grid">
    {_render_description_card("in", "Layer Input", layer_report.description.layer_input_description)}
    {_render_description_card("res", "Layer Result", layer_report.description.layer_output_description)}
  </div>
</section>"""


def _render_sublayer_nav_item(
    sublayer_report: SubLayerReport,
    index: int,
    effective_status: ExtractionStatus | None,
    *,
    has_next: bool,
) -> str:
    panel_id = f"layer-step-{index}"
    status_class = _sublayer_status_class(effective_status)
    next_class = "has-next" if has_next else ""
    return f"""<button class="layer-step-nav-item {status_class} {next_class}" type="button" data-layer-panel-target="{escape(panel_id)}">
  <span class="layer-step-number">{index + 1}</span>
  <span class="layer-step-label">{escape(_title_from_identifier(sublayer_report.name))}</span>
</button>"""


def _render_sublayer_panel(
    layer_report: LayerReport,
    sublayer_report: SubLayerReport,
    index: int,
) -> str:
    panel_id = f"layer-step-{index}"
    sublayer_name = _title_from_identifier(sublayer_report.name)
    pane_content = build_sublayer_visual(
        layer_report.layer_name,
        sublayer_report.name,
        sublayer_report.results,
    )
    return f"""<section class="layer-panel" data-layer-panel-id="{escape(panel_id)}" data-panel-eyebrow="{escape(_title_from_identifier(str(layer_report.layer_name)))}" data-panel-title="{escape(sublayer_name)}" data-panel-duration="{escape(_format_duration(sublayer_report.total_duration_ms))}" hidden>
  {pane_content}
</section>"""


def _render_panel_header(eyebrow: str, title: str, duration_ms: float) -> str:
    return f"""<header class="layer-panel-header">
  <div>
    <div class="execution-eyebrow" data-layer-panel-eyebrow>{escape(eyebrow)}</div>
    <h1 class="layer-panel-title" data-layer-panel-title>{escape(title)}</h1>
  </div>
  <div class="execution-time-pill" data-layer-panel-duration>{escape(_format_duration(duration_ms))}</div>
</header>"""


def _render_info_card(label: str, value: str) -> str:
    return f"""<div class="layer-info-card">
  <div class="layer-info-label">{escape(label)}</div>
  <div class="layer-info-value" title="{escape(value)}">{escape(value)}</div>
</div>"""


def _render_description_card(label: str, title: str, value: str) -> str:
    return f"""<section class="layer-description-card">
  <div class="layer-description-title">
    <span>{escape(label)}</span>
    {escape(title)}
  </div>
  <p>{escape(value)}</p>
</section>"""


def _title_from_identifier(value: Any) -> str:
    cleaned = str(value).replace("_", " ").replace("-", " ").strip()
    words = cleaned.split()
    if not words:
        return "Unknown"
    return " ".join(word[:1].upper() + word[1:] for word in words)


def _effective_sublayer_statuses(
    sublayer_reports: tuple[SubLayerReport, ...],
) -> tuple[ExtractionStatus | None, ...]:
    statuses: list[ExtractionStatus | None] = []
    failure_status: ExtractionStatus | None = None
    for sublayer_report in sublayer_reports:
        current_status = _visual_sublayer_status(sublayer_report)
        if failure_status is None and current_status not in (None, ExtractionStatus.SUCCESS):
            failure_status = current_status
        statuses.append(failure_status or current_status)
    return tuple(statuses)


def _visual_sublayer_status(
    sublayer_report: SubLayerReport,
) -> ExtractionStatus | None:
    if _contains_technical_failure_result(getattr(sublayer_report, "results", None)):
        return ExtractionStatus.UNRECOVERABLE_FAILURE
    return sublayer_report.extraction_status


def _contains_technical_failure_result(value: Any, depth: int = 0) -> bool:
    if value is None or depth > 5:
        return False
    if isinstance(value, dict):
        if _is_technical_failure_value(value.get("decision")):
            return True
        if _is_technical_failure_value(value.get("status")):
            return True
        return any(
            _contains_technical_failure_result(item, depth + 1)
            for item in value.values()
        )
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(
            _contains_technical_failure_result(item, depth + 1)
            for item in value
        )
    if _is_technical_failure_value(getattr(value, "decision", None)):
        return True
    if _is_technical_failure_value(getattr(value, "status", None)):
        return True
    for attribute_name in (
        "responses",
        "model_results",
        "accuracy_check_results",
        "records",
        "rows",
    ):
        if hasattr(value, attribute_name) and _contains_technical_failure_result(
            getattr(value, attribute_name),
            depth + 1,
        ):
            return True
    return False


def _is_technical_failure_value(value: Any) -> bool:
    return str(value or "").casefold() == "technical_failure"


def _sublayer_status_class(extraction_status: ExtractionStatus | None) -> str:
    if extraction_status == ExtractionStatus.SUCCESS:
        return "is-sublayer-success"
    if extraction_status == ExtractionStatus.RECOVERABLE_FAILURE:
        return "is-sublayer-recoverable"
    if extraction_status == ExtractionStatus.UNRECOVERABLE_FAILURE:
        return "is-sublayer-unrecoverable"
    return "is-sublayer-neutral"


def _format_duration(duration_ms: float) -> str:
    if duration_ms <= 0:
        return "<1ms"
    if duration_ms < 1:
        return "<1ms"
    if duration_ms < 1000:
        return f"{round(duration_ms)}ms"
    duration_seconds = duration_ms / 1000
    return f"{duration_seconds:.2f}".rstrip("0").rstrip(".") + "s"
