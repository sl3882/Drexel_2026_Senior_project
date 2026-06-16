from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.preprocess.parse_structure import (
    BlockRecord,
    ParseStructureResult,
)

BLOCK_PREVIEW_LIMIT = 4
BLOCK_SHOW_MORE_LIMIT = 50
TEXT_PREVIEW_LENGTH = 180


def build_parse_structure_sublayer_report(results: ParseStructureResult) -> str:
    if not isinstance(results, ParseStructureResult):
        raise TypeError(
            "Parse Structure visual requires ParseStructureResult, "
            f"received {type(results).__name__}."
        )

    visible_blocks = results.blocks[:BLOCK_PREVIEW_LIMIT]
    hidden_blocks = results.blocks[
        BLOCK_PREVIEW_LIMIT : BLOCK_PREVIEW_LIMIT + BLOCK_SHOW_MORE_LIMIT
    ]
    remaining_blocks = max(0, len(results.blocks) - len(visible_blocks))
    return f"""<div class="parse-structure-content">
  {_render_styles()}
  {_render_statistics(results)}
  <section class="document-preview-shell">
    <div class="document-preview-page">
      <div class="document-preview-title">Parsed HTML Structure</div>
      <div class="document-preview-stack">
        {_render_block_preview(visible_blocks)}
        {_render_hidden_block_preview(hidden_blocks)}
        {_render_more_row(remaining_blocks)}
      </div>
    </div>
  </section>
</div>"""


def _render_styles() -> str:
    return """<style>
.parse-structure-content {
  display: grid;
  gap: 18px;
}

.parse-stat-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.parse-stat-card {
  min-height: 70px;
  padding: 13px 14px;
  border: 1px solid #e4d8c8;
  border-radius: 8px;
  background: #fffdf9;
}

.parse-statistics-box .ui-data-box-title {
  font-weight: 800;
  letter-spacing: 0.12em;
}

.parse-stat-label {
  margin-bottom: 8px;
  color: #30363b;
  font-size: 11px;
  letter-spacing: 0.07em;
  text-transform: uppercase;
}

.parse-stat-value {
  color: #111;
  font-size: 21px;
  font-weight: 760;
  line-height: 1.1;
}

.document-preview-shell {
  display: flex;
  justify-content: center;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
}

.document-preview-page {
  position: relative;
  width: min(520px, 100%);
  max-height: min(680px, calc(100vh - 220px));
  min-height: 240px;
  padding: 28px 20px 22px;
  border: 1px solid #c9b287;
  border-radius: 16px;
  background: #efe6d3;
  box-shadow: 0 16px 34px rgba(78, 60, 27, 0.12);
  overflow-x: hidden;
  overflow-y: auto;
}

.document-preview-page::before {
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

.document-preview-title {
  margin-bottom: 18px;
  color: #111;
  font-size: 15px;
  font-weight: 800;
  letter-spacing: 0.12em;
  text-align: center;
  text-transform: uppercase;
}

.document-preview-stack {
  display: grid;
  gap: 14px;
}

.structure-block-card {
  min-height: 84px;
  padding: 14px 16px;
  border: 1px solid #cfe0d9;
  border-radius: 14px;
  background: #edf8f2;
}

.structure-block-card.kind-title_line {
  border-color: #c0d9ef;
  background: #e8f3fc;
}

.structure-block-card.kind-heading {
  border-color: #d8c7ea;
  background: #f5effb;
}

.structure-block-card.kind-table_ref {
  border-color: #e0c894;
  background: #fff5dc;
}

.structure-block-card.kind-list_item {
  border-color: #bdd9cc;
  background: #eef9f4;
}

.structure-block-card.kind-paragraph {
  border-color: #cfe0d9;
  background: #edf8f2;
}

.structure-block-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.structure-block-order,
.structure-block-kind {
  display: inline-flex;
  align-items: center;
  min-height: 22px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 1.2;
}

.structure-block-order {
  color: #173342;
  background: #dfeaed;
}

.structure-block-kind {
  color: #5b6170;
  background: #fff;
  text-transform: capitalize;
}

.structure-block-text {
  color: #111;
  font-size: 14px;
  line-height: 1.45;
}

.document-preview-more {
  display: flex;
  flex-direction: column;
  gap: 14px;
  align-items: center;
  justify-content: center;
  min-height: 84px;
  color: #111;
  font-size: 14px;
}

.document-preview-more-button {
  min-width: 128px;
  min-height: 38px;
  padding: 0 20px;
  border: 1px solid #a9bfdc;
  border-radius: 10px;
  color: #173d75;
  background: #fffdf9;
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 800;
}

.document-preview-more-button:hover {
  background: #eef5ff;
}
</style>"""


def _render_statistics(results: ParseStructureResult) -> str:
    stats = results.stats
    rows = [
        ("Blocks", stats.block_count),
        ("Tables", stats.table_count),
        ("Headings", stats.heading_count),
        ("Title Lines", stats.title_line_count),
        ("Paragraphs", stats.paragraph_count),
        ("List Items", stats.list_item_count),
        ("Table Refs", stats.table_ref_count),
        ("Avg Block Length", _format_number(stats.avg_block_text_length)),
        ("Max Block Length", stats.max_block_text_length),
    ]
    return f"""<section class="ui-data-box parse-statistics-box">
  <div class="ui-data-box-title">File Structure Statistics</div>
  <div class="parse-stat-grid">
    {"".join(_render_stat_card(label, value) for label, value in rows)}
  </div>
</section>"""


def _render_stat_card(label: str, value: object) -> str:
    return f"""<div class="parse-stat-card">
  <div class="parse-stat-label">{escape(label)}</div>
  <div class="parse-stat-value">{escape(str(value))}</div>
</div>"""


def _render_block_preview(blocks: tuple[BlockRecord, ...]) -> str:
    if not blocks:
        return '<div class="ui-empty-state">No blocks found</div>'
    return "".join(_render_block_card(block, index) for index, block in enumerate(blocks))


def _render_hidden_block_preview(blocks: tuple[BlockRecord, ...]) -> str:
    if not blocks:
        return ""
    return "".join(
        _render_block_card(block, index, hidden=True)
        for index, block in enumerate(blocks)
    )


def _render_block_card(
    block: BlockRecord,
    index: int,
    *,
    hidden: bool = False,
) -> str:
    kind = block.block_type.replace("_", " ")
    order_text = f"Block {block.order}" if block.order is not None else f"Block {index + 1}"
    text = _truncate(block.text, TEXT_PREVIEW_LENGTH) or "[empty]"
    hidden_attr = " hidden" if hidden else ""
    hidden_class = " is-show-more-block" if hidden else ""
    return f"""<article class="structure-block-card kind-{escape(block.block_type)}{hidden_class}"{hidden_attr}>
  <div class="structure-block-meta">
    <span class="structure-block-order">{escape(order_text)}</span>
    <span class="structure-block-kind">{escape(kind)}</span>
  </div>
  <div class="structure-block-text">{escape(text)}</div>
</article>"""


def _render_more_row(remaining_count: int) -> str:
    if remaining_count <= 0:
        return ""
    return f"""<div class="document-preview-more" data-show-more-wrap>
  <div>+ {remaining_count} more...</div>
  <button class="document-preview-more-button" type="button" data-show-more-blocks>Show More</button>
</div>"""


def _format_number(value: object) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:.1f}"


def _truncate(value: str, max_chars: int) -> str:
    text = str(value or "").strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."
