from __future__ import annotations

from html import escape

from extractor.layers.sub_layers.reference_mapping.results import (
    ReferenceMappingResult,
)
from extractor.reports.visual.report_app.components import render_tag
from extractor.reports.visual.report_app.layer_visuals.reference_mapping.calendar_mapping import (
    build_calendar_mapping_summary,
)
from extractor.reports.visual.report_app.layer_visuals.reference_mapping.governing_law_mapping import (
    build_governing_law_mapping_summary,
)


REFERENCE_MAPPINGS = {
    "calendar_mapping": "Calendar Mapping",
    "governing_law_mapping": "Governing Law Mapping",
}


def build_results_sublayer_report(results: ReferenceMappingResult) -> str:
    if not isinstance(results, ReferenceMappingResult):
        return build_calendar_mapping_sublayer_report(None)
    required_mappings = set(results.required_mappings)
    sections: list[str] = []
    for mapping_name, label in REFERENCE_MAPPINGS.items():
        if mapping_name in required_mappings:
            sections.append(_render_required_mapping(mapping_name, label, results))
        else:
            sections.append(_render_inactive_mapping(label))
    return (
        f"{_styles()}"
        '<div class="reference-results-combined">'
        + "".join(sections)
        + "</div>"
    )


def _render_required_mapping(
    mapping_name: str,
    label: str,
    results: ReferenceMappingResult,
) -> str:
    if mapping_name == "calendar_mapping":
        body = build_calendar_mapping_summary(results.calendar_mapping)
    elif mapping_name == "governing_law_mapping":
        body = build_governing_law_mapping_summary(results.governing_law_mapping)
    else:
        body = '<div class="ui-empty-state">Mapping data is unavailable.</div>'
    return f"""<section class="reference-results-section is-required">
  <div class="reference-results-section-header">
    <h3>{escape(label)}</h3>
    {render_tag("Required By Profile", style="info")}
  </div>
  {body}
</section>"""


def _render_inactive_mapping(label: str) -> str:
    return f"""<section class="reference-results-section is-inactive">
  <div class="reference-results-section-header">
    <h3>{escape(label)}</h3>
    {render_tag("Inactive", style="neutral")}
  </div>
  <div class="reference-inactive-card">
    <div class="reference-inactive-icon" aria-hidden="true"></div>
    <div>
      <div class="reference-inactive-title">Not required by active profile</div>
      <p>This mapping was intentionally skipped for the selected extraction profile.</p>
    </div>
  </div>
</section>"""


def _styles() -> str:
    return """<style>
.reference-results-combined {
  display: grid;
  gap: 22px;
}

.reference-results-section {
  display: grid;
  gap: 12px;
}

.reference-results-section-header {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}

.reference-results-section-header h3 {
  margin: 0;
  color: #111;
  font-size: 18px;
  font-weight: 780;
  letter-spacing: 0;
}

.reference-results-section.is-inactive {
  opacity: 0.86;
}

.reference-inactive-card {
  display: flex;
  gap: 14px;
  align-items: center;
  padding: 18px;
  border: 1px dashed #c8d1d8;
  border-radius: 10px;
  background: #f2f4f5;
}

.reference-inactive-icon {
  position: relative;
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  border: 2px solid #82909b;
  border-radius: 999px;
}

.reference-inactive-icon::after {
  content: "";
  position: absolute;
  top: 4px;
  left: 12px;
  width: 2px;
  height: 17px;
  border-radius: 999px;
  background: #82909b;
  transform: rotate(45deg);
}

.reference-inactive-title {
  color: #313a42;
  font-size: 15px;
  font-weight: 760;
}

.reference-inactive-card p {
  margin: 4px 0 0;
  color: rgba(17, 17, 17, 0.62);
  font-size: 14px;
  line-height: 1.4;
}
</style>"""
