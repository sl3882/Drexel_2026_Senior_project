from __future__ import annotations

from html import escape

from extractor.runtime.config import get_field_definition_map
from extractor.layers.sub_layers.partial_search.excerpt import (
    BuildExcerptResult,
    ExcerptBlock,
    ExcerptPart,
    ExcerptResult,
)
from extractor.reports.visual.report_app.formatting import field_display_name


def build_excerpt_sublayer_report(results: BuildExcerptResult) -> str:
    if not isinstance(results, BuildExcerptResult):
        return _render_empty_state("Build Excerpt data is unavailable.")

    excerpts = {
        result.field_name: result
        for result in results.excerpts
        if isinstance(result, ExcerptResult)
    }
    return f"""{_render_styles()}
<div class="partial-excerpt-visual">
  <p class="partial-excerpt-intro">Focused document excerpt prepared for model review.</p>
  <div class="partial-excerpt-fields">
    {_render_field_rows(excerpts)}
  </div>
</div>"""


def _render_field_rows(excerpts: dict[str, ExcerptResult]) -> str:
    active_rows: list[str] = []
    inactive_rows: list[str] = []
    for field_name in get_field_definition_map():
        excerpt = excerpts.get(field_name)
        if excerpt is None:
            inactive_rows.append(_render_disabled_field_row(field_name))
            continue
        active_rows.append(_render_enabled_field_row(field_name, excerpt))
    return "\n".join(active_rows + inactive_rows)


def _render_enabled_field_row(field_name: str, excerpt: ExcerptResult) -> str:
    return f"""<details class="partial-excerpt-row is-enabled">
  <summary>
    <span class="partial-excerpt-chevron" aria-hidden="true"></span>
    <span class="partial-excerpt-field-name">{escape(field_display_name(field_name))}</span>
  </summary>
  <div class="partial-excerpt-row-body">
    {_render_excerpt_share(excerpt)}
    {_render_document_preview(excerpt)}
  </div>
</details>"""


def _render_disabled_field_row(field_name: str) -> str:
    return f"""<div class="partial-excerpt-row is-disabled">
  <div class="partial-excerpt-disabled-summary">
    <span class="partial-excerpt-disabled-icon" aria-hidden="true"></span>
    <span class="partial-excerpt-field-name">{escape(field_display_name(field_name))}</span>
  </div>
</div>"""


def _render_excerpt_share(excerpt: ExcerptResult) -> str:
    share = _format_share(excerpt.excerpt_char_count, excerpt.document_char_count)
    char_text = (
        f"{_format_int(excerpt.excerpt_char_count)} excerpt chars / "
        f"{_format_int(excerpt.document_char_count)} document chars"
    )
    return f"""<div class="ui-data-row partial-excerpt-share-row">
  <div class="ui-data-row-label">Excerpt Share</div>
  <div class="ui-data-row-value">
    <span class="partial-excerpt-share-value">{escape(share)}</span>
    <span class="partial-excerpt-char-count">{escape(char_text)}</span>
  </div>
</div>"""


def _render_document_preview(excerpt: ExcerptResult) -> str:
    if excerpt.skipped:
        return f"""<div class="partial-excerpt-empty">
  {escape(excerpt.skipped_reason or "No excerpt was created.")}
</div>"""
    return f"""<section class="partial-excerpt-document-shell">
  <div class="partial-excerpt-document-page">
    <div class="partial-excerpt-document-title">Build Excerpt</div>
    <div class="partial-excerpt-document-stack">
      {_render_document_parts(excerpt.document_parts)}
    </div>
  </div>
</section>"""


def _render_document_parts(parts: tuple[ExcerptPart, ...]) -> str:
    if not parts:
        return '<div class="ui-empty-state">No excerpt blocks available.</div>'
    return "\n".join(_render_document_part(part) for part in parts)


def _render_document_part(part: ExcerptPart) -> str:
    if part.block is not None:
        return _render_block_card(part.block)
    if part.skipped_block_count > 0:
        label = "block" if part.skipped_block_count == 1 else "blocks"
        return f"""<div class="partial-excerpt-gap">
  <div class="partial-excerpt-gap-dots">...</div>
  <div>Skipped {_format_int(part.skipped_block_count)} {label}</div>
</div>"""
    return ""


def _render_block_card(block: ExcerptBlock) -> str:
    kind_class = _kind_class(block.block_type)
    kind = block.block_type.replace("_", " ") or "block"
    order_text = f"Block {block.order}" if block.order is not None else "Block"
    return f"""<article class="partial-excerpt-block-card kind-{escape(kind_class)}">
  <div class="partial-excerpt-block-meta">
    <span class="partial-excerpt-block-order">{escape(order_text)}</span>
    <span class="partial-excerpt-block-kind">{escape(kind.title())}</span>
  </div>
  <div class="partial-excerpt-block-text">{escape(block.text)}</div>
</article>"""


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
.partial-excerpt-visual {
  display: grid;
  gap: 18px;
}

.partial-excerpt-intro {
  margin: 0;
  color: #111;
  font-size: 15px;
}

.partial-excerpt-fields {
  display: grid;
  gap: 12px;
}

.partial-excerpt-row {
  border: 1px solid #c6d6df;
  border-radius: 8px;
  background: #f7fafb;
}

.partial-excerpt-row summary,
.partial-excerpt-disabled-summary {
  display: flex;
  gap: 12px;
  align-items: center;
  min-height: 58px;
  padding: 0 16px;
  list-style: none;
}

.partial-excerpt-row summary {
  cursor: pointer;
  background: #e4e8eb;
  border-radius: 8px;
  transition: background 140ms ease;
}

.partial-excerpt-row[open] summary {
  border-bottom-right-radius: 0;
  border-bottom-left-radius: 0;
  background: #d5d8da;
}

.partial-excerpt-row summary:hover {
  background: #d9dee2;
}

.partial-excerpt-row summary::-webkit-details-marker {
  display: none;
}

.partial-excerpt-row.is-disabled {
  color: #8aa0ad;
  background: #eeecea;
  border-color: #d7d5d1;
}

.partial-excerpt-disabled-summary {
  min-height: 56px;
}

.partial-excerpt-field-name {
  color: #0b2d3a;
  font-size: 13px;
  font-weight: 780;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.partial-excerpt-row.is-disabled .partial-excerpt-field-name {
  color: #8aa0ad;
}

.partial-excerpt-chevron,
.partial-excerpt-disabled-icon {
  position: relative;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  border-radius: 999px;
  background: #d3dde3;
}

.partial-excerpt-chevron::before {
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

.partial-excerpt-row[open] .partial-excerpt-chevron::before {
  top: 8px;
  transform: rotate(225deg);
}

.partial-excerpt-disabled-icon::before {
  content: "";
  position: absolute;
  inset: 4px;
  border: 2px solid #7892a0;
  border-radius: 999px;
}

.partial-excerpt-disabled-icon::after {
  content: "";
  position: absolute;
  top: 4px;
  left: 10px;
  width: 2px;
  height: 14px;
  background: #7892a0;
  transform: rotate(45deg);
}

.partial-excerpt-row-body {
  display: grid;
  gap: 18px;
  padding: 18px;
  background: #fffdf9;
  border-bottom-right-radius: 8px;
  border-bottom-left-radius: 8px;
}

.partial-excerpt-share-row {
  padding-top: 0;
}

.partial-excerpt-share-value {
  color: #102d35;
  font-size: 22px;
  font-weight: 820;
}

.partial-excerpt-char-count {
  color: rgba(17, 17, 17, 0.66);
  font-size: 13px;
}

.partial-excerpt-document-shell {
  display: flex;
  justify-content: center;
}

.partial-excerpt-document-page {
  position: relative;
  width: min(760px, 100%);
  max-height: min(620px, calc(100vh - 280px));
  padding: 28px 20px 22px;
  border: 1px solid #c9b287;
  border-radius: 16px;
  background: #efe6d3;
  box-shadow: 0 16px 34px rgba(78, 60, 27, 0.12);
  overflow-x: hidden;
  overflow-y: auto;
}

.partial-excerpt-document-page::before {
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

.partial-excerpt-document-title {
  margin-bottom: 18px;
  color: #111;
  font-size: 15px;
  font-weight: 800;
  letter-spacing: 0.12em;
  text-align: center;
  text-transform: uppercase;
}

.partial-excerpt-document-stack {
  display: grid;
  gap: 18px;
}

.partial-excerpt-block-card {
  min-height: 84px;
  padding: 14px 16px;
  border: 1px solid #cfe0d9;
  border-radius: 14px;
  background: #edf8f2;
}

.partial-excerpt-block-card.kind-title_line {
  border-color: #c0d9ef;
  background: #e8f3fc;
}

.partial-excerpt-block-card.kind-heading {
  border-color: #d8c7ea;
  background: #f5effb;
}

.partial-excerpt-block-card.kind-table_ref {
  border-color: #e0c894;
  background: #fff5dc;
}

.partial-excerpt-block-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.partial-excerpt-block-order,
.partial-excerpt-block-kind {
  display: inline-flex;
  align-items: center;
  min-height: 22px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 1.2;
}

.partial-excerpt-block-order {
  color: #173342;
  background: #dfeaed;
  font-weight: 760;
}

.partial-excerpt-block-kind {
  color: #5b6170;
  background: #fff;
}

.partial-excerpt-block-text {
  color: #111;
  font-size: 14px;
  line-height: 1.55;
}

.partial-excerpt-gap {
  display: grid;
  gap: 6px;
  justify-items: center;
  color: #817566;
  font-size: 12px;
  font-weight: 780;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.partial-excerpt-gap-dots {
  color: #111;
  font-size: 20px;
  letter-spacing: 0.22em;
  line-height: 0.8;
  writing-mode: vertical-rl;
}

.partial-excerpt-empty {
  color: rgba(17, 17, 17, 0.58);
  font-size: 14px;
}
</style>"""

