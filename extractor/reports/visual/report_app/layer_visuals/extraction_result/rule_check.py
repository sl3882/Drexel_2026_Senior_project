from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.extraction_result.rule_check import (
    RuleCheckResult,
    RuleCheckRow,
)
from extractor.reports.visual.report_app.formatting import field_display_name


def build_rule_check_sublayer_report(results: RuleCheckResult) -> str:
    if not isinstance(results, RuleCheckResult):
        return _render_empty_state("Rule Check data is unavailable.")
    rows = [row for row in results.rows if isinstance(row, RuleCheckRow)]
    return f"""{_render_styles()}
<div class="extraction-rule-visual">
  <div class="ui-table-wrap extraction-rule-table-wrap">
    <table class="ui-table extraction-rule-table">
      <thead>
        <tr>
          <th>Field</th>
          <th>Required For Acceptance</th>
          <th>Accuracy Check</th>
          <th>Model Review</th>
        </tr>
      </thead>
      <tbody>{_render_rows(rows)}</tbody>
    </table>
  </div>
</div>"""


def _render_rows(rows: list[RuleCheckRow]) -> str:
    if not rows:
        return """<tr>
  <td colspan="4"><span class="extraction-rule-empty">No rule checks were produced.</span></td>
</tr>"""
    return "\n".join(_render_row(row) for row in rows)


def _render_row(row: RuleCheckRow) -> str:
    return f"""<tr>
  <td class="extraction-rule-field-name">{escape(field_display_name(row.field))}</td>
  <td>{_required_tag(row.required_for_acceptance)}</td>
  <td>{_required_tag(row.accuracy_check_required)}</td>
  <td>{_reviewed_tag(row.model_reviewed)}</td>
</tr>"""


def _required_tag(required: bool) -> str:
    if required:
        return '<span class="ui-tag ui-tag-danger">Required</span>'
    return '<span class="ui-tag ui-tag-neutral">Not Required</span>'


def _reviewed_tag(reviewed: bool) -> str:
    if reviewed:
        return '<span class="ui-tag ui-tag-success">Done</span>'
    return '<span class="ui-tag ui-tag-neutral">None</span>'


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Rule Check</div>
  <div class="layer-placeholder-title">No Rule Check Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.extraction-rule-visual {
  display: grid;
  gap: 18px;
}

.extraction-rule-table-wrap {
  box-shadow: 0 16px 38px rgba(30, 52, 63, 0.06);
}

.extraction-rule-table th:nth-child(1) {
  width: 200px;
}

.extraction-rule-table tbody tr {
  transition: background 140ms ease;
}

.extraction-rule-table tbody tr:hover {
  background: #f3f5f6;
}

.extraction-rule-field-name {
  color: #06161b;
  font-weight: 600;
}

.extraction-rule-none,
.extraction-rule-empty {
  color: rgba(17, 17, 17, 0.58);
}
</style>"""
