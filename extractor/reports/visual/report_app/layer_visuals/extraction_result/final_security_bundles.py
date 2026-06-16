from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.extraction_result.final_security_bundles import (
    FinalSecurityBundlesResult,
)
from extractor.reports.visual.report_app.components import render_table, render_tag
from extractor.reports.visual.report_app.formatting import truncate


def build_final_security_bundles_sublayer_report(
    result: FinalSecurityBundlesResult,
) -> str:
    if not isinstance(result, FinalSecurityBundlesResult):
        return """<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Final Security Bundles</div>
  <div class="layer-placeholder-title">No Bundle Data</div>
  <p>Final security bundle data is unavailable.</p>
</div>"""
    return f"""{_render_styles()}
<div class="final-security-bundles-visual">
  <p class="final-security-bundles-note">Latest security, coupon, and maturity relationships after recovery and verification.</p>
  {_render_bundle_table(result)}
</div>"""


def _render_bundle_table(result: FinalSecurityBundlesResult) -> str:
    rows = []
    bundles = [
        bundle
        for record in result.records
        for bundle in list(getattr(record, "bundles", []) or [])
    ]
    prioritized = [
        bundle for bundle in bundles if not getattr(bundle, "complete", False)
    ] + [
        bundle for bundle in bundles if getattr(bundle, "complete", False)
    ]
    for bundle in prioritized:
        rows.append(
            (
                _value(bundle.security_description),
                _value(bundle.coupon_rate),
                _value(bundle.maturity_date),
                render_tag(
                    "Complete" if bundle.complete else "Partial",
                    style="success" if bundle.complete else "warning",
                ),
            )
        )
    return render_table(
        headers=("Security", "Coupon", "Maturity", "Status"),
        rows=rows,
        table_class="final-security-bundles-table",
        empty_message="No final security bundles were built.",
    )


def _value(value: str) -> str:
    if not str(value or "").strip():
        return '<span class="final-security-bundles-empty">none</span>'
    clean = " ".join(str(value).split())
    return (
        f'<span class="final-security-bundles-value" title="{escape(clean)}">'
        f"{escape(truncate(clean, 120))}</span>"
    )


def _render_styles() -> str:
    return """<style>
.final-security-bundles-visual {
  display: grid;
  gap: 16px;
}

.final-security-bundles-note {
  margin: 0;
  color: rgba(17, 17, 17, 0.72);
  font-size: 14px;
}

.final-security-bundles-table th:nth-child(1) {
  width: 48%;
}

.final-security-bundles-table th:nth-child(2),
.final-security-bundles-table th:nth-child(3) {
  width: 18%;
}

.final-security-bundles-value {
  color: #0c1820;
  font-size: 13px;
  line-height: 1.35;
}

.final-security-bundles-empty {
  color: rgba(17, 17, 17, 0.5);
  font-size: 13px;
}
</style>"""
