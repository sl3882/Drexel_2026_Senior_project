from __future__ import annotations

from html import escape

from extractor.runtime.config import get_required_profile_fields
from extractor.layers.sub_layers.core_extraction.extract_candidates import (
    FIELD_OUTPUT,
)
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedExtractionRecord,
    ResolvedExtractionResult,
)
from extractor.reports.visual.report_app.extraction_adapters import (
    format_resolved_values,
    resolved_field_signals,
    resolved_field_source,
    resolved_field_values,
)
from extractor.reports.visual.report_app.formatting import (
    field_display_name,
    format_score,
    humanize_signal,
    truncate,
)
from extractor.reports.visual.report_app.popup_panel import (
    render_popup_panel,
)


def build_resolve_fields_sublayer_report(results: ResolvedExtractionResult) -> str:
    if not isinstance(results, ResolvedExtractionResult):
        return _render_empty_state("Resolve Fields result is unavailable.")
    if not results.records:
        return _render_empty_state("No resolved records were produced.")

    record = results.records[0]
    return f"""{_render_styles()}
<div class="resolve-fields-visual">
  <div class="ui-table-wrap resolve-fields-table-wrap">
    <table class="ui-table resolve-fields-table">
      <thead>
        <tr>
          <th>Field</th>
          <th>Selected Candidate</th>
          <th>Signals</th>
        </tr>
      </thead>
      <tbody>
        {_render_rows(record)}
      </tbody>
    </table>
  </div>
  {_render_popups(record)}
</div>"""


def _render_rows(record: ResolvedExtractionRecord) -> str:
    return "\n".join(
        _render_row(field_name, getattr(record, field_name))
        for field_name in FIELD_OUTPUT
    )


def _render_row(field_name: str, resolved_field: Any) -> str:
    values = _field_values(resolved_field)
    row_class = (
        " class=\"is-required-missing\""
        if _is_required_for_acceptance(field_name) and not values
        else ""
    )
    selected_candidate = _render_selected_candidate(field_name, resolved_field, values)
    signals = _render_signal_labels(_field_signals(resolved_field))
    return f"""<tr{row_class}>
  <td class="resolve-field-name">{escape(field_display_name(field_name))}</td>
  <td>{selected_candidate}</td>
  <td>{signals}</td>
</tr>"""


def _render_selected_candidate(
    field_name: str,
    resolved_field: Any,
    values: list[str],
) -> str:
    if not values:
        return '<span class="ui-tag ui-tag-danger">No candidate</span>'
    text = format_resolved_values(values)
    popup_id = _resolved_popup_id(field_name)
    return f"""<button class="resolve-selected-candidate" type="button" data-popup-open="{escape(popup_id)}" title="{escape(text)}">
  {escape(truncate(text, 92))}
</button>"""


def _render_popups(record: ResolvedExtractionRecord) -> str:
    return "\n".join(
        _render_resolved_popup(field_name, getattr(record, field_name))
        for field_name in FIELD_OUTPUT
        if _field_values(getattr(record, field_name))
    )


def _render_resolved_popup(field_name: str, resolved_field: Any) -> str:
    values = _field_values(resolved_field)
    score = format_score(getattr(resolved_field, "score", 0.0))
    body_html = f"""<section class="resolved-popup-detail">
  <header class="resolved-popup-heading">
    <h3>Resolved Field Detail</h3>
    <span class="candidate-score-pill is-popup-score">
      <span class="candidate-score-label">Score:</span>
      <span class="candidate-score-value">{escape(score)}</span>
    </span>
  </header>
  {_render_signal_labels(_field_signals(resolved_field), large=True)}
  {_render_flag_labels(resolved_field)}
  {_render_popup_data_rows(field_name, resolved_field, values)}
</section>"""
    return render_popup_panel(
        panel_id=_resolved_popup_id(field_name),
        eyebrow="Resolved Candidate",
        title=truncate(format_resolved_values(values), 70),
        body_html=body_html,
    )


def _render_popup_data_rows(
    field_name: str,
    resolved_field: Any,
    values: list[str],
) -> str:
    rows = [
        ("Field", field_display_name(field_name)),
        ("Text", format_resolved_values(values)),
        ("Source", resolved_field_source(resolved_field)),
        ("Source Kind", getattr(resolved_field, "source_kind", "")),
        ("Block ID", getattr(resolved_field, "block_id", "")),
        ("Table ID", getattr(resolved_field, "table_id", "")),
        ("Order", "" if getattr(resolved_field, "order", None) is None else str(getattr(resolved_field, "order"))),
    ]
    rendered_rows = []
    for label, value in rows:
        normalized_value = "" if value is None else str(value)
        if normalized_value.strip():
            rendered_rows.append(_render_popup_data_row(label, normalized_value))
    return "\n".join(rendered_rows)


def _render_popup_data_row(label: str, value: str) -> str:
    value_class = "resolved-popup-main-text" if label == "Text" else ""
    return f"""<div class="resolved-popup-data-row">
  <div class="resolved-popup-data-label">{escape(label)}</div>
  <div class="resolved-popup-data-value {value_class}">{escape(value)}</div>
</div>"""


def _render_signal_labels(signals: list[str], *, large: bool = False) -> str:
    if not signals:
        return '<span class="resolve-empty-value">none</span>'
    visible = signals if large else signals[:4]
    labels = "".join(
        f'<span class="resolve-signal-label">{escape(humanize_signal(signal))}</span>'
        for signal in visible
    )
    hidden_count = max(0, len(signals) - len(visible))
    if hidden_count:
        labels += f'<span class="resolve-more-label">+{hidden_count} more...</span>'
    wrapper_class = "resolve-signal-list is-large" if large else "resolve-signal-list"
    return f'<div class="{wrapper_class}">{labels}</div>'


def _render_flag_labels(resolved_field: Any) -> str:
    flags = list(getattr(resolved_field, "flags", []) or [])
    if not flags:
        return '<div class="resolve-popup-flags"><span class="resolve-empty-value">No flags</span></div>'
    labels = "".join(
        f'<span class="resolve-flag-label">{escape(flag.label)}</span>'
        for flag in flags
    )
    return f'<div class="resolve-popup-flags">{labels}</div>'


def _field_values(resolved_field: Any) -> list[str]:
    return resolved_field_values(resolved_field)


def _field_signals(resolved_field: Any) -> list[str]:
    return resolved_field_signals(resolved_field)


def _is_required_for_acceptance(field_name: str) -> bool:
    return field_name in set(get_required_profile_fields())


def _resolved_popup_id(field_name: str) -> str:
    return f"resolved-field-popup-{field_name}"


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Resolve Fields</div>
  <div class="layer-placeholder-title">No Resolved Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.resolve-fields-visual {
  display: grid;
  gap: 16px;
}

.resolve-fields-table-wrap {
  box-shadow: 0 16px 38px rgba(30, 52, 63, 0.06);
}

.resolve-fields-table th:nth-child(1) {
  width: 190px;
}

.resolve-fields-table th:nth-child(2) {
  width: 42%;
}

.resolve-fields-table tbody tr {
  transition: background 140ms ease;
}

.resolve-fields-table tbody tr:hover {
  background: #f3f5f6;
}

.resolve-fields-table tbody tr.is-required-missing {
  background: #ffe0dc;
  box-shadow: inset 4px 0 0 #c73434;
}

.resolve-fields-table tbody tr.is-required-missing:hover {
  background: #ffd3ce;
}

.resolve-field-name {
  color: #06161b;
  font-weight: 600;
}

.resolve-selected-candidate {
  max-width: 100%;
  display: inline-flex;
  align-items: center;
  min-height: 34px;
  padding: 7px 11px;
  border: 1px solid #c8d1d5;
  border-radius: 10px;
  background: #f6f8f9;
  color: #07171d;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 140ms ease, border-color 140ms ease, box-shadow 140ms ease;
}

.resolve-selected-candidate:hover {
  background: #e7ecef;
  border-color: #98aeb9;
  box-shadow: 0 8px 20px rgba(30, 52, 63, 0.11);
}

.resolve-selected-candidate:active {
  background: #dbe3e7;
  border-color: #16394b;
}

.resolve-signal-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.resolve-signal-list.is-large {
  margin: 4px 0 8px;
}

.resolve-signal-label,
.resolve-more-label,
.resolve-flag-label {
  border: 1px solid #c4d9e3;
  border-radius: 999px;
  background: #fbfefd;
  padding: 5px 9px;
  color: #16313d;
  font-size: 11px;
}

.resolve-more-label,
.resolve-empty-value {
  color: rgba(17, 17, 17, 0.58);
}

.resolve-flag-label {
  border-color: #e4c47d;
  background: #fff4d5;
  color: #6d4b0c;
}

.resolved-popup-detail {
  display: grid;
  gap: 14px;
}

.resolved-popup-heading {
  display: flex;
  gap: 18px;
  align-items: center;
  justify-content: space-between;
}

.resolved-popup-heading h3 {
  margin: 0;
  color: #050708;
  font-size: 24px;
  letter-spacing: 0;
}

.resolve-popup-flags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.candidate-score-pill {
  border: 1px solid #c8d1d5;
  border-radius: 999px;
  background: #eef1f2;
  padding: 5px 11px;
  color: #10252e;
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0;
  white-space: nowrap;
}

.candidate-score-label {
  color: #7a878d;
}

.candidate-score-value {
  color: #07171d;
  font-size: 13px;
  font-weight: 800;
}

.is-popup-score {
  min-height: 46px;
  padding: 8px 16px;
  align-items: center;
  gap: 8px;
}

.is-popup-score .candidate-score-label {
  font-size: 12px;
}

.is-popup-score .candidate-score-value {
  font-size: 18px;
}

.resolved-popup-data-row {
  display: grid;
  grid-template-columns: minmax(140px, 220px) minmax(0, 1fr);
  gap: 24px;
  padding: 13px 0;
  border-top: 1px solid #e3d6c4;
}

.resolved-popup-data-label {
  color: #050708;
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.resolved-popup-data-value {
  min-width: 0;
  color: #15191c;
  font-size: 15px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.resolved-popup-main-text {
  font-size: 16px;
}
</style>"""

