from __future__ import annotations

from html import escape

from extractor.runtime.config import get_field_definition_map
from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckResponseBundle,
    AccuracyCheckDecision,
    AccuracyCheckResult,
)
from extractor.reports.visual.report_app.components import render_alert
from extractor.reports.visual.report_app.formatting import field_display_name


def build_model_response_sublayer_report(results: AccuracyCheckResponseBundle) -> str:
    if not isinstance(results, AccuracyCheckResponseBundle):
        return _render_empty_state("Model Response data is unavailable.")

    response_groups = _group_responses_by_field(results.responses)
    responses = [
        response
        for field_responses in response_groups.values()
        for response in field_responses
    ]
    return f"""{_render_styles()}
<div class="accuracy-response-visual">
  <p class="accuracy-response-intro">Parsed model verification responses for each checked field.</p>
  {_render_technical_alerts(responses)}
  <div class="accuracy-response-fields">
    {_render_field_rows(response_groups)}
  </div>
</div>"""


def _render_field_rows(responses: dict[str, list[AccuracyCheckResult]]) -> str:
    active_rows: list[str] = []
    inactive_rows: list[str] = []
    for field_name in get_field_definition_map():
        field_responses = responses.get(field_name, [])
        if not field_responses:
            inactive_rows.append(_render_disabled_field_row(field_name))
            continue
        count = len(field_responses)
        for index, response in enumerate(field_responses, start=1):
            active_rows.append(_render_enabled_field_row(field_name, response, index, count))
    return "\n".join(active_rows + inactive_rows)


def _render_enabled_field_row(
    field_name: str,
    response: AccuracyCheckResult,
    index: int,
    count: int,
) -> str:
    return f"""<details class="accuracy-response-row is-enabled">
  <summary>
    <span class="accuracy-response-chevron" aria-hidden="true"></span>
    <span class="accuracy-response-field-name">{escape(_field_instance_label(field_name, index, count))}</span>
  </summary>
  <div class="accuracy-response-row-body">
    {_render_response_data(response)}
  </div>
</details>"""


def _render_disabled_field_row(field_name: str) -> str:
    return f"""<div class="accuracy-response-row is-disabled">
  <div class="accuracy-response-disabled-summary">
    <span class="accuracy-response-disabled-icon" aria-hidden="true"></span>
    <span class="accuracy-response-field-name">{escape(field_display_name(field_name))}</span>
  </div>
</div>"""


def _render_response_data(response: AccuracyCheckResult) -> str:
    return f"""<div class="accuracy-response-data">
  {_render_data_row("Verification", _render_verification(response))}
  {_render_value_results(response)}
  {_render_data_row("Reason", _render_reason(response))}
</div>"""


def _render_data_row(label: str, value_html: str) -> str:
    return f"""<div class="ui-data-row">
  <div class="ui-data-row-label">{escape(label)}</div>
  <div class="ui-data-row-value">{value_html}</div>
</div>"""


def _render_verification(response: AccuracyCheckResult) -> str:
    if response.decision == AccuracyCheckDecision.VALID:
        return '<span class="ui-tag ui-tag-success">Valid</span>'
    if response.decision == AccuracyCheckDecision.INVALID:
        return '<span class="ui-tag ui-tag-danger">Not Valid</span>'
    if response.decision == AccuracyCheckDecision.TECHNICAL_FAILURE:
        return '<span class="ui-tag ui-tag-danger">Not Completed</span>'
    return '<span class="ui-tag ui-tag-neutral">Skipped</span>'


def _render_reason(response: AccuracyCheckResult) -> str:
    if response.decision == AccuracyCheckDecision.TECHNICAL_FAILURE:
        return '<span class="accuracy-response-none">none</span>'
    if response.reason:
        return f'<span class="accuracy-response-reason">{escape(response.reason)}</span>'
    return '<span class="accuracy-response-none">none</span>'


def _render_value_results(response: AccuracyCheckResult) -> str:
    if not response.value_results:
        return ""
    items = "\n".join(
        f"""<div class="accuracy-response-value-result">
  <span class="accuracy-response-value-text">{escape(item.value)}</span>
  {_render_value_result_tag(item.decision)}
</div>"""
        for item in response.value_results
    )
    return _render_data_row("Values", f'<div class="accuracy-response-value-results">{items}</div>')


def _render_value_result_tag(decision: AccuracyCheckDecision) -> str:
    if decision == AccuracyCheckDecision.VALID:
        return '<span class="ui-tag ui-tag-success">Valid</span>'
    return '<span class="ui-tag ui-tag-danger">Not Valid</span>'


def _render_technical_alerts(responses: list[AccuracyCheckResult]) -> str:
    alerts: list[str] = []
    for response in responses:
        if response.decision != AccuracyCheckDecision.TECHNICAL_FAILURE:
            continue
        message = response.reason or "The configured model request did not complete."
        alerts.append(
            render_alert(
                "Technical Failure",
                f"{field_display_name(response.field_name)} model request failed. {message}",
            )
        )
    return "\n".join(alerts)


def _field_instance_label(field_name: str, index: int, count: int) -> str:
    label = field_display_name(field_name)
    return f"{label} {index}" if count > 1 else label


def _group_responses_by_field(
    responses: list[AccuracyCheckResult],
) -> dict[str, list[AccuracyCheckResult]]:
    grouped: dict[str, list[AccuracyCheckResult]] = {}
    for result in responses:
        if not isinstance(result, AccuracyCheckResult):
            continue
        grouped.setdefault(result.field_name, []).append(result)
    return grouped


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Model Response</div>
  <div class="layer-placeholder-title">No Response Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.accuracy-response-visual {
  display: grid;
  gap: 18px;
}

.accuracy-response-intro {
  margin: 0;
  color: #111;
  font-size: 15px;
}

.accuracy-response-fields {
  display: grid;
  gap: 12px;
}

.accuracy-response-row {
  border: 1px solid #c6d6df;
  border-radius: 8px;
  background: #f7fafb;
}

.accuracy-response-row summary,
.accuracy-response-disabled-summary {
  display: flex;
  gap: 12px;
  align-items: center;
  min-height: 58px;
  padding: 0 16px;
  list-style: none;
}

.accuracy-response-row summary {
  cursor: pointer;
  background: #e4e8eb;
  border-radius: 8px;
  transition: background 140ms ease;
}

.accuracy-response-row[open] summary {
  border-bottom-right-radius: 0;
  border-bottom-left-radius: 0;
  background: #d5d8da;
}

.accuracy-response-row summary:hover {
  background: #d9dee2;
}

.accuracy-response-row summary::-webkit-details-marker {
  display: none;
}

.accuracy-response-row.is-disabled {
  color: #8aa0ad;
  background: #eeecea;
  border-color: #d7d5d1;
}

.accuracy-response-disabled-summary {
  min-height: 56px;
}

.accuracy-response-field-name {
  color: #0b2d3a;
  font-size: 13px;
  font-weight: 780;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.accuracy-response-row.is-disabled .accuracy-response-field-name {
  color: #8aa0ad;
}

.accuracy-response-chevron,
.accuracy-response-disabled-icon {
  position: relative;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  border-radius: 999px;
  background: #d3dde3;
}

.accuracy-response-chevron::before {
  content: "";
  position: absolute;
  top: 7px;
  left: 8px;
  width: 6px;
  height: 6px;
  border-right: 2px solid #245066;
  border-bottom: 2px solid #245066;
  transform: rotate(45deg);
}

.accuracy-response-row[open] .accuracy-response-chevron::before {
  top: 8px;
  transform: rotate(225deg);
}

.accuracy-response-disabled-icon::before {
  content: "";
  position: absolute;
  inset: 4px;
  border: 2px solid #7892a0;
  border-radius: 999px;
}

.accuracy-response-disabled-icon::after {
  content: "";
  position: absolute;
  top: 4px;
  left: 10px;
  width: 2px;
  height: 14px;
  background: #7892a0;
  transform: rotate(45deg);
}

.accuracy-response-row-body {
  padding: 18px;
  background: #fffdf9;
  border-bottom-right-radius: 8px;
  border-bottom-left-radius: 8px;
}

.accuracy-response-data {
  border-top: 1px solid #e3d8c7;
}

.accuracy-response-reason {
  max-width: 76ch;
  color: #262b30;
  font-size: 14px;
  line-height: 1.45;
}

.accuracy-response-value-results {
  display: grid;
  gap: 8px;
}

.accuracy-response-value-result {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  max-width: 760px;
  padding: 8px 10px;
  border: 1px solid #d7e2e7;
  border-radius: 8px;
  background: #f8fbfc;
}

.accuracy-response-value-text {
  color: #06161b;
  font-size: 14px;
  font-weight: 620;
}

.accuracy-response-none {
  color: rgba(17, 17, 17, 0.6);
}
</style>"""

