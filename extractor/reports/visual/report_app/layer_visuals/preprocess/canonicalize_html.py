from __future__ import annotations

from extractor.layers.sub_layers.preprocess.canonicalize_html import (
    CanonicalizeHtmlResult,
)
from extractor.reports.visual.report_app.components import render_data_row, render_tag


def build_canonicalize_html_sublayer_report(results: CanonicalizeHtmlResult) -> str:
    if not isinstance(results, CanonicalizeHtmlResult):
        raise TypeError(
            "Canonicalize HTML visual requires "
            "IngestAndCanonicalizeHtmlResult, "
            f"received {type(results).__name__}."
        )

    return f"""<div class="layer-step-data-rows">
  {render_data_row("Parser", results.parser, value_is_html=False)}
  {render_data_row("Raw HTML Length", str(results.raw_html_length), value_is_html=False)}
  {render_data_row("Cleaned HTML Length", str(results.cleaned_html_length), value_is_html=False)}
  {render_data_row("Encoding", results.html_character_encoding or "unknown", value_is_html=False)}
  {_render_bool_row("Doctype Detected", results.doctype_detected)}
  {render_data_row("Title", results.title or "none", value_is_html=False)}
  {render_data_row("Links Found", str(results.links_found), value_is_html=False)}
  {render_data_row("Tables Found", str(results.tables_found), value_is_html=False)}
  {render_data_row("Comments Removed", str(results.comments_removed), value_is_html=False)}
  {render_data_row("Hidden Nodes Removed", str(results.hidden_nodes_removed), value_is_html=False)}
  {render_data_row("Raw HTML SHA-256", results.raw_html_sha256, value_is_html=False)}
</div>"""


def _render_bool_row(label: str, value: bool) -> str:
    tag_style = "success" if value else "neutral"
    tag_text = "yes" if value else "no"
    return render_data_row(label, render_tag(tag_text, style=tag_style))
