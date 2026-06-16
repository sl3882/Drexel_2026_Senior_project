from __future__ import annotations

from html import escape

from extractor.runtime.config import get_field_definition_map
from extractor.layers.sub_layers.partial_search.model_response import (
    ModelResponseBundle,
    ModelResponseResult,
    PartialSearchDecision,
)
from extractor.reports.visual.report_app.components import render_alert
from extractor.reports.visual.report_app.formatting import field_display_name


def build_model_response_sublayer_report(results: ModelResponseBundle) -> str:
    if not isinstance(results, ModelResponseBundle):
        return _render_empty_state("Model Response data is unavailable.")

    responses = {
        result.field_name: result
        for result in results.responses
        if isinstance(result, ModelResponseResult)
    }
    return f"""{_render_styles()}
<div class="partial-response-visual">
  <p class="partial-response-intro">Parsed model responses for each reviewed field.</p>
  {_render_technical_alerts(list(responses.values()))}
  <div class="partial-response-fields">
    {_render_field_rows(responses)}
  </div>
</div>"""


def _render_field_rows(responses: dict[str, ModelResponseResult]) -> str:
    active_rows: list[str] = []
    inactive_rows: list[str] = []
    for field_name in get_field_definition_map():
        response = responses.get(field_name)
        if response is None:
            inactive_rows.append(_render_disabled_field_row(field_name))
            continue
        active_rows.append(_render_enabled_field_row(field_name, response))
    return "\n".join(active_rows + inactive_rows)


def _render_enabled_field_row(
    field_name: str,
    response: ModelResponseResult,
) -> str:
    return f"""<details class="partial-response-row is-enabled">
  <summary>
    <span class="partial-response-chevron" aria-hidden="true"></span>
    <span class="partial-response-field-name">{escape(field_display_name(field_name))}</span>
  </summary>
  <div class="partial-response-row-body">
    {_render_response_data(response)}
  </div>
</details>"""


def _render_disabled_field_row(field_name: str) -> str:
    return f"""<div class="partial-response-row is-disabled">
  <div class="partial-response-disabled-summary">
    <span class="partial-response-disabled-icon" aria-hidden="true"></span>
    <span class="partial-response-field-name">{escape(field_display_name(field_name))}</span>
  </div>
</div>"""


def _render_response_data(response: ModelResponseResult) -> str:
    return f"""<div class="partial-response-data">
  {_render_data_row("Existence", _render_existence(response))}
  {_render_data_row("Best Value", _render_best_value(response))}
  {_render_data_row("Model Reason", _render_reason(response))}
</div>"""


def _render_data_row(label: str, value_html: str) -> str:
    return f"""<div class="ui-data-row">
  <div class="ui-data-row-label">{escape(label)}</div>
  <div class="ui-data-row-value">{value_html}</div>
</div>"""


def _render_existence(response: ModelResponseResult) -> str:
    if response.decision == PartialSearchDecision.DATA_EXISTS:
        return '<span class="ui-tag ui-tag-success">Data Exist</span>'
    if response.decision == PartialSearchDecision.ABSENT:
        return '<span class="ui-tag ui-tag-neutral">Absent</span>'
    if response.decision == PartialSearchDecision.TECHNICAL_FAILURE:
        return '<span class="ui-tag ui-tag-danger">Not Completed</span>'
    return '<span class="ui-tag ui-tag-warning">Skipped</span>'


def _render_best_value(response: ModelResponseResult) -> str:
    if response.values:
        return " ".join(
            f'<span class="partial-response-best-value">{escape(value)}</span>'
            for value in response.values
        )
    return '<span class="partial-response-none">none</span>'


def _render_reason(response: ModelResponseResult) -> str:
    if response.decision == PartialSearchDecision.TECHNICAL_FAILURE:
        return '<span class="partial-response-none">none</span>'
    if response.reason:
        return f'<span class="partial-response-reason">{escape(response.reason)}</span>'
    return '<span class="partial-response-none">none</span>'


def _render_technical_alerts(responses: list[ModelResponseResult]) -> str:
    alerts: list[str] = []
    for response in responses:
        if response.decision != PartialSearchDecision.TECHNICAL_FAILURE:
            continue
        message = response.reason or "The configured model request did not complete."
        alerts.append(
            render_alert(
                "Technical Failure",
                f"{field_display_name(response.field_name)} model request failed. {message}",
            )
        )
    return "\n".join(alerts)


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Model Response</div>
  <div class="layer-placeholder-title">No Response Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.partial-response-visual {
  display: grid;
  gap: 18px;
}

.partial-response-intro {
  margin: 0;
  color: #111;
  font-size: 15px;
}

.partial-response-fields {
  display: grid;
  gap: 12px;
}

.partial-response-row {
  border: 1px solid #c6d6df;
  border-radius: 8px;
  background: #f7fafb;
}

.partial-response-row summary,
.partial-response-disabled-summary {
  display: flex;
  gap: 12px;
  align-items: center;
  min-height: 58px;
  padding: 0 16px;
  list-style: none;
}

.partial-response-row summary {
  cursor: pointer;
  background: #e4e8eb;
  border-radius: 8px;
  transition: background 140ms ease;
}

.partial-response-row[open] summary {
  border-bottom-right-radius: 0;
  border-bottom-left-radius: 0;
  background: #d5d8da;
}

.partial-response-row summary:hover {
  background: #d9dee2;
}

.partial-response-row summary::-webkit-details-marker {
  display: none;
}

.partial-response-row.is-disabled {
  color: #8aa0ad;
  background: #eeecea;
  border-color: #d7d5d1;
}

.partial-response-disabled-summary {
  min-height: 56px;
}

.partial-response-field-name {
  color: #0b2d3a;
  font-size: 13px;
  font-weight: 780;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.partial-response-row.is-disabled .partial-response-field-name {
  color: #8aa0ad;
}

.partial-response-chevron,
.partial-response-disabled-icon {
  position: relative;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  border-radius: 999px;
  background: #d3dde3;
}

.partial-response-chevron::before {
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

.partial-response-row[open] .partial-response-chevron::before {
  top: 8px;
  transform: rotate(225deg);
}

.partial-response-disabled-icon::before {
  content: "";
  position: absolute;
  inset: 4px;
  border: 2px solid #7892a0;
  border-radius: 999px;
}

.partial-response-disabled-icon::after {
  content: "";
  position: absolute;
  top: 4px;
  left: 10px;
  width: 2px;
  height: 14px;
  background: #7892a0;
  transform: rotate(45deg);
}

.partial-response-row-body {
  padding: 18px;
  background: #fffdf9;
  border-bottom-right-radius: 8px;
  border-bottom-left-radius: 8px;
}

.partial-response-data {
  border-top: 1px solid #e3d8c7;
}

.partial-response-best-value {
  display: inline-flex;
  margin: 2px 6px 2px 0;
  color: #06161b;
  font-size: 15px;
  font-weight: 650;
}

.partial-response-reason {
  max-width: 76ch;
  color: #262b30;
  font-size: 14px;
  line-height: 1.45;
}

.partial-response-none {
  color: rgba(17, 17, 17, 0.6);
}
</style>"""

