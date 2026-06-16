from __future__ import annotations

from html import escape

from extractor.runtime.config import get_field_scoring_policy
from extractor.layers.sub_layers.core_extraction.extract_candidates import (
    FIELD_OUTPUT,
    BaseCandidate,
    ExhibitExtractionCandidates,
    ExtractionBundle,
)
from extractor.reports.visual.report_app.extraction_adapters import candidate_view
from extractor.reports.visual.report_app.formatting import (
    field_display_name,
    format_score,
    format_signed_score,
    humanize_signal,
    truncate,
)
from extractor.reports.visual.report_app.popup_panel import (
    render_popup_panel,
)


def build_extract_candidates_sublayer_report(results: ExtractionBundle) -> str:
    if not isinstance(results, ExtractionBundle):
        return _render_empty_state("Extract Candidates result is unavailable.")
    if not results.exhibits:
        return _render_empty_state("No exhibit candidates were produced.")

    return f"""{_render_styles()}
<div class="extract-candidates-visual">
  {_render_field_rows(results.exhibits[0])}
</div>"""


def _render_field_rows(exhibit: ExhibitExtractionCandidates) -> str:
    return "\n".join(
        _render_field_row(field_name, candidate_attr, exhibit)
        for field_name, (_, candidate_attr) in FIELD_OUTPUT.items()
    )


def _render_field_row(
    field_name: str,
    candidate_attr: str,
    exhibit: ExhibitExtractionCandidates,
) -> str:
    candidates = list(getattr(exhibit, candidate_attr, []) or [])
    title = f"{field_display_name(field_name)} Candidates"
    return f"""<section class="candidate-field" data-candidate-field>
  <div class="candidate-field-header" data-candidate-field-toggle>
    <span class="candidate-field-chevron" aria-hidden="true"></span>
    <span class="candidate-field-title">{escape(title.upper())}</span>
    {_render_signal_control(field_name)}
    <span class="candidate-count-pill">{len(candidates)}</span>
  </div>
  <div class="candidate-field-body" hidden>
    {_render_candidates(candidates)}
  </div>
</section>"""


def _render_signal_control(field_name: str) -> str:
    policy = get_field_scoring_policy(field_name)
    signals = list(policy.get("signals", []) or [])
    flags = list(policy.get("flags", []) or [])
    signal_rows = "\n".join(_render_signal_row(signal) for signal in signals)
    if not signal_rows:
        signal_rows = '<div class="signal-empty-text">No configured signals</div>'
    flag_rows = "\n".join(_render_flag_row(flag) for flag in flags)
    if not flag_rows:
        flag_rows = '<div class="signal-empty-text is-muted">No configured flags</div>'
    return f"""<span class="candidate-signals-control" data-signals-control>
  <span class="candidate-signals-button" aria-label="Configured signals">
    <span class="candidate-info-icon">i</span>
    <span>Signals</span>
  </span>
  <span class="candidate-signals-popover" data-signals-popover>
    <span class="signals-section-title">Configured Signals</span>
    <span class="signals-list signal-scroll-section">{signal_rows}</span>
    <span class="signals-separator"></span>
    <span class="signals-section-title">Possible Flags</span>
    <span class="signals-list flag-scroll-section">{flag_rows}</span>
  </span>
</span>"""


def _render_signal_row(signal: dict) -> str:
    signal_id = str(signal.get("signal_id") or signal.get("id") or "")
    label = humanize_signal(signal_id)
    description = str(signal.get("description") or "No description configured.")
    score = format_signed_score(signal.get("score"))
    return f"""<details class="signal-row">
  <summary>
    <span class="signal-row-chevron" aria-hidden="true"></span>
    <span class="signal-row-name">{escape(label)}</span>
    <span class="signal-row-score">{escape(score)}</span>
  </summary>
  <p>{escape(description)}</p>
</details>"""


def _render_flag_row(flag: dict) -> str:
    flag_id = str(flag.get("flag_id") or flag.get("id") or flag.get("name") or "")
    label = humanize_signal(flag_id)
    description = str(flag.get("description") or "No description configured.")
    flag_type = str(flag.get("type") or "").strip().lower()
    type_label = flag_type.replace("_", " ") if flag_type else "flag"
    tone_class = "is-warning" if flag_type == "warning" else "is-info"
    return f"""<details class="signal-row flag-row {tone_class}">
  <summary>
    <span class="signal-row-chevron" aria-hidden="true"></span>
    <span class="signal-row-name">{escape(label)}</span>
    <span class="flag-type-pill">{escape(type_label)}</span>
  </summary>
  <p>{escape(description)}</p>
</details>"""


def _render_candidates(candidates: list[BaseCandidate]) -> str:
    if not candidates:
        return '<div class="candidate-empty-state">No candidates found.</div>'
    cards = "\n".join(
        _render_candidate_card(candidate, index + 1)
        for index, candidate in enumerate(candidates)
    )
    popups = "\n".join(
        _render_candidate_popup(candidate, index + 1)
        for index, candidate in enumerate(candidates)
    )
    return f'<div class="candidate-card-grid">{cards}</div>{popups}'


def _render_candidate_card(candidate: BaseCandidate, index: int) -> str:
    view = candidate_view(candidate)
    value = view.value
    score = format_score(candidate.score)
    popup_id = _candidate_popup_id(candidate, index)
    return f"""<article class="candidate-card" role="button" tabindex="0" data-popup-open="{escape(popup_id)}">
  <div class="candidate-card-topline">
    <span class="candidate-index">{index}</span>
    <strong title="{escape(value)}">{escape(truncate(value, 82))}</strong>
    <span class="candidate-score-pill">
      <span class="candidate-score-label">Score:</span>
      <span class="candidate-score-value">{escape(score)}</span>
    </span>
  </div>
  <div class="candidate-meta">{escape(view.meta)}</div>
  {_render_candidate_signal_labels(candidate.score_reasons)}
</article>"""


def _render_candidate_popup(candidate: BaseCandidate, index: int) -> str:
    value = candidate_view(candidate).value
    score = format_score(candidate.score)
    body_html = f"""<section class="candidate-popup-detail">
  <header class="candidate-popup-heading">
    <h3>Candidate Detail</h3>
    <span class="candidate-score-pill is-popup-score">
      <span class="candidate-score-label">Score:</span>
      <span class="candidate-score-value">{escape(score)}</span>
    </span>
  </header>
  {_render_popup_labels(candidate)}
  {_render_popup_data_rows(candidate)}
</section>"""
    return render_popup_panel(
        panel_id=_candidate_popup_id(candidate, index),
        eyebrow="Candidate Detail",
        title=truncate(value, 70),
        body_html=body_html,
    )


def _render_popup_labels(candidate: BaseCandidate) -> str:
    signal_labels = "".join(
        f'<span class="candidate-signal-label">{escape(signal_id)}</span>'
        for signal_id in candidate.score_reasons
    )
    flag_labels = "".join(
        f'<span class="candidate-signal-label is-flag-label">flag:{escape(flag.label)}</span>'
        for flag in candidate.flags
    )
    labels = signal_labels + flag_labels
    if not labels:
        labels = '<span class="candidate-mini-empty">No signals</span>'
    return f'<div class="candidate-popup-labels">{labels}</div>'


def _render_popup_data_rows(candidate: BaseCandidate) -> str:
    return "\n".join(
        _render_popup_data_row(label, value)
        for label, value in candidate_view(candidate).source_rows
    )


def _render_popup_data_row(label: str, value: str) -> str:
    value_class = "candidate-popup-raw-text" if label == "Raw Text" else ""
    return f"""<div class="candidate-popup-data-row">
  <div class="candidate-popup-data-label">{escape(label)}</div>
  <div class="candidate-popup-data-value {value_class}">{escape(value)}</div>
</div>"""


def _candidate_popup_id(candidate: BaseCandidate, index: int) -> str:
    safe_id = "".join(
        character if character.isalnum() or character in {"-", "_"} else "-"
        for character in (candidate.candidate_id or f"candidate-{index}")
    )
    return f"candidate-popup-{safe_id}-{index}"


def _render_candidate_signal_labels(signal_ids: list[str]) -> str:
    if not signal_ids:
        return '<div class="candidate-signal-labels"><span class="candidate-mini-empty">No signals</span></div>'
    visible = signal_ids[:3]
    hidden_count = max(0, len(signal_ids) - len(visible))
    labels = "".join(
        f'<span class="candidate-signal-label">{escape(humanize_signal(signal_id))}</span>'
        for signal_id in visible
    )
    if hidden_count:
        labels += f'<span class="candidate-more-label">+{hidden_count} more...</span>'
    return f'<div class="candidate-signal-labels">{labels}</div>'


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Extract Candidates</div>
  <div class="layer-placeholder-title">No Candidate Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.extract-candidates-visual {
  display: grid;
  gap: 12px;
}

.candidate-field {
  border: 1px solid #b9c9d4;
  border-radius: 10px;
  background: #fbfcfc;
  overflow: visible;
  position: relative;
  z-index: 0;
  transition: border-color 160ms ease, background 160ms ease, box-shadow 160ms ease;
}

.candidate-field.is-open,
.candidate-field:hover {
  border-color: #8fb2c5;
  box-shadow: 0 10px 26px rgba(33, 59, 72, 0.08);
}

.candidate-field:hover,
.candidate-field:focus-within {
  z-index: 2000;
}

.candidate-field-header {
  min-height: 60px;
  display: grid;
  grid-template-columns: 30px 1fr auto auto;
  gap: 14px;
  align-items: center;
  padding: 0 16px;
  cursor: pointer;
  user-select: none;
  border-radius: 9px;
  background: #e0e3e4;
  transition: background 160ms ease;
}

.candidate-field:hover .candidate-field-header,
.candidate-field.is-open .candidate-field-header {
  background: #d4d8da;
}

.candidate-field-chevron {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  background: #edf2f4;
  position: relative;
}

.candidate-field-chevron::before {
  content: "";
  position: absolute;
  left: 8px;
  top: 6px;
  width: 8px;
  height: 8px;
  border-right: 2px solid #477086;
  border-bottom: 2px solid #477086;
  transform: rotate(45deg);
  transition: transform 160ms ease;
}

.candidate-field.is-open .candidate-field-chevron::before {
  top: 9px;
  transform: rotate(225deg);
}

.candidate-field-title {
  color: #06161b;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.09em;
}

.candidate-count-pill {
  min-width: 32px;
  height: 32px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: #edf1f2;
  color: #42545c;
  font-size: 13px;
  font-weight: 700;
}

.candidate-signals-control {
  position: relative;
  display: inline-flex;
  align-items: center;
  z-index: 1;
}

.candidate-signals-button {
  height: 34px;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid #9db5c0;
  background: linear-gradient(180deg, #ffffff 0%, #eef5f8 100%);
  color: #06161b;
  font-size: 12px;
  font-weight: 700;
  box-shadow: 0 2px 7px rgba(16, 44, 57, 0.08);
}

.candidate-info-icon {
  width: 20px;
  height: 20px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: #12384d;
  color: #ffffff;
  font-weight: 800;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.28);
}

.candidate-signals-popover {
  display: none;
  position: absolute;
  top: 42px;
  bottom: auto;
  right: 0;
  width: min(420px, calc(100vw - 80px));
  max-height: 440px;
  overflow: visible;
  padding: 16px 18px 18px;
  border: 1px solid #aebcc3;
  border-radius: 12px;
  background: #fffefd;
  box-shadow: 0 26px 70px rgba(19, 31, 38, 0.25);
  z-index: 5000;
  cursor: default;
}

.candidate-signals-control.opens-up .candidate-signals-popover {
  top: auto;
  bottom: 42px;
}

.candidate-signals-control::after {
  content: "";
  display: none;
  position: absolute;
  top: 32px;
  bottom: auto;
  right: 0;
  width: 170px;
  height: 14px;
}

.candidate-signals-control.opens-up::after {
  top: auto;
  bottom: 32px;
}

.candidate-signals-control:hover::after,
.candidate-signals-control:focus-within::after,
.candidate-signals-control:hover .candidate-signals-popover,
.candidate-signals-control:focus-within .candidate-signals-popover {
  display: block;
}

.signals-section-title {
  display: block;
  margin: 0 0 10px;
  color: #06161b;
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.signals-list {
  display: grid;
  gap: 8px;
}

.signal-scroll-section,
.flag-scroll-section {
  max-height: 196px;
  overflow-y: auto;
  overflow-x: hidden;
  padding-right: 4px;
}

.flag-scroll-section {
  max-height: 136px;
}

.signals-separator {
  display: block;
  height: 1px;
  margin: 14px 0;
  background: #1d2529;
}

.signal-row {
  border: 1px solid #9fc9c2;
  border-radius: 8px;
  background: #dbeefa;
}

.signal-row.flag-row.is-warning {
  border-color: #deb760;
  background: #ffe3a6;
}

.signal-row.flag-row.is-info {
  border-color: #9ec1d5;
  background: #dbeefa;
}

.signal-row summary {
  min-height: 34px;
  display: grid;
  grid-template-columns: 18px 1fr auto;
  gap: 8px;
  align-items: center;
  padding: 0 10px;
  list-style: none;
  color: #06161b;
  font-size: 12px;
  font-weight: 400;
  cursor: pointer;
}

.signal-row summary::-webkit-details-marker {
  display: none;
}

.signal-row-chevron {
  width: 8px;
  height: 8px;
  border-right: 2px solid #356276;
  border-bottom: 2px solid #356276;
  transform: rotate(-45deg);
  transition: transform 140ms ease;
}

.signal-row[open] .signal-row-chevron {
  transform: rotate(45deg);
}

.signal-row-name {
  min-width: 0;
}

.signal-row-score {
  font-weight: 700;
}

.signal-row p {
  margin: 0 10px 10px 36px;
  padding: 10px;
  border: 1px solid #cfdbdc;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.82);
  color: #12242d;
  font-size: 12px;
  line-height: 1.45;
}

.flag-type-pill {
  border-radius: 999px;
  padding: 3px 9px;
  background: rgba(111, 72, 10, 0.18);
  color: #6f480a;
  font-size: 11px;
}

.signal-empty-text {
  color: #1c2c33;
  font-size: 12px;
}

.signal-empty-text.is-muted {
  opacity: 0.6;
}

.candidate-field-body {
  padding: 14px;
  background: #fbfcfc;
  border-radius: 0 0 10px 10px;
}

.candidate-card-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
}

.candidate-card {
  border: 1px solid #d4e0e4;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.92);
  padding: 14px;
  box-shadow: 0 8px 22px rgba(30, 52, 63, 0.07);
  cursor: pointer;
  transition:
    border-color 150ms ease,
    box-shadow 150ms ease,
    background 150ms ease,
    transform 150ms ease;
}

.candidate-card:hover {
  border-color: #8aa8b8;
  background: #edf1f3;
  box-shadow: 0 12px 28px rgba(30, 52, 63, 0.13);
  transform: translateY(-1px);
}

.candidate-card:active {
  border-color: #162d38;
  background: #dfe6e9;
  box-shadow: 0 7px 18px rgba(30, 52, 63, 0.12);
  transform: translateY(0);
}

.candidate-card-topline {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: center;
}

.candidate-card-topline strong {
  color: #06161b;
  font-size: 14px;
  line-height: 1.28;
}

.candidate-index {
  width: 28px;
  height: 28px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: #12384d;
  color: #ffffff;
  font-size: 12px;
  font-weight: 700;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.18);
}

.candidate-score-pill {
  border: 1px solid #c8d1d5;
  border-radius: 999px;
  background: #eef1f2;
  padding: 5px 11px;
  color: #10252e;
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0;
  text-transform: none;
  white-space: nowrap;
}

.candidate-score-label {
  color: #7a878d;
}

.candidate-score-value {
  color: #07171d;
  font-size: 13px;
  font-weight: 800;
}

.candidate-popup-detail {
  display: grid;
  gap: 14px;
}

.candidate-popup-heading {
  display: flex;
  gap: 18px;
  align-items: center;
  justify-content: space-between;
}

.candidate-popup-heading h3 {
  margin: 0;
  color: #050708;
  font-size: 24px;
  letter-spacing: 0;
}

.is-popup-score {
  min-height: 46px;
  padding: 8px 16px;
  align-items: center;
  gap: 8px;
}

.is-popup-score .candidate-score-label {
  font-size: 12px;
}

.is-popup-score .candidate-score-value {
  font-size: 18px;
}

.candidate-popup-labels {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.candidate-signal-label.is-flag-label {
  background: #fff4d5;
  border-color: #e4c47d;
  color: #6d4b0c;
}

.candidate-popup-data-row {
  display: grid;
  grid-template-columns: minmax(140px, 220px) minmax(0, 1fr);
  gap: 24px;
  padding: 13px 0;
  border-top: 1px solid #e3d6c4;
}

.candidate-popup-data-label {
  color: #050708;
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.candidate-popup-data-value {
  min-width: 0;
  color: #15191c;
  font-size: 15px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.candidate-popup-raw-text {
  display: inline;
  padding: 2px 4px;
  background:
    linear-gradient(#f2f0ec, #f2f0ec) 0 0 / 100% 1.62em repeat-y;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  font-size: 12px;
  line-height: 1.62;
}

.candidate-meta {
  margin: 10px 0;
  color: #10242d;
  font-size: 12px;
}

.candidate-signal-labels {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.candidate-signal-label,
.candidate-more-label,
.candidate-mini-empty {
  border: 1px solid #c4d9e3;
  border-radius: 999px;
  background: #fbfefd;
  padding: 5px 9px;
  color: #16313d;
  font-size: 11px;
}

.candidate-more-label,
.candidate-mini-empty {
  color: #4d636c;
}

.candidate-empty-state {
  border: 1px dashed #c7d5dc;
  border-radius: 10px;
  padding: 18px;
  color: #5a6b73;
  background: rgba(255, 255, 255, 0.5);
}

@media (max-width: 900px) {
  .candidate-card-grid {
    grid-template-columns: 1fr;
  }
}
</style>"""

