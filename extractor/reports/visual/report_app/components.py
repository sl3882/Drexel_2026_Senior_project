from __future__ import annotations

from html import escape
from typing import Iterable


def render_tag(label: object, *, style: str = "neutral", extra_class: str = "") -> str:
    class_name = f"ui-tag ui-tag-{escape(style)}"
    if extra_class:
        class_name = f"{class_name} {escape(extra_class)}"
    return f'<span class="{class_name}">{escape(str(label))}</span>'


def render_alert(title: str, message: str, *, style: str = "danger") -> str:
    return f"""<aside class="ui-alert ui-alert-{escape(style)}" role="alert">
  <div class="ui-alert-title">{escape(title)}</div>
  <div class="ui-alert-message">{escape(message)}</div>
</aside>"""


def render_tag_row(tags: Iterable[str]) -> str:
    tag_html = "".join(render_tag(tag) for tag in tags)
    return f'<div class="ui-tag-row">{tag_html}</div>'


def render_data_row(label: str, value_html: str, *, value_is_html: bool = True) -> str:
    value = value_html if value_is_html else escape(value_html)
    return f"""<div class="ui-data-row">
  <div class="ui-data-row-label">{escape(label)}</div>
  <div class="ui-data-row-value">{value}</div>
</div>"""


def render_data_box(title: str, body_html: str) -> str:
    return f"""<section class="ui-data-box">
  <div class="ui-data-box-title">{escape(title)}</div>
  {body_html}
</section>"""


def render_table(
    *,
    headers: Iterable[str],
    rows: Iterable[Iterable[str]],
    table_class: str = "",
    empty_message: str = "No rows available.",
) -> str:
    header_values = list(headers)
    row_values = list(rows)
    column_count = len(header_values)
    header_html = "".join(f"<th>{escape(header)}</th>" for header in header_values)
    if row_values:
        body_html = "\n".join(
            "<tr>"
            + "".join(f"<td>{cell}</td>" for cell in row)
            + "</tr>"
            for row in row_values
        )
    else:
        body_html = (
            f'<tr><td colspan="{column_count}">'
            f'<span class="ui-empty-state">{escape(empty_message)}</span>'
            "</td></tr>"
        )
    class_name = f"ui-table {escape(table_class)}".strip()
    return f"""<div class="ui-table-wrap">
  <table class="{class_name}">
    <thead><tr>{header_html}</tr></thead>
    <tbody>{body_html}</tbody>
  </table>
</div>"""


def render_collapsible_row(
    *,
    title: str,
    body_html: str,
    enabled: bool = True,
    open_by_default: bool = False,
    row_class: str = "",
) -> str:
    class_name = "ui-collapsible-row"
    if row_class:
        class_name = f"{class_name} {escape(row_class)}"
    if not enabled:
        return f"""<div class="{class_name} is-disabled">
  <div class="ui-collapsible-summary">
    <span class="ui-collapsible-disabled-icon" aria-hidden="true"></span>
    <span>{escape(title)}</span>
  </div>
</div>"""
    open_attr = " open" if open_by_default else ""
    return f"""<details class="{class_name}"{open_attr}>
  <summary>
    <span class="ui-collapsible-chevron" aria-hidden="true"></span>
    <span>{escape(title)}</span>
  </summary>
  <div class="ui-collapsible-body">{body_html}</div>
</details>"""


def render_document_block_card(
    *,
    block_number: str,
    block_type: str,
    text: str,
    css_prefix: str = "document-preview",
) -> str:
    kind_class = escape(str(block_type or "block").replace(" ", "_"))
    return f"""<article class="{css_prefix}-block-card kind-{kind_class}">
  <div class="{css_prefix}-block-meta">
    <span class="{css_prefix}-block-order">{escape(block_number)}</span>
    <span class="{css_prefix}-block-kind">{escape(block_type or "Block")}</span>
  </div>
  <div class="{css_prefix}-block-text">{escape(text)}</div>
</article>"""


def render_missing_visual_builder(
    *,
    layer_name: str,
    sublayer_name: str,
) -> str:
    return f"""<div class="layer-placeholder-card is-warning">
  <div class="layer-placeholder-eyebrow">Visual Builder Missing</div>
  <div class="layer-placeholder-title">{escape(sublayer_name)}</div>
  <p>No visual builder is registered for {escape(layer_name)} / {escape(sublayer_name)}.</p>
</div>"""
