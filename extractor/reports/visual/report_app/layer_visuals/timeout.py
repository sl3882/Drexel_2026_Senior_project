from __future__ import annotations

from extractor.lib.layer_timeout import LayerTimeoutResult
from extractor.reports.visual.report_app.components import render_alert, render_data_row


def build_layer_timeout_sublayer_report(results: object) -> str:
    if not isinstance(results, LayerTimeoutResult):
        return render_alert(
            "Technical Failure",
            "Layer execution exceeded its configured timeout.",
        )
    return f"""<div class="layer-step-data-rows">
  {render_alert("Technical Failure", results.message)}
  {render_data_row("Layer", results.layer_name, value_is_html=False)}
  {render_data_row("Timeout", f"{results.timeout_seconds:g}s", value_is_html=False)}
</div>"""


def build_resource_limit_sublayer_report(results: object) -> str:
    message = str(results or "A configured resource limit was exceeded.")
    return f"""<div class="layer-step-data-rows">
  {render_alert("Resource Limit", message)}
</div>"""
