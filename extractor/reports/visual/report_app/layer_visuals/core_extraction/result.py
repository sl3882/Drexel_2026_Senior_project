from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.core_extraction.result import (
    FieldStatusRow,
    ResultBundle,
)
from extractor.reports.visual.report_app.extraction_adapters import resolved_record_field_values
from extractor.reports.visual.report_app.formatting import field_display_name, format_score


def build_result_sublayer_report(results: ResultBundle) -> str:
    if not isinstance(results, ResultBundle):
        return _render_empty_state("Result data is unavailable.")

    records = results.successful_records + results.manual_review_records
    search_found = bool(results.successful_records) and not results.manual_review_records
    return f"""{_render_styles()}
<div class="core-result-visual">
  {_render_search_result_row(search_found)}
  <div class="ui-table-wrap core-result-table-wrap">
    <table class="ui-table core-result-table">
      <thead>
        <tr>
          <th>Field</th>
          <th>Requirement</th>
          <th>Found</th>
          <th>Score</th>
        </tr>
      </thead>
      <tbody>
        {_render_rows(records[0] if records else None)}
      </tbody>
    </table>
  </div>
</div>"""


def _render_search_result_row(search_found: bool) -> str:
    tag_class = "is-found" if search_found else "is-not-found"
    label = "FOUND" if search_found else "NOT FOUND"
    return f"""<div class="core-result-search-row">
  <div class="core-result-search-label">Search Result</div>
  <div><span class="core-result-search-value {tag_class}">{label}</span></div>
</div>"""


def _render_rows(record) -> str:
    field_status = list(getattr(record, "field_status", []) or [])
    if not field_status:
        return """<tr>
  <td colspan="4"><span class="core-result-empty">No field status rows available.</span></td>
</tr>"""
    return "\n".join(_render_row(row, record.resolved_record) for row in field_status)


def _render_row(row: FieldStatusRow, resolved_record: object | None) -> str:
    causes_failure = row.causes_failure
    warning_flagged = row.warning_flagged
    row_class = (
        " class=\"is-failure\""
        if causes_failure
        else (" class=\"is-warning\"" if warning_flagged else "")
    )
    return f"""<tr{row_class}>
  <td class="core-result-field-name">{escape(field_display_name(row.field))}</td>
  <td>{_render_requirement(row)}</td>
  <td>{_render_found(row, resolved_record)}</td>
  <td>{_render_score(row.score)}</td>
</tr>"""


def _render_requirement(row: FieldStatusRow) -> str:
    if row.required:
        return '<span class="ui-tag ui-tag-danger">Required</span>'
    return '<span class="ui-tag ui-tag-neutral">Optional</span>'


def _render_found(row: FieldStatusRow, resolved_record: object | None) -> str:
    if not row.found:
        return '<span class="ui-tag ui-tag-danger">Missing</span>'
    values = _field_values(resolved_record, row.field)
    if values:
        return '<div class="core-result-values">' + "".join(
            f'<span class="core-result-value">{escape(value)}</span>'
            for value in values
        ) + "</div>"
    if row.found:
        return '<span class="ui-tag ui-tag-success">Found</span>'
    return '<span class="ui-tag ui-tag-danger">Missing</span>'


def _field_values(resolved_record: object | None, field_name: str) -> list[str]:
    return resolved_record_field_values(resolved_record, field_name)


def _render_score(score: Any) -> str:
    return f'<span class="core-result-score-value">{escape(format_score(score))}</span>'


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Result</div>
  <div class="layer-placeholder-title">No Result Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.core-result-visual {
  display: grid;
  gap: 18px;
}

.core-result-search-row {
  display: grid;
  grid-template-columns: minmax(180px, 240px) 1fr;
  gap: 24px;
  align-items: center;
  padding: 16px 0;
  border-top: 1px solid #d9cdbb;
  border-bottom: 1px solid #d9cdbb;
}

.core-result-search-label {
  color: #111;
  font-size: 12px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.core-result-search-value {
  display: inline-flex;
  align-items: center;
  min-height: 34px;
  padding: 7px 14px;
  border: 1px solid transparent;
  border-radius: 999px;
  color: #fff;
  font-size: 18px;
  font-weight: 900;
  letter-spacing: 0.06em;
  line-height: 1;
}

.core-result-search-value.is-found {
  background: #0f6b46;
  border-color: #0b5537;
}

.core-result-search-value.is-not-found {
  background: #9a2525;
  border-color: #7f1e1e;
}

.core-result-table-wrap {
  box-shadow: 0 16px 38px rgba(30, 52, 63, 0.06);
}

.core-result-table th:nth-child(1) {
  width: 190px;
}

.core-result-table th:nth-child(2),
.core-result-table th:nth-child(4) {
  width: 130px;
}

.core-result-table th:nth-child(3) {
  width: auto;
}

.core-result-table tbody tr {
  transition: background 140ms ease;
}

.core-result-table tbody tr:hover {
  background: #f3f5f6;
}

.core-result-table tbody tr.is-failure {
  background: #ffe0dc;
  box-shadow: inset 4px 0 0 #c73434;
}

.core-result-table tbody tr.is-failure:hover {
  background: #ffd3ce;
}

.core-result-table tbody tr.is-warning {
  background: #fff4df;
  box-shadow: inset 4px 0 0 #d18b12;
}

.core-result-field-name {
  color: #06161b;
  font-weight: 600;
}

.core-result-score-value {
  color: #07171d;
  font-size: 14px;
  font-weight: 650;
}

.core-result-values {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.core-result-value {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  padding: 5px 9px;
  border: 1px solid #bdd6cf;
  border-radius: 999px;
  background: #e9f4f1;
  color: #0d4f3b;
  font-size: 12px;
  line-height: 1.2;
  overflow-wrap: anywhere;
}

.core-result-none,
.core-result-empty {
  color: rgba(17, 17, 17, 0.58);
}
</style>"""
