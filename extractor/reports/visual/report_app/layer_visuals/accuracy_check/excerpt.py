from __future__ import annotations

from html import escape

from extractor.runtime.config import get_field_definition_map
from extractor.layers.sub_layers.accuracy_check.excerpt import (
    AccuracyCheckExcerptBundle,
    AccuracyCheckExcerptBlock,
    AccuracyCheckExcerptPart,
    AccuracyCheckExcerptResult,
)
from extractor.reports.visual.report_app.formatting import field_display_name


def build_excerpt_sublayer_report(results: AccuracyCheckExcerptBundle) -> str:
    if not isinstance(results, AccuracyCheckExcerptBundle):
        return _render_empty_state("Accuracy excerpt data is unavailable.")

    excerpts = _group_excerpts_by_field(results.excerpts)
    return f"""{_render_styles()}
<div class="accuracy-excerpt-visual">
  <p class="accuracy-excerpt-intro">Focused document excerpt prepared for model verification.</p>
  <div class="accuracy-excerpt-fields">
    {_render_field_rows(excerpts)}
  </div>
</div>"""


def _render_field_rows(excerpts: dict[str, list[AccuracyCheckExcerptResult]]) -> str:
    active_rows: list[str] = []
    inactive_rows: list[str] = []
    for field_name in get_field_definition_map():
        field_excerpts = excerpts.get(field_name, [])
        if not field_excerpts:
            inactive_rows.append(_render_disabled_field_row(field_name))
            continue
        count = len(field_excerpts)
        for index, excerpt in enumerate(field_excerpts, start=1):
            active_rows.append(_render_enabled_field_row(field_name, excerpt, index, count))
    return "\n".join(active_rows + inactive_rows)


def _render_enabled_field_row(
    field_name: str,
    excerpt: AccuracyCheckExcerptResult,
    index: int,
    count: int,
) -> str:
    return f"""<details class="accuracy-excerpt-row is-enabled">
  <summary>
    <span class="accuracy-excerpt-chevron" aria-hidden="true"></span>
    <span class="accuracy-excerpt-field-name">{escape(_field_instance_label(field_name, index, count))}</span>
  </summary>
  <div class="accuracy-excerpt-row-body">
    {_render_target_value(excerpt)}
    {_render_excerpt_share(excerpt)}
    {_render_document_preview(excerpt)}
  </div>
</details>"""


def _render_disabled_field_row(field_name: str) -> str:
    return f"""<div class="accuracy-excerpt-row is-disabled">
  <div class="accuracy-excerpt-disabled-summary">
    <span class="accuracy-excerpt-disabled-icon" aria-hidden="true"></span>
    <span class="accuracy-excerpt-field-name">{escape(field_display_name(field_name))}</span>
  </div>
</div>"""


def _render_target_value(excerpt: AccuracyCheckExcerptResult) -> str:
    values = list(getattr(excerpt, "selected_values", ()) or ())
    value_html = " ".join(
        f'<span class="accuracy-excerpt-selected-value">{escape(value)}</span>'
        for value in values
    ) or '<span class="accuracy-excerpt-selected-value">none</span>'
    return f"""<div class="ui-data-row">
  <div class="ui-data-row-label">Current Value</div>
  <div class="ui-data-row-value">
    {value_html}
  </div>
</div>"""


def _render_excerpt_share(excerpt: AccuracyCheckExcerptResult) -> str:
    share = _format_share(excerpt.excerpt_char_count, excerpt.document_char_count)
    char_text = (
        f"{_format_int(excerpt.excerpt_char_count)} excerpt chars / "
        f"{_format_int(excerpt.document_char_count)} document chars"
    )
    return f"""<div class="ui-data-row accuracy-excerpt-share-row">
  <div class="ui-data-row-label">Excerpt Share</div>
  <div class="ui-data-row-value">
    <span class="accuracy-excerpt-share-value">{escape(share)}</span>
    <span class="accuracy-excerpt-char-count">{escape(char_text)}</span>
  </div>
</div>"""


def _render_document_preview(excerpt: AccuracyCheckExcerptResult) -> str:
    if excerpt.skipped:
        return f"""<div class="accuracy-excerpt-empty">
  {escape(excerpt.skipped_reason or "No excerpt was created.")}
</div>"""
    return f"""<section class="accuracy-excerpt-document-shell">
  <div class="accuracy-excerpt-document-page">
    <div class="accuracy-excerpt-document-title">Build Excerpt</div>
    <div class="accuracy-excerpt-document-stack">
      {_render_document_parts(excerpt.document_parts)}
    </div>
  </div>
</section>"""


def _render_document_parts(parts: tuple[AccuracyCheckExcerptPart, ...]) -> str:
    if not parts:
        return '<div class="ui-empty-state">No excerpt blocks available.</div>'
    return "\n".join(_render_document_part(part) for part in parts)


def _render_document_part(part: AccuracyCheckExcerptPart) -> str:
    if part.block is not None:
        return _render_block_card(part.block)
    if part.skipped_block_count > 0:
        label = "block" if part.skipped_block_count == 1 else "blocks"
        return f"""<div class="accuracy-excerpt-gap">
  <div class="accuracy-excerpt-gap-dots">...</div>
  <div>Skipped {_format_int(part.skipped_block_count)} {label}</div>
</div>"""
    return ""


def _render_block_card(block: AccuracyCheckExcerptBlock) -> str:
    kind_class = _kind_class(block.block_type)
    kind = block.block_type.replace("_", " ") or "block"
    order_text = f"Block {block.order}" if block.order is not None else "Block"
    return f"""<article class="accuracy-excerpt-block-card kind-{escape(kind_class)}">
  <div class="accuracy-excerpt-block-meta">
    <span class="accuracy-excerpt-block-order">{escape(order_text)}</span>
    <span class="accuracy-excerpt-block-kind">{escape(kind.title())}</span>
  </div>
  <div class="accuracy-excerpt-block-text">{escape(block.text)}</div>
</article>"""


def _field_instance_label(field_name: str, index: int, count: int) -> str:
    label = field_display_name(field_name)
    return f"{label} {index}" if count > 1 else label


def _group_excerpts_by_field(
    excerpts: list[AccuracyCheckExcerptResult],
) -> dict[str, list[AccuracyCheckExcerptResult]]:
    grouped: dict[str, list[AccuracyCheckExcerptResult]] = {}
    for result in excerpts:
        if not isinstance(result, AccuracyCheckExcerptResult):
            continue
        grouped.setdefault(result.field_name, []).append(result)
    return grouped


def _format_share(excerpt_chars: int, document_chars: int) -> str:
    if document_chars <= 0:
        return "0%"
    return f"{(excerpt_chars / document_chars) * 100:.1f}%"


def _format_int(value: int | None) -> str:
    try:
        return f"{int(value or 0):,}"
    except (TypeError, ValueError):
        return "0"


def _kind_class(block_type: str) -> str:
    return str(block_type or "block").replace(" ", "_")


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Build Excerpt</div>
  <div class="layer-placeholder-title">No Excerpt Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.accuracy-excerpt-visual {
  display: grid;
  gap: 18px;
}

.accuracy-excerpt-intro {
  margin: 0;
  color: #111;
  font-size: 15px;
}

.accuracy-excerpt-fields {
  display: grid;
  gap: 12px;
}

.accuracy-excerpt-row {
  border: 1px solid #c6d6df;
  border-radius: 8px;
  background: #f7fafb;
}

.accuracy-excerpt-row summary,
.accuracy-excerpt-disabled-summary {
  display: flex;
  gap: 12px;
  align-items: center;
  min-height: 58px;
  padding: 0 16px;
  list-style: none;
}

.accuracy-excerpt-row summary {
  cursor: pointer;
  background: #e4e8eb;
  border-radius: 8px;
  transition: background 140ms ease;
}

.accuracy-excerpt-row[open] summary {
  border-bottom-right-radius: 0;
  border-bottom-left-radius: 0;
  background: #d5d8da;
}

.accuracy-excerpt-row summary:hover {
  background: #d9dee2;
}

.accuracy-excerpt-row summary::-webkit-details-marker {
  display: none;
}

.accuracy-excerpt-row.is-disabled {
  color: #8aa0ad;
  background: #eeecea;
  border-color: #d7d5d1;
}

.accuracy-excerpt-disabled-summary {
  min-height: 56px;
}

.accuracy-excerpt-field-name {
  color: #0b2d3a;
  font-size: 13px;
  font-weight: 780;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.accuracy-excerpt-row.is-disabled .accuracy-excerpt-field-name {
  color: #8aa0ad;
}

.accuracy-excerpt-chevron,
.accuracy-excerpt-disabled-icon {
  position: relative;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  border-radius: 999px;
  background: #d3dde3;
}

.accuracy-excerpt-chevron::before {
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

.accuracy-excerpt-row[open] .accuracy-excerpt-chevron::before {
  top: 8px;
  transform: rotate(225deg);
}

.accuracy-excerpt-disabled-icon::before {
  content: "";
  position: absolute;
  inset: 4px;
  border: 2px solid #7892a0;
  border-radius: 999px;
}

.accuracy-excerpt-disabled-icon::after {
  content: "";
  position: absolute;
  top: 4px;
  left: 10px;
  width: 2px;
  height: 14px;
  background: #7892a0;
  transform: rotate(45deg);
}

.accuracy-excerpt-row-body {
  display: grid;
  gap: 18px;
  padding: 18px;
  background: #fffdf9;
  border-bottom-right-radius: 8px;
  border-bottom-left-radius: 8px;
}

.accuracy-excerpt-selected-value {
  display: inline-flex;
  margin: 2px 6px 2px 0;
  max-width: 100%;
  padding: 5px 10px;
  border: 1px solid #bfd4e8;
  border-radius: 999px;
  background: #e8f3ff;
  color: #18384e;
  font-size: 13px;
}

.accuracy-excerpt-share-row {
  padding-top: 0;
}

.accuracy-excerpt-share-value {
  color: #102d35;
  font-size: 22px;
  font-weight: 820;
}

.accuracy-excerpt-char-count {
  color: rgba(17, 17, 17, 0.66);
  font-size: 13px;
}

.accuracy-excerpt-document-shell {
  display: flex;
  justify-content: center;
}

.accuracy-excerpt-document-page {
  position: relative;
  width: min(760px, 100%);
  max-height: min(620px, calc(100vh - 300px));
  padding: 28px 20px 22px;
  border: 1px solid #c9b287;
  border-radius: 16px;
  background: #efe6d3;
  box-shadow: 0 16px 34px rgba(78, 60, 27, 0.12);
  overflow-x: hidden;
  overflow-y: auto;
}

.accuracy-excerpt-document-page::before {
  content: "";
  position: absolute;
  top: 0;
  right: 0;
  z-index: 1;
  width: 30px;
  height: 30px;
  border-bottom: 1px solid #cfbd9d;
  border-left: 1px solid #cfbd9d;
  border-bottom-left-radius: 4px;
  background: linear-gradient(225deg, #fff7e8 0 49%, #d7c7aa 50%, #eadfc7 51% 100%);
  box-shadow: -4px 4px 10px rgba(78, 60, 27, 0.08);
  clip-path: polygon(100% 0, 100% 100%, 0 0);
}

.accuracy-excerpt-document-title {
  margin-bottom: 18px;
  color: #111;
  font-size: 15px;
  font-weight: 800;
  letter-spacing: 0.12em;
  text-align: center;
  text-transform: uppercase;
}

.accuracy-excerpt-document-stack {
  display: grid;
  gap: 18px;
}

.accuracy-excerpt-block-card {
  min-height: 84px;
  padding: 14px 16px;
  border: 1px solid #cfe0d9;
  border-radius: 14px;
  background: #edf8f2;
}

.accuracy-excerpt-block-card.kind-title_line {
  border-color: #c0d9ef;
  background: #e8f3fc;
}

.accuracy-excerpt-block-card.kind-heading {
  border-color: #d8c7ea;
  background: #f5effb;
}

.accuracy-excerpt-block-card.kind-table_ref {
  border-color: #e0c894;
  background: #fff5dc;
}

.accuracy-excerpt-block-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.accuracy-excerpt-block-order,
.accuracy-excerpt-block-kind {
  display: inline-flex;
  align-items: center;
  min-height: 22px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 1.2;
}

.accuracy-excerpt-block-order {
  color: #173342;
  background: #dfeaed;
  font-weight: 760;
}

.accuracy-excerpt-block-kind {
  color: #5b6170;
  background: #fff;
}

.accuracy-excerpt-block-text {
  color: #111;
  font-size: 14px;
  line-height: 1.55;
}

.accuracy-excerpt-gap {
  display: grid;
  gap: 6px;
  justify-items: center;
  color: #817566;
  font-size: 12px;
  font-weight: 780;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.accuracy-excerpt-gap-dots {
  color: #111;
  font-size: 20px;
  letter-spacing: 0.22em;
  line-height: 0.8;
  writing-mode: vertical-rl;
}

.accuracy-excerpt-empty {
  color: rgba(17, 17, 17, 0.58);
  font-size: 14px;
}
</style>"""

