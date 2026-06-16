from __future__ import annotations

from html import escape
import json

from extractor.layers.sub_layers.reference_mapping.governing_law_mapping import (
    GoverningLawMappingPrompt,
    GoverningLawMappingRecord,
    GoverningLawMappingResult,
)
from extractor.reports.visual.report_app.components import render_alert
from extractor.reports.visual.report_app.formatting import truncate


def build_governing_law_mapping_sublayer_report(
    results: GoverningLawMappingResult | None,
) -> str:
    if not isinstance(results, GoverningLawMappingResult):
        return _empty("Governing law mapping data is unavailable.")
    return _render_governing_law_mapping(results, include_details=True)


def build_governing_law_mapping_summary(
    results: GoverningLawMappingResult | None,
) -> str:
    if not isinstance(results, GoverningLawMappingResult):
        return _empty("Governing law mapping data is unavailable.")
    return _render_governing_law_mapping(results, include_details=False)


def _render_governing_law_mapping(
    results: GoverningLawMappingResult,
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
          <th>Classification</th>
          <th>Known Jurisdictions</th>
          <th>Codes</th>
          <th>Unknown Jurisdictions</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>{_rows(results)}</tbody>
    </table>
  </div>
</div>"""


def _prompt_building_row(records: list[GoverningLawMappingRecord]) -> str:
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


def _model_response_row(records: list[GoverningLawMappingRecord]) -> str:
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


def _render_prompt_record(index: int, record: GoverningLawMappingRecord) -> str:
    prompt = record.prompt
    if prompt is None:
        return _record_card(index, "Prompt", '<div class="ui-empty-state">No prompt generated.</div>')
    return _record_card(index, "Prompt", _render_prompt_messages(prompt))


def _render_response_record(index: int, record: GoverningLawMappingRecord) -> str:
    response = record.model_response
    if response is None:
        return _record_card(index, "Response", '<div class="ui-empty-state">No model response recorded.</div>')
    body = "\n".join(
        [
            _data_row("Status", _record_status_tag(record)),
            _data_row("Classification", _classification_tag(response.classification)),
            _data_row("Known Jurisdictions", _tag_list(record.known_jurisdictions, "ui-tag-info")),
            _data_row("Unknown Jurisdictions", _tag_list(record.unknown_jurisdictions, "ui-tag-warning")),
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


def _render_prompt_messages(prompt: GoverningLawMappingPrompt) -> str:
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


def _rows(results: GoverningLawMappingResult) -> str:
    if not results.records:
        return """<tr><td colspan="6"><span class="reference-muted">No governing law value available for jurisdiction mapping.</span></td></tr>"""
    return "\n".join(
        f"""<tr class="{'' if record.status == 'mapped' else 'has-unmapped-locations'}">
  <td>{escape(truncate(record.governing_law_text, 120) or 'Governing Law')}</td>
  <td>{_classification_tag(_classification_for(record))}</td>
  <td>{_tag_list(record.known_jurisdictions, 'ui-tag-info')}</td>
  <td>{_tag_list(record.jurisdiction_codes, 'ui-tag-neutral')}</td>
  <td>{_tag_list(record.unknown_jurisdictions, 'ui-tag-warning')}</td>
  <td>{_record_status_tag(record)}</td>
</tr>"""
        for record in results.records
    )


def _classification_for(record: GoverningLawMappingRecord) -> str:
    response = record.model_response
    return response.classification if response is not None else ""


def _status_row(label: str, status: str) -> str:
    tag_class = "is-found" if status in {"mapped", "not_applicable"} else "is-warning"
    text = _status_text(status).upper()
    return f"""<div class="reference-status-row">
  <div class="reference-status-label">{escape(label)}</div>
  <div><span class="reference-status-tag {tag_class}">{text}</span></div>
</div>"""


def _record_status_tag(record: GoverningLawMappingRecord) -> str:
    if record.status == "technical_failure":
        return '<span class="ui-tag ui-tag-danger">Not completed</span>'
    if record.status == "mapped":
        return '<span class="ui-tag ui-tag-success">Mapped</span>'
    if record.status == "unverified_mapping":
        return '<span class="ui-tag ui-tag-warning">Not model verified</span>'
    if record.status == "unmapped_jurisdictions_found":
        return '<span class="ui-tag ui-tag-warning">Unmapped jurisdictions found</span>'
    if record.status == "no_jurisdictions_found":
        return '<span class="ui-tag ui-tag-neutral">No jurisdictions found</span>'
    return '<span class="ui-tag ui-tag-neutral">Not applicable</span>'


def _classification_tag(classification: str) -> str:
    value = classification.replace("_", " ").strip() or "none"
    tag_class = "ui-tag-success" if classification in {"governing_law", "choice_of_law"} else "ui-tag-neutral"
    return f'<span class="ui-tag {tag_class}">{escape(value)}</span>'


def _result_status(results: GoverningLawMappingResult) -> str:
    statuses = [record.status for record in results.records]
    if not statuses:
        return "not_applicable"
    if "technical_failure" in statuses:
        return "not_completed"
    if "unverified_mapping" in statuses:
        return "unverified_mapping"
    if "unmapped_jurisdictions_found" in statuses:
        return "unmapped_jurisdictions_found"
    if all(status == "mapped" for status in statuses):
        return "mapped"
    return "no_jurisdictions_found"


def _status_text(status: str) -> str:
    if status == "mapped":
        return "Mapped"
    if status == "not_completed":
        return "Not completed"
    if status == "unverified_mapping":
        return "Not model verified"
    if status == "unmapped_jurisdictions_found":
        return "Unmapped jurisdictions found"
    if status == "not_applicable":
        return "Not applicable"
    return "No jurisdictions found"


def _tag_list(values: list[str], tag_class: str) -> str:
    if not values:
        return '<span class="reference-muted">none</span>'
    return '<div class="ui-tag-row">' + "".join(
        f'<span class="ui-tag {tag_class}">{escape(value)}</span>'
        for value in values
    ) + "</div>"


def _model_reason(record: GoverningLawMappingRecord) -> str:
    response = record.model_response
    if response is None or response.failed:
        return escape("none")
    return escape(response.reason or "none")


def _technical_alerts(records: list[GoverningLawMappingRecord]) -> str:
    alerts: list[str] = []
    for record in records:
        response = record.model_response
        if response is None or not response.failed:
            continue
        message = response.reason or "The configured model request did not complete."
        alerts.append(
            render_alert(
                "Technical Failure",
                f"Governing law mapping model request failed. {message}",
            )
        )
    return "\n".join(alerts)


def _data_row(label: str, value: str) -> str:
    return f"""<div class="reference-data-row">
  <div class="reference-data-label">{escape(label)}</div>
  <div class="reference-data-value">{value}</div>
</div>"""


def _empty(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Reference Mapping</div>
  <div class="layer-placeholder-title">No Governing Law Mapping Data</div>
  <p>{escape(message)}</p>
</div>"""


def _styles() -> str:
    from extractor.reports.visual.report_app.layer_visuals.reference_mapping.calendar_mapping import _styles as calendar_styles

    return calendar_styles()
