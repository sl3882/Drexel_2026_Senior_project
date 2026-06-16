from __future__ import annotations

from html import escape

from extractor.runtime.config import get_field_definition_map
from extractor.layers.sub_layers.accuracy_check.prompt_generation import (
    AccuracyCheckPromptBundle,
    AccuracyCheckPrompt,
)
from extractor.reports.visual.report_app.formatting import field_display_name


def build_prompt_generation_sublayer_report(
    results: AccuracyCheckPromptBundle,
) -> str:
    if not isinstance(results, AccuracyCheckPromptBundle):
        return _render_empty_state("Prompt Generation data is unavailable.")

    prompts = _group_prompts_by_field(results.prompts)
    config = _first_llm_config(prompts)
    return f"""{_render_styles()}
<div class="accuracy-prompt-visual">
  <p class="accuracy-prompt-intro">Prompt messages sent to the configured model.</p>
  {_render_model_configuration(config)}
  <div class="accuracy-prompt-fields">
    {_render_field_rows(prompts)}
  </div>
</div>"""


def _render_model_configuration(config: dict) -> str:
    rows = [
        ("Provider", config.get("provider", "")),
        ("Model", config.get("model", "")),
        ("Endpoint", config.get("endpoint", "")),
        ("API Key", "configured" if config.get("api_key") else "not configured"),
        ("Temperature", config.get("temperature", "")),
        ("Top P", config.get("top_p", "")),
        ("Context", config.get("num_ctx", "")),
        ("Max Output", config.get("num_predict", "")),
        ("Timeout", _format_timeout(config.get("timeout_seconds"))),
    ]
    cards = "".join(_render_config_card(label, value) for label, value in rows)
    return f"""<section class="accuracy-prompt-config">
  <div class="accuracy-prompt-config-title">Model Configuration</div>
  <p class="accuracy-prompt-config-copy">Runtime settings used for accuracy check prompts.</p>
  <div class="accuracy-prompt-config-grid">{cards}</div>
</section>"""


def _render_config_card(label: str, value: object) -> str:
    display = str(value) if value not in (None, "") else "none"
    return f"""<div class="accuracy-prompt-config-card">
  <div class="accuracy-prompt-config-label">{escape(label)}</div>
  <div class="accuracy-prompt-config-value">{escape(display)}</div>
</div>"""


def _render_field_rows(prompts: dict[str, list[AccuracyCheckPrompt]]) -> str:
    active_rows: list[str] = []
    inactive_rows: list[str] = []
    for field_name in get_field_definition_map():
        field_prompts = prompts.get(field_name, [])
        if not field_prompts:
            inactive_rows.append(_render_disabled_field_row(field_name))
            continue
        count = len(field_prompts)
        for index, prompt in enumerate(field_prompts, start=1):
            active_rows.append(_render_enabled_field_row(field_name, prompt, index, count))
    return "\n".join(active_rows + inactive_rows)


def _render_enabled_field_row(
    field_name: str,
    prompt: AccuracyCheckPrompt,
    index: int,
    count: int,
) -> str:
    return f"""<details class="accuracy-prompt-row is-enabled">
  <summary>
    <span class="accuracy-prompt-chevron" aria-hidden="true"></span>
    <span class="accuracy-prompt-field-name">{escape(_field_instance_label(field_name, index, count))}</span>
  </summary>
  <div class="accuracy-prompt-row-body">
    {_render_messages(prompt.messages)}
  </div>
</details>"""


def _render_disabled_field_row(field_name: str) -> str:
    return f"""<div class="accuracy-prompt-row is-disabled">
  <div class="accuracy-prompt-disabled-summary">
    <span class="accuracy-prompt-disabled-icon" aria-hidden="true"></span>
    <span class="accuracy-prompt-field-name">{escape(field_display_name(field_name))}</span>
  </div>
</div>"""


def _render_messages(messages: list[dict[str, str]]) -> str:
    if not messages:
        return '<div class="ui-empty-state">No prompt messages generated.</div>'
    return "\n".join(
        _render_message(index + 1, message)
        for index, message in enumerate(messages)
    )


def _render_message(index: int, message: dict[str, str]) -> str:
    role = str(message.get("role", "message")).capitalize()
    content = str(message.get("content", ""))
    return f"""<article class="accuracy-prompt-message-card">
  <div class="accuracy-prompt-message-header">
    <div class="accuracy-prompt-message-title">
      <span class="accuracy-prompt-message-number">{index}</span>
      <span>{escape(role)}</span>
    </div>
    <span class="accuracy-prompt-message-chars">Total Chars: {len(content):,}</span>
  </div>
  <pre class="accuracy-prompt-message-content">{escape(content)}</pre>
</article>"""


def _first_llm_config(prompts: dict[str, list[AccuracyCheckPrompt]]) -> dict:
    for field_prompts in prompts.values():
        for prompt in field_prompts:
            return dict(prompt.llm_config)
    return {}


def _field_instance_label(field_name: str, index: int, count: int) -> str:
    label = field_display_name(field_name)
    return f"{label} {index}" if count > 1 else label


def _group_prompts_by_field(
    prompts: list[AccuracyCheckPrompt],
) -> dict[str, list[AccuracyCheckPrompt]]:
    grouped: dict[str, list[AccuracyCheckPrompt]] = {}
    for result in prompts:
        if not isinstance(result, AccuracyCheckPrompt):
            continue
        grouped.setdefault(result.field_name, []).append(result)
    return grouped


def _format_timeout(value: object) -> str:
    try:
        seconds = int(value or 0)
    except (TypeError, ValueError):
        return str(value or "none")
    return f"{seconds}s"


def _render_empty_state(message: str) -> str:
    return f"""<div class="layer-placeholder-card">
  <div class="layer-placeholder-eyebrow">Prompt Generation</div>
  <div class="layer-placeholder-title">No Prompt Data</div>
  <p>{escape(message)}</p>
</div>"""


def _render_styles() -> str:
    return """<style>
.accuracy-prompt-visual {
  display: grid;
  gap: 18px;
}

.accuracy-prompt-intro {
  margin: 0;
  color: #111;
  font-size: 15px;
}

.accuracy-prompt-config {
  padding: 18px;
  border: 1px solid #b9d3f2;
  border-radius: 8px;
  background: linear-gradient(135deg, #eef6ff, #dcecff);
}

.accuracy-prompt-config-title {
  margin-bottom: 8px;
  color: #111;
  font-size: 12px;
  font-weight: 780;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.accuracy-prompt-config-copy {
  margin: 0 0 16px;
  color: #284f78;
  font-size: 14px;
}

.accuracy-prompt-config-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.accuracy-prompt-config-card {
  min-height: 62px;
  padding: 12px 14px;
  border: 1px solid #cddbea;
  border-radius: 8px;
  background: #f8fbff;
}

.accuracy-prompt-config-label {
  margin-bottom: 8px;
  color: #111;
  font-size: 11px;
  font-weight: 780;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.accuracy-prompt-config-value {
  color: #606a75;
  font-size: 13px;
  font-weight: 680;
  overflow-wrap: anywhere;
}

.accuracy-prompt-fields {
  display: grid;
  gap: 12px;
}

.accuracy-prompt-row {
  border: 1px solid #c6d6df;
  border-radius: 8px;
  background: #f7fafb;
}

.accuracy-prompt-row summary,
.accuracy-prompt-disabled-summary {
  display: flex;
  gap: 12px;
  align-items: center;
  min-height: 58px;
  padding: 0 16px;
  list-style: none;
}

.accuracy-prompt-row summary {
  cursor: pointer;
  background: #e4e8eb;
  border-radius: 8px;
  transition: background 140ms ease;
}

.accuracy-prompt-row[open] summary {
  border-bottom-right-radius: 0;
  border-bottom-left-radius: 0;
  background: #d5d8da;
}

.accuracy-prompt-row summary:hover {
  background: #d9dee2;
}

.accuracy-prompt-row summary::-webkit-details-marker {
  display: none;
}

.accuracy-prompt-row.is-disabled {
  color: #8aa0ad;
  background: #eeecea;
  border-color: #d7d5d1;
}

.accuracy-prompt-disabled-summary {
  min-height: 56px;
}

.accuracy-prompt-field-name {
  color: #0b2d3a;
  font-size: 13px;
  font-weight: 780;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.accuracy-prompt-row.is-disabled .accuracy-prompt-field-name {
  color: #8aa0ad;
}

.accuracy-prompt-chevron,
.accuracy-prompt-disabled-icon {
  position: relative;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  border-radius: 999px;
  background: #d3dde3;
}

.accuracy-prompt-chevron::before {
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

.accuracy-prompt-row[open] .accuracy-prompt-chevron::before {
  top: 8px;
  transform: rotate(225deg);
}

.accuracy-prompt-disabled-icon::before {
  content: "";
  position: absolute;
  inset: 4px;
  border: 2px solid #7892a0;
  border-radius: 999px;
}

.accuracy-prompt-disabled-icon::after {
  content: "";
  position: absolute;
  top: 4px;
  left: 10px;
  width: 2px;
  height: 14px;
  background: #7892a0;
  transform: rotate(45deg);
}

.accuracy-prompt-row-body {
  display: grid;
  gap: 12px;
  padding: 18px;
  background: #fffdf9;
  border-bottom-right-radius: 8px;
  border-bottom-left-radius: 8px;
}

.accuracy-prompt-message-card {
  padding: 16px;
  border: 1px solid #bdd0cf;
  border-radius: 12px;
  background: #fbfefd;
}

.accuracy-prompt-message-header {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.accuracy-prompt-message-title {
  display: inline-flex;
  gap: 12px;
  align-items: center;
  color: #111;
  font-size: 15px;
  font-weight: 760;
}

.accuracy-prompt-message-number {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 999px;
  background: #e6ecec;
  color: #111;
  font-size: 13px;
  font-weight: 760;
}

.accuracy-prompt-message-chars {
  display: inline-flex;
  align-items: center;
  min-height: 30px;
  padding: 5px 12px;
  border: 1px solid #c8d8d3;
  border-radius: 999px;
  background: #eff6f4;
  color: #111;
  font-size: 12px;
  font-weight: 760;
  white-space: nowrap;
}

.accuracy-prompt-message-content {
  max-height: 240px;
  margin: 0;
  padding: 14px;
  border: 1px solid #cfd8dc;
  border-radius: 6px;
  background: #f0f3f4;
  color: #111;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  font-size: 12px;
  line-height: 1.35;
  overflow: auto;
  white-space: pre-wrap;
}

@media (max-width: 980px) {
  .accuracy-prompt-config-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>"""

