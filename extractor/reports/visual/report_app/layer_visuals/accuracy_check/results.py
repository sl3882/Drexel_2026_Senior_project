from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckDecision,
    AccuracyCheckResult,
)
from extractor.layers.sub_layers.accuracy_check.results import (
    AccuracyCheckLayerResult,
)
from extractor.reports.visual.report_app.formatting import field_display_name


def build_result_sublayer_report(results: AccuracyCheckLayerResult) -> str:
    if not isinstance(results, AccuracyCheckLayerResult):
        return _render_empty_state("Accuracy Check result data is unavailable.")

    return f"""{_render_styles()}
<div class="accuracy-result-visual">
  {_render_verification_result_row(results.verified)}
  <div class="ui-table-wrap accuracy-result-table-wrap">
    <table class="ui-table accuracy-result-table">
      <thead>
        <tr>
          <th>Field</th>
          <th>Verification</th>
        </tr>
      </thead>
      <tbody>
        {_render_rows(results.accuracy_check_results)}
      </tbody>
    </table>
  </div>
</div>"""


def _render_verification_result_row(verified: bool) -> str:
    tag_class = "is-verified" if verified else "is-not-verified"
    label = "VERIFIED" if verified else "NOT VERIFIED"
    return f"""<div class="accuracy-result-search-row">
  <div class="accuracy-result-search-label">Check Result</div>
  <div><span class="accuracy-result-search-value {tag_class}">{label}</span></div>
</div>"""


def _render_rows(rows: list[AccuracyCheckResult]) -> str:
    if not rows:
        return """<tr>
  <td colspan="2"><span class="accuracy-result-empty">No fields required Accuracy Check.</span></td>
</tr>"""
    return "\n".join(_render_row(row) for row in rows)


def _render_row(row: AccuracyCheckResult) -> str:
    return f"""<tr>
  <td class="accuracy-result-field-name">{escape(field_display_name(str(row.field_name)))}</td>
  <td>{_render_verification(row)}</td>
</tr>"""


def _render_verification(row: AccuracyCheckResult) -> str:
    if row.decision == AccuracyCheckDecision.VALID:
        return '<span class="ui-tag ui-tag-success">Valid</span>'
    if row.decision == AccuracyCheckDecision.INVALID:
        return '<span class="ui-tag ui-tag-danger">Not Valid</span>'
    if row.decision == AccuracyCheckDecision.TECHNICAL_FAILURE:
        return '<span class="ui-tag ui-tag-danger">Not Completed</span>'
    return '<span class="ui-tag ui-tag-neutral">Skipped</span>'


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Results</div>
  <div class="layer-placeholder-title">No Result Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.accuracy-result-visual {
  display: grid;
  gap: 18px;
}

.accuracy-result-search-row {
  display: grid;
  grid-template-columns: minmax(180px, 240px) 1fr;
  gap: 24px;
  align-items: center;
  padding: 16px 0;
  border-top: 1px solid #d9cdbb;
  border-bottom: 1px solid #d9cdbb;
}

.accuracy-result-search-label {
  color: #6b7178;
  font-size: 11px;
  font-weight: 760;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.accuracy-result-search-value {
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

.accuracy-result-search-value.is-verified {
  background: #0f6b46;
  border-color: #0b5537;
}

.accuracy-result-search-value.is-not-verified {
  background: #9a2525;
  border-color: #7f1e1e;
}

.accuracy-result-table-wrap {
  box-shadow: 0 16px 38px rgba(30, 52, 63, 0.06);
}

.accuracy-result-table th:nth-child(1) {
  width: 220px;
}

.accuracy-result-table th:nth-child(2) {
  width: 150px;
}

.accuracy-result-table tbody tr {
  transition: background 140ms ease;
}

.accuracy-result-table tbody tr:hover {
  background: #f3f5f6;
}

.accuracy-result-field-name {
  color: #06161b;
  font-weight: 600;
}

.accuracy-result-none,
.accuracy-result-empty {
  color: rgba(17, 17, 17, 0.58);
}
</style>"""
