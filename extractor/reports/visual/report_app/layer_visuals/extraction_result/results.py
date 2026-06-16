from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.extraction_result.results import (
    ExtractionResultFieldRow,
    ExtractionResultLayerResult,
)
from extractor.reports.visual.report_app.formatting import field_display_name, truncate


def build_results_sublayer_report(results: ExtractionResultLayerResult) -> str:
    if not isinstance(results, ExtractionResultLayerResult):
        return _render_empty_state("Extraction Result data is unavailable.")

    return f"""{_render_styles()}
<div class="extraction-result-visual">
  {_render_extraction_result_row(results.successful_extraction)}
  {_render_general_flags(results.general_flags)}
  <div class="ui-table-wrap extraction-result-table-wrap">
    <table class="ui-table extraction-result-table">
      <thead>
        <tr>
          <th>Field</th>
          <th>Values</th>
          <th>Flags</th>
        </tr>
      </thead>
      <tbody>
        {_render_rows(results.result_rows)}
      </tbody>
    </table>
  </div>
</div>"""


def _render_extraction_result_row(successful: bool) -> str:
    tag_class = "is-successful" if successful else "is-manual-review"
    label = "SUCCESSFUL EXTRACTION" if successful else "MANUAL REVIEW"
    return f"""<div class="extraction-result-status-row">
  <div class="extraction-result-status-label">Extraction Result</div>
  <div><span class="extraction-result-status-value {tag_class}">{label}</span></div>
</div>"""


def _render_general_flags(flags: list[Any]) -> str:
    return f"""<div class="extraction-result-general-flags">
  <div class="extraction-result-general-label">General Flags</div>
  <div>{_render_flags(flags)}</div>
</div>"""


def _render_rows(rows: list[ExtractionResultFieldRow]) -> str:
    if not rows:
        return """<tr>
  <td colspan="3"><span class="extraction-result-empty">No final field rows available.</span></td>
</tr>"""
    return "\n".join(_render_row(row) for row in rows)


def _render_row(row: ExtractionResultFieldRow) -> str:
    has_manual_review_flag = any(
        _flag_type_value(flag) == "manual_review" for flag in row.flags
    )
    row_class = ' class="is-manual-review"' if has_manual_review_flag else ""
    return f"""<tr{row_class}>
  <td class="extraction-result-field-name">{escape(field_display_name(row.field))}</td>
  <td>{_render_values(row.values)}</td>
  <td>{_render_flags(row.flags)}</td>
</tr>"""


def _render_values(values: list[str]) -> str:
    if not values:
        return '<span class="ui-tag ui-tag-danger">Missing</span>'
    labels = "".join(
        f'<span class="extraction-result-value-tag" title="{escape(value)}">'
        f"{escape(truncate(value, 90))}</span>"
        for value in values
    )
    return f'<div class="extraction-result-value-list">{labels}</div>'


def _render_flags(flags: list[Any]) -> str:
    labels = [
        f'<span class="ui-tag {escape(_flag_tag_class(flag))}">{escape(str(getattr(flag, "label", "Flag")))}</span>'
        for flag in flags
    ]
    if not labels:
        return '<span class="extraction-result-none">none</span>'
    return f'<div class="ui-tag-row">{"".join(labels)}</div>'


def _flag_tag_class(flag: Any) -> str:
    value = _flag_type_value(flag)
    if value == "manual_review":
        return "ui-tag-danger"
    if value == "warning":
        return "ui-tag-warning"
    if value == "info":
        return "ui-tag-info"
    return "ui-tag-neutral"


def _flag_type_value(flag: Any) -> str:
    flag_type = getattr(flag, "type", "")
    return str(getattr(flag_type, "value", flag_type))


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Results</div>
  <div class="layer-placeholder-title">No Result Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.extraction-result-visual {
  display: grid;
  gap: 18px;
}

.extraction-result-status-row,
.extraction-result-general-flags {
  display: grid;
  grid-template-columns: minmax(180px, 240px) 1fr;
  gap: 24px;
  align-items: center;
  padding: 16px 0;
  border-top: 1px solid #d9cdbb;
  border-bottom: 1px solid #d9cdbb;
}

.extraction-result-general-flags {
  border-top: 0;
}

.extraction-result-status-label,
.extraction-result-general-label {
  color: #111;
  font-size: 12px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.extraction-result-status-value {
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

.extraction-result-status-value.is-successful {
  background: #0f6b46;
  border-color: #0b5537;
}

.extraction-result-status-value.is-manual-review {
  background: #9a2525;
  border-color: #7f1e1e;
}

.extraction-result-table-wrap {
  box-shadow: 0 16px 38px rgba(30, 52, 63, 0.06);
}

.extraction-result-table th:nth-child(1) {
  width: 210px;
}

.extraction-result-table th:nth-child(3) {
  width: 280px;
}

.extraction-result-table tbody tr {
  transition: background 140ms ease;
}

.extraction-result-table tbody tr:hover {
  background: #f3f5f6;
}

.extraction-result-table tbody tr.is-manual-review {
  background: #ffe0dc;
  box-shadow: inset 4px 0 0 #c73434;
}

.extraction-result-field-name {
  color: #06161b;
  font-weight: 600;
}

.extraction-result-value-list {
  display: grid;
  gap: 7px;
}

.extraction-result-value-tag {
  display: inline-flex;
  width: fit-content;
  max-width: 100%;
  padding: 5px 9px;
  border: 1px solid #cbd8dc;
  border-radius: 999px;
  color: #10212a;
  background: #f3f7f8;
  font-size: 12px;
  line-height: 1.3;
}

.extraction-result-none,
.extraction-result-empty {
  color: rgba(17, 17, 17, 0.58);
}
</style>"""
