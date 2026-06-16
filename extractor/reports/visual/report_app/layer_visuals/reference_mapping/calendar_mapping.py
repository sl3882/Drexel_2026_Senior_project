from __future__ import annotations

from html import escape
import json

from extractor.layers.sub_layers.reference_mapping.calendar_mapping import (
    CalendarMappingPrompt,
    CalendarMappingRecord,
    CalendarMappingResult,
)
from extractor.reports.visual.report_app.components import render_alert
from extractor.reports.visual.report_app.formatting import truncate


def build_calendar_mapping_sublayer_report(results: CalendarMappingResult | None) -> str:
    if not isinstance(results, CalendarMappingResult):
        return _empty("Calendar mapping data is unavailable.")
    return _render_calendar_mapping(results, include_details=True)


def build_calendar_mapping_summary(results: CalendarMappingResult | None) -> str:
    if not isinstance(results, CalendarMappingResult):
        return _empty("Calendar mapping data is unavailable.")
    return _render_calendar_mapping(results, include_details=False)


def _render_calendar_mapping(
    results: CalendarMappingResult,
    *,
    include_details: bool,
) -> str:
    detail_grid = (
        f"""<div class="reference-mapping-detail-grid">
    {_prompt_building_row(results.records)}
    {_model_response_row(results.records)}
  </div>"""
        if include_details
        else ""
    )
    return f"""{_styles()}
<div class="reference-mapping-visual">
  {_technical_alerts(results.records)}
  {_status_row("Mapping Result", _result_status(results))}
  {detail_grid}
  <div class="ui-table-wrap">
    <table class="ui-table reference-mapping-table">
      <thead>
        <tr>
          <th>Reference</th>
          <th>Known Locations</th>
          <th>Calendar Codes</th>
          <th>Unknown Locations</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>{_rows(results)}</tbody>
    </table>
  </div>
</div>"""


def _prompt_building_row(records: list[CalendarMappingRecord]) -> str:
    body = "\n".join(_render_prompt_record(index + 1, record) for index, record in enumerate(records))
    if not body:
        body = '<div class="ui-empty-state">No prompt was generated.</div>'
    return f"""<details class="ui-collapsible-row reference-detail-row">
  <summary>
    <span class="ui-collapsible-chevron" aria-hidden="true"></span>
    <span>Prompt Building</span>
  </summary>
  <div class="ui-collapsible-body reference-detail-body">{body}</div>
</details>"""


def _model_response_row(records: list[CalendarMappingRecord]) -> str:
    body = "\n".join(_render_response_record(index + 1, record) for index, record in enumerate(records))
    if not body:
        body = '<div class="ui-empty-state">No model response was recorded.</div>'
    return f"""<details class="ui-collapsible-row reference-detail-row">
  <summary>
    <span class="ui-collapsible-chevron" aria-hidden="true"></span>
    <span>Model Response</span>
  </summary>
  <div class="ui-collapsible-body reference-detail-body">{body}</div>
</details>"""


def _render_prompt_record(index: int, record: CalendarMappingRecord) -> str:
    prompt = record.prompt
    if prompt is None:
        return _record_card(index, "Prompt", '<div class="ui-empty-state">No prompt generated.</div>')
    body = _render_prompt_messages(prompt)
    return _record_card(index, "Prompt", body)


def _render_response_record(index: int, record: CalendarMappingRecord) -> str:
    response = record.model_response
    if response is None:
        return _record_card(index, "Response", '<div class="ui-empty-state">No model response recorded.</div>')
    body = "\n".join(
        [
            _data_row("Status", _record_status_tag(record)),
            _data_row("Known Locations", _tag_list(record.mapped_locations, "ui-tag-info")),
            _data_row("Unknown Locations", _tag_list(record.unknown_locations, "ui-tag-warning")),
            _data_row("Model Reason", _model_reason(record)),
            _data_row("Model", escape(response.model or "none")),
        ]
    )
    return _record_card(index, "Response", body)


def _record_card(index: int, title: str, body: str) -> str:
    return f"""<article class="reference-record-card">
  <header class="reference-record-header">
    <span class="reference-record-number">{index}</span>
    <span>{escape(title)}</span>
  </header>
  <div class="reference-record-body">{body}</div>
</article>"""


def _render_prompt_messages(prompt: CalendarMappingPrompt) -> str:
    if not prompt.messages:
        return '<div class="ui-empty-state">No prompt messages generated.</div>'
    return "\n".join(
        _render_prompt_message(index + 1, message)
        for index, message in enumerate(prompt.messages)
    )


def _render_prompt_message(index: int, message: dict[str, str]) -> str:
    role = str(message.get("role", "message")).capitalize()
    content = str(message.get("content", ""))
    if role == "User":
        content = _format_user_message(content)
    return f"""<article class="reference-message-card">
  <div class="reference-message-header">
    <div class="reference-message-title">
      <span class="reference-message-number">{index}</span>
      <span>{escape(role)}</span>
    </div>
    <span class="reference-message-chars">Total Chars: {len(content):,}</span>
  </div>
  <pre class="reference-message-content">{escape(content)}</pre>
</article>"""


def _format_user_message(content: str) -> str:
    if not content.startswith("Input:"):
        return content
    input_text, separator, output_text = content.partition("\nOutput:")
    payload_text = input_text.removeprefix("Input:")
    try:
        payload = json.loads(payload_text)
        input_text = "Input:\n" + json.dumps(payload, indent=2, ensure_ascii=False)
    except json.JSONDecodeError:
        pass
    if separator:
        return f"{input_text}\nOutput:{output_text}"
    return input_text


def _rows(results: CalendarMappingResult) -> str:
    if not results.records:
        return """<tr><td colspan="5"><span class="reference-muted">No Business Day text available for calendar mapping.</span></td></tr>"""
    return "\n".join(
        f"""<tr class="{'' if record.mapped else 'has-unmapped-locations'}">
  <td>{escape(truncate(record.business_day_text, 120) or 'Business Day')}</td>
  <td>{_tag_list(record.mapped_locations, 'ui-tag-info')}</td>
  <td>{_tag_list(record.calendar_codes, 'ui-tag-neutral')}</td>
  <td>{_tag_list(record.unknown_locations, 'ui-tag-warning')}</td>
  <td>{_record_status_tag(record)}</td>
</tr>"""
        for record in results.records
    )


def _status_row(label: str, status: str) -> str:
    tag_class = "is-found" if status == "mapped" else "is-warning"
    text = _status_text(status).upper()
    return f"""<div class="reference-status-row">
  <div class="reference-status-label">{escape(label)}</div>
  <div><span class="reference-status-tag {tag_class}">{text}</span></div>
</div>"""


def _record_status_tag(record: CalendarMappingRecord) -> str:
    if record.status == "technical_failure":
        return '<span class="ui-tag ui-tag-danger">Not completed</span>'
    if record.status == "mapped":
        return '<span class="ui-tag ui-tag-success">Mapped</span>'
    if record.status == "unverified_mapping":
        return '<span class="ui-tag ui-tag-warning">Not model verified</span>'
    if record.status == "unmapped_locations_found":
        return '<span class="ui-tag ui-tag-warning">Unmapped locations found</span>'
    return '<span class="ui-tag ui-tag-neutral">No locations found</span>'


def _result_status(results: CalendarMappingResult) -> str:
    statuses = [record.status for record in results.records]
    if not statuses:
        return "no_locations_found"
    if "technical_failure" in statuses:
        return "not_completed"
    if "unverified_mapping" in statuses:
        return "unverified_mapping"
    if "unmapped_locations_found" in statuses:
        return "unmapped_locations_found"
    if all(status == "mapped" for status in statuses):
        return "mapped"
    return "no_locations_found"


def _status_text(status: str) -> str:
    if status == "mapped":
        return "Mapped"
    if status == "not_completed":
        return "Not completed"
    if status == "unverified_mapping":
        return "Not model verified"
    if status == "unmapped_locations_found":
        return "Unmapped locations found"
    return "No locations found"


def _boolean_tag(value: bool) -> str:
    tag_class = "ui-tag-danger" if value else "ui-tag-success"
    text = "Yes" if value else "No"
    return f'<span class="ui-tag {tag_class}">{text}</span>'


def _model_reason(record: CalendarMappingRecord) -> str:
    response = record.model_response
    if response is None or response.failed:
        return escape("none")
    return escape(response.reason or "none")


def _technical_alerts(records: list[CalendarMappingRecord]) -> str:
    alerts: list[str] = []
    for record in records:
        response = record.model_response
        if response is None or not response.failed:
            continue
        message = response.reason or "The configured model request did not complete."
        alerts.append(
            render_alert(
                "Technical Failure",
                f"Calendar mapping model request failed. {message}",
            )
        )
    return "\n".join(alerts)


def _tag_list(values: list[str], tag_class: str) -> str:
    if not values:
        return '<span class="reference-muted">none</span>'
    return '<div class="ui-tag-row">' + "".join(
        f'<span class="ui-tag {tag_class}">{escape(value)}</span>'
        for value in values
    ) + "</div>"


def _data_row(label: str, value: str) -> str:
    return f"""<div class="reference-data-row">
  <div class="reference-data-label">{escape(label)}</div>
  <div class="reference-data-value">{value}</div>
</div>"""


def _empty(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Reference Mapping</div>
  <div class="layer-placeholder-title">No Mapping Data</div>
  <p>{escape(message)}</p>
</div>"""


def _styles() -> str:
    return """<style>
.reference-mapping-visual {
  display: grid;
  gap: 18px;
}

.reference-status-row {
  display: grid;
  grid-template-columns: minmax(180px, 240px) 1fr;
  gap: 24px;
  align-items: center;
  padding: 16px 0;
  border-top: 1px solid #d9cdbb;
  border-bottom: 1px solid #d9cdbb;
}

.reference-status-label {
  color: #111;
  font-size: 12px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.reference-status-tag {
  display: inline-flex;
  align-items: center;
  min-height: 34px;
  padding: 7px 14px;
  border-radius: 999px;
  color: #fff;
  font-size: 18px;
  font-weight: 900;
  letter-spacing: 0.06em;
  line-height: 1;
}

.reference-status-tag.is-found {
  background: #0f6b46;
}

.reference-status-tag.is-not-found {
  background: #9a2525;
}

.reference-status-tag.is-warning {
  background: #a66b10;
}

.reference-mapping-detail-grid {
  display: grid;
  gap: 12px;
}

.reference-detail-row summary {
  background: #e4e8eb;
}

.reference-detail-body {
  display: grid;
  gap: 14px;
}

.reference-record-card {
  min-width: 0;
  max-width: 100%;
  padding: 14px;
  border: 1px solid #bdd0cf;
  border-radius: 10px;
  background: #fbfefd;
}

.reference-record-header,
.reference-message-header {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
  color: #111;
  font-size: 14px;
  font-weight: 760;
}

.reference-record-header {
  justify-content: flex-start;
}

.reference-record-number,
.reference-message-number {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 999px;
  background: #e6ecec;
  color: #111;
  font-size: 12px;
  font-weight: 760;
}

.reference-record-body {
  display: grid;
  gap: 12px;
  min-width: 0;
  max-width: 100%;
}

.reference-prompt-meta {
  display: grid;
  gap: 8px;
}

.reference-data-row {
  display: grid;
  grid-template-columns: minmax(160px, 220px) 1fr;
  gap: 20px;
  align-items: start;
  padding: 10px 0;
  border-top: 1px solid #e2d8ca;
}

.reference-data-label {
  color: rgba(17, 17, 17, 0.58);
  font-size: 11px;
  font-weight: 720;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.reference-data-value {
  color: #111;
  font-size: 14px;
  overflow-wrap: anywhere;
}

.reference-message-card {
  min-width: 0;
  max-width: 100%;
  padding: 14px;
  border: 1px solid #bdd0cf;
  border-radius: 10px;
  background: #fbfefd;
}

.reference-message-title {
  display: inline-flex;
  gap: 12px;
  align-items: center;
}

.reference-message-chars {
  display: inline-flex;
  align-items: center;
  min-height: 30px;
  padding: 5px 12px;
  border: 1px solid #c8d8d3;
  border-radius: 999px;
  background: #eff6f4;
  color: #111;
  font-size: 12px;
  font-weight: 760;
  white-space: nowrap;
}

.reference-message-content {
  width: 100%;
  max-width: 100%;
  max-height: 260px;
  margin: 0;
  padding: 14px;
  border: 1px solid #cfd8dc;
  border-radius: 6px;
  background: #f0f3f4;
  color: #111;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  font-size: 12px;
  line-height: 1.35;
  overflow-x: auto;
  overflow-y: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.reference-mapping-table tbody tr.has-unmapped-locations {
  background: #fff5df;
  box-shadow: inset 4px 0 0 #b7791f;
}

.reference-muted {
  color: rgba(17, 17, 17, 0.58);
}
</style>"""
