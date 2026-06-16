from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.partial_search.results import (
    PartialSearchResult,
)
from extractor.layers.sub_layers.partial_search.model_response import (
    ModelResponseResult,
    PartialSearchDecision,
)
from extractor.reports.visual.report_app.formatting import field_display_name


def build_result_sublayer_report(results: PartialSearchResult) -> str:
    if not isinstance(results, PartialSearchResult):
        return _render_empty_state("Partial Search result data is unavailable.")

    search_found = results.core_extraction.successful_extraction
    return f"""{_render_styles()}
<div class="partial-result-visual">
  {_render_search_result_row(search_found)}
  <div class="ui-table-wrap partial-result-table-wrap">
    <table class="ui-table partial-result-table">
      <thead>
        <tr>
          <th>Field</th>
          <th>Found</th>
        </tr>
      </thead>
      <tbody>
        {_render_rows(results)}
      </tbody>
    </table>
  </div>
</div>"""


def _render_search_result_row(search_found: bool) -> str:
    tag_class = "is-found" if search_found else "is-not-found"
    label = "FOUND" if search_found else "NOT FOUND"
    return f"""<div class="partial-result-search-row">
  <div class="partial-result-search-label">Search Result</div>
  <div><span class="partial-result-search-value {tag_class}">{label}</span></div>
</div>"""


def _render_rows(results: PartialSearchResult) -> str:
    rows = list(results.model_results or [])
    if not rows:
        return """<tr>
  <td colspan="2"><span class="partial-result-empty">No fields were reviewed by Partial Search.</span></td>
</tr>"""
    return "\n".join(_render_row(row) for row in rows)


def _render_row(row: ModelResponseResult) -> str:
    found = (
        row.decision == PartialSearchDecision.DATA_EXISTS
        and bool(getattr(row, "values", None))
    )
    return f"""<tr>
  <td class="partial-result-field-name">{escape(field_display_name(str(row.field_name)))}</td>
  <td>{_render_found(row, found)}</td>
</tr>"""


def _render_found(row: ModelResponseResult, found: bool) -> str:
    if found:
        return '<span class="ui-tag ui-tag-success">Found</span>'
    if getattr(row, "decision", None) == PartialSearchDecision.TECHNICAL_FAILURE:
        return '<span class="ui-tag ui-tag-danger">Not Completed</span>'
    if getattr(row, "decision", None) == PartialSearchDecision.ABSENT:
        return '<span class="ui-tag ui-tag-neutral">Absent</span>'
    return '<span class="ui-tag ui-tag-danger">Missing</span>'


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Result</div>
  <div class="layer-placeholder-title">No Result Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.partial-result-visual {
  display: grid;
  gap: 18px;
}

.partial-result-search-row {
  display: grid;
  grid-template-columns: minmax(180px, 240px) 1fr;
  gap: 24px;
  align-items: center;
  padding: 16px 0;
  border-top: 1px solid #d9cdbb;
  border-bottom: 1px solid #d9cdbb;
}

.partial-result-search-label {
  color: #111;
  font-size: 12px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.partial-result-search-value {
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

.partial-result-search-value.is-found {
  background: #0f6b46;
  border-color: #0b5537;
}

.partial-result-search-value.is-not-found {
  background: #9a2525;
  border-color: #7f1e1e;
}

.partial-result-table-wrap {
  box-shadow: 0 16px 38px rgba(30, 52, 63, 0.06);
}

.partial-result-table th:nth-child(1) {
  width: 220px;
}

.partial-result-table th:nth-child(2) {
  width: 130px;
}

.partial-result-table tbody tr {
  transition: background 140ms ease;
}

.partial-result-table tbody tr:hover {
  background: #f3f5f6;
}

.partial-result-field-name {
  color: #06161b;
  font-weight: 600;
}

.partial-result-none,
.partial-result-empty {
  color: rgba(17, 17, 17, 0.58);
}
</style>"""
