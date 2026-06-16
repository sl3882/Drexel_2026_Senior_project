from __future__ import annotations

from extractor.layers.sub_layers.entry.fetch_html import FetchHtmlResult
from extractor.reports.visual.report_app.components import render_data_row, render_tag


def build_fetch_html_sublayer_report(results: FetchHtmlResult) -> str:
    if not isinstance(results, FetchHtmlResult):
        raise TypeError(
            "Fetch HTML visual requires FetchHtmlResult, "
            f"received {type(results).__name__}."
        )
    return f"""<div class="layer-step-data-rows">
  {render_data_row("Source Type", render_tag(_source_label(results.source_kind), style=_source_style(results.source_kind)))}
  {render_data_row("Source", results.source_url, value_is_html=False)}
  {render_data_row("Final Source", results.final_url, value_is_html=False)}
  {_render_status_row(results.http_status, results.source_kind)}
  {render_data_row("Encoding", results.html_character_encoding or "unknown", value_is_html=False)}
  {render_data_row("Raw HTML Length", str(results.raw_html_length), value_is_html=False)}
</div>"""


def _render_status_row(http_status: int | None, source_kind: str) -> str:
    if source_kind == "local_html":
        return render_data_row("HTTP Status", render_tag("local file", style="neutral"))
    if http_status is None:
        status_html = render_tag("unknown")
    else:
        status_html = render_tag(http_status, style=_status_style(http_status))
    return render_data_row("HTTP Status", status_html)


def _source_label(source_kind: str) -> str:
    if source_kind == "local_html":
        return "Local HTML"
    return "URL"


def _source_style(source_kind: str) -> str:
    if source_kind == "local_html":
        return "info"
    return "success"


def _status_style(http_status: int) -> str:
    if 200 <= http_status < 300:
        return "success"
    if 300 <= http_status < 400:
        return "info"
    if 400 <= http_status < 500:
        return "warning"
    return "danger"
