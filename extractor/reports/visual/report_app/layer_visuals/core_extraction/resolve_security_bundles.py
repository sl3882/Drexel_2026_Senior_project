from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.core_extraction.resolve_security_bundles import (
    SecurityBundle,
    SecurityBundleResolutionResult,
)
from extractor.reports.visual.report_app.components import (
    render_table,
)
from extractor.reports.visual.report_app.extraction_adapters import format_field_value


def build_resolve_security_bundles_sublayer_report(
    results: SecurityBundleResolutionResult,
) -> str:
    if not isinstance(results, SecurityBundleResolutionResult):
        return _render_empty_state("Security bundle data is unavailable.")
    bundles = [
        bundle
        for record in list(results.records or [])
        for bundle in list(record.bundles or [])
    ]
    return f"""{_render_styles()}
<div class="security-bundles-visual">
  <p class="security-bundles-intro">Security titles grouped with their coupon and maturity values.</p>
  {_render_bundle_table(bundles)}
</div>"""


def _render_bundle_table(bundles: list[SecurityBundle]) -> str:
    return render_table(
        headers=[
            "Security",
            "Coupon",
            "Maturity",
        ],
        rows=[_bundle_row(bundle) for bundle in bundles],
        table_class="security-bundles-table",
        empty_message="No security bundles available.",
    )


def _bundle_row(bundle: SecurityBundle) -> list[str]:
    return [
        f'<span class="security-bundle-main">{escape(bundle.security_description)}</span>',
        _value_or_empty(bundle.coupon_rate),
        _value_or_empty(bundle.maturity),
    ]


def _value_or_empty(value: object) -> str:
    text = format_field_value("", value)
    if not text:
        return '<span class="security-bundle-empty">none</span>'
    return escape(text)


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Security Bundles</div>
  <div class="layer-placeholder-title">No Bundle Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.security-bundles-visual {
  display: grid;
  gap: 14px;
}

.security-bundles-intro {
  margin: 0 0 4px;
  color: #26363c;
  font-size: 14px;
}

.security-bundles-table th:nth-child(1) {
  width: 58%;
}

.security-bundle-main {
  color: #07171d;
  font-weight: 650;
}

.security-bundle-empty {
  color: rgba(17, 17, 17, 0.54);
}

.security-bundle-empty-card {
  border: 1px solid #d9e1e5;
  border-radius: 12px;
  background: #f7f8f8;
  color: rgba(17, 17, 17, 0.62);
  padding: 18px;
}
</style>"""
