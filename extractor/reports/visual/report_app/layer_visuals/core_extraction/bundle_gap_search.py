from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.core_extraction.bundle_gap_search import (
    BundleGapRecord,
    BundleGapSearchResult,
)
from extractor.reports.visual.report_app.components import (
    render_collapsible_row,
    render_data_row,
    render_table,
    render_tag,
)
from extractor.reports.visual.report_app.formatting import humanize_label


def build_bundle_gap_search_sublayer_report(results: BundleGapSearchResult) -> str:
    if not isinstance(results, BundleGapSearchResult):
        return _render_empty_state("Bundle gap search data is unavailable.")
    active = [record for record in results.records if record.bundle_count]
    inactive = [record for record in results.records if not record.bundle_count]
    rows = [
        _render_record_row(record, open_by_default=index == 0)
        for index, record in enumerate([*active, *inactive])
    ]
    return f"""{_render_styles()}
<div class="bundle-gap-visual">
  <p class="bundle-gap-intro">Bundle values applied back to resolved security-specific fields.</p>
  {''.join(rows) if rows else _render_empty_message("No bundle gap records were produced.")}
</div>"""


def _render_record_row(record: BundleGapRecord, *, open_by_default: bool) -> str:
    body = f"""<div class="bundle-gap-record-body">
  {render_data_row("Bundle Count", escape(str(record.bundle_count)))}
  {render_data_row("Updated Fields", _render_updated_fields(record.updated_fields))}
  {_render_unresolved_table(record)}
</div>"""
    return render_collapsible_row(
        title=f"Exhibit {record.exhibit_no or 'Record'}",
        body_html=body,
        enabled=bool(record.bundle_count),
        open_by_default=open_by_default,
        row_class="is-active-bundle-row" if record.bundle_count else "is-inactive-bundle-row",
    )


def _render_updated_fields(fields: list[str]) -> str:
    if not fields:
        return '<span class="bundle-gap-empty">No updates needed</span>'
    return '<div class="bundle-gap-tags">' + "".join(
        render_tag(humanize_label(field), style="success") for field in fields
    ) + "</div>"


def _render_unresolved_table(record: BundleGapRecord) -> str:
    rows = [
        [
            f'<span class="bundle-gap-security">{escape(security)}</span>',
            '<div class="bundle-gap-tags">'
            + "".join(render_tag(humanize_label(field), style="warning") for field in fields)
            + "</div>",
        ]
        for security, fields in record.unresolved_bundle_fields.items()
    ]
    if not rows:
        return render_data_row(
            "Remaining Bundle Gaps",
            '<span class="ui-tag ui-tag-success">None</span>',
        )
    return f"""<section class="bundle-gap-table-section">
  <div class="bundle-gap-section-title">Remaining Bundle Gaps</div>
  {render_table(headers=["Security", "Missing Fields"], rows=rows, table_class="bundle-gap-table")}
</section>"""


def _render_empty_message(message: str) -> str:
    return f'<div class="bundle-gap-empty-card">{escape(message)}</div>'


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Bundle Gap Search</div>
  <div class="layer-placeholder-title">No Gap Search Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.bundle-gap-visual {
  display: grid;
  gap: 14px;
}

.bundle-gap-intro {
  margin: 0 0 4px;
  color: #26363c;
  font-size: 14px;
}

.bundle-gap-visual .ui-collapsible-row.is-active-bundle-row > summary {
  background: #e1e5e7;
}

.bundle-gap-record-body {
  display: grid;
  gap: 14px;
}

.bundle-gap-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.bundle-gap-empty {
  color: rgba(17, 17, 17, 0.58);
}

.bundle-gap-table-section {
  display: grid;
  gap: 8px;
}

.bundle-gap-section-title {
  color: #59676d;
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.bundle-gap-security {
  color: #07171d;
  font-weight: 650;
}

.bundle-gap-empty-card {
  border: 1px solid #d9e1e5;
  border-radius: 12px;
  background: #f7f8f8;
  color: rgba(17, 17, 17, 0.62);
  padding: 18px;
}
</style>"""
