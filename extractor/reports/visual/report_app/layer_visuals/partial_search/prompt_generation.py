from __future__ import annotations

from html import escape

from extractor.runtime.config import get_field_definition_map
from extractor.layers.sub_layers.partial_search.prompt_generation import (
    PromptGenerationBundle,
    PromptGenerationResult,
)
from extractor.reports.visual.report_app.formatting import field_display_name


def build_prompt_generation_sublayer_report(results: PromptGenerationBundle) -> str:
    if not isinstance(results, PromptGenerationBundle):
        return _render_empty_state("Prompt Generation data is unavailable.")

    prompts = {
        result.field_name: result
        for result in results.prompts
        if isinstance(result, PromptGenerationResult)
    }
    config = _first_llm_config(prompts)
    return f"""{_render_styles()}
<div class="partial-prompt-visual">
  <p class="partial-prompt-intro">Prompt messages sent to the configured model.</p>
  {_render_model_configuration(config)}
  <div class="partial-prompt-fields">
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
        ("Think", config.get("think", "low")),
        ("Timeout", _format_timeout(config.get("timeout_seconds"))),
    ]
    cards = "".join(_render_config_card(label, value) for label, value in rows)
    return f"""<section class="partial-prompt-config">
  <div class="partial-prompt-config-title">Model Configuration</div>
  <p class="partial-prompt-config-copy">Runtime settings used for partial search prompts.</p>
  <div class="partial-prompt-config-grid">{cards}</div>
</section>"""


def _render_config_card(label: str, value: object) -> str:
    display = str(value) if value not in (None, "") else "none"
    return f"""<div class="partial-prompt-config-card">
  <div class="partial-prompt-config-label">{escape(label)}</div>
  <div class="partial-prompt-config-value">{escape(display)}</div>
</div>"""


def _render_field_rows(prompts: dict[str, PromptGenerationResult]) -> str:
    active_rows: list[str] = []
    inactive_rows: list[str] = []
    for field_name in get_field_definition_map():
        prompt = prompts.get(field_name)
        if prompt is None:
            inactive_rows.append(_render_disabled_field_row(field_name))
            continue
        active_rows.append(_render_enabled_field_row(field_name, prompt))
    return "\n".join(active_rows + inactive_rows)


def _render_enabled_field_row(field_name: str, prompt: PromptGenerationResult) -> str:
    return f"""<details class="partial-prompt-row is-enabled">
  <summary>
    <span class="partial-prompt-chevron" aria-hidden="true"></span>
    <span class="partial-prompt-field-name">{escape(field_display_name(field_name))}</span>
  </summary>
  <div class="partial-prompt-row-body">
    {_render_messages(prompt.messages)}
  </div>
</details>"""


def _render_disabled_field_row(field_name: str) -> str:
    return f"""<div class="partial-prompt-row is-disabled">
  <div class="partial-prompt-disabled-summary">
    <span class="partial-prompt-disabled-icon" aria-hidden="true"></span>
    <span class="partial-prompt-field-name">{escape(field_display_name(field_name))}</span>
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
    return f"""<article class="partial-prompt-message-card">
  <div class="partial-prompt-message-header">
    <div class="partial-prompt-message-title">
      <span class="partial-prompt-message-number">{index}</span>
      <span>{escape(role)}</span>
    </div>
    <span class="partial-prompt-message-chars">Total Chars: {len(content):,}</span>
  </div>
  <pre class="partial-prompt-message-content">{escape(content)}</pre>
</article>"""


def _first_llm_config(prompts: dict[str, PromptGenerationResult]) -> dict:
    for prompt in prompts.values():
        return dict(prompt.llm_config)
    return {}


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
.partial-prompt-visual {
  display: grid;
  gap: 18px;
}

.partial-prompt-intro {
  margin: 0;
  color: #111;
  font-size: 15px;
}

.partial-prompt-config {
  padding: 18px;
  border: 1px solid #b9d3f2;
  border-radius: 8px;
  background: linear-gradient(135deg, #eef6ff, #dcecff);
}

.partial-prompt-config-title {
  margin-bottom: 8px;
  color: #111;
  font-size: 12px;
  font-weight: 780;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.partial-prompt-config-copy {
  margin: 0 0 16px;
  color: #284f78;
  font-size: 14px;
}

.partial-prompt-config-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.partial-prompt-config-card {
  min-height: 62px;
  padding: 12px 14px;
  border: 1px solid #cddbea;
  border-radius: 8px;
  background: #f8fbff;
}

.partial-prompt-config-label {
  margin-bottom: 8px;
  color: #111;
  font-size: 11px;
  font-weight: 780;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.partial-prompt-config-value {
  color: #606a75;
  font-size: 13px;
  font-weight: 680;
  overflow-wrap: anywhere;
}

.partial-prompt-fields {
  display: grid;
  gap: 12px;
}

.partial-prompt-row {
  border: 1px solid #c6d6df;
  border-radius: 8px;
  background: #f7fafb;
}

.partial-prompt-row summary,
.partial-prompt-disabled-summary {
  display: flex;
  gap: 12px;
  align-items: center;
  min-height: 58px;
  padding: 0 16px;
  list-style: none;
}

.partial-prompt-row summary {
  cursor: pointer;
  background: #e4e8eb;
  border-radius: 8px;
  transition: background 140ms ease;
}

.partial-prompt-row[open] summary {
  border-bottom-right-radius: 0;
  border-bottom-left-radius: 0;
  background: #d5d8da;
}

.partial-prompt-row summary:hover {
  background: #d9dee2;
}

.partial-prompt-row summary::-webkit-details-marker {
  display: none;
}

.partial-prompt-row.is-disabled {
  color: #8aa0ad;
  background: #eeecea;
  border-color: #d7d5d1;
}

.partial-prompt-disabled-summary {
  min-height: 56px;
}

.partial-prompt-field-name {
  color: #0b2d3a;
  font-size: 13px;
  font-weight: 780;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.partial-prompt-row.is-disabled .partial-prompt-field-name {
  color: #8aa0ad;
}

.partial-prompt-chevron,
.partial-prompt-disabled-icon {
  position: relative;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  border-radius: 999px;
  background: #d3dde3;
}

.partial-prompt-chevron::before {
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

.partial-prompt-row[open] .partial-prompt-chevron::before {
  top: 8px;
  transform: rotate(225deg);
}

.partial-prompt-disabled-icon::before {
  content: "";
  position: absolute;
  inset: 4px;
  border: 2px solid #7892a0;
  border-radius: 999px;
}

.partial-prompt-disabled-icon::after {
  content: "";
  position: absolute;
  top: 4px;
  left: 10px;
  width: 2px;
  height: 14px;
  background: #7892a0;
  transform: rotate(45deg);
}

.partial-prompt-row-body {
  display: grid;
  gap: 12px;
  padding: 18px;
  background: #fffdf9;
  border-bottom-right-radius: 8px;
  border-bottom-left-radius: 8px;
}

.partial-prompt-message-card {
  padding: 16px;
  border: 1px solid #bdd0cf;
  border-radius: 12px;
  background: #fbfefd;
}

.partial-prompt-message-header {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.partial-prompt-message-title {
  display: inline-flex;
  gap: 12px;
  align-items: center;
  color: #111;
  font-size: 15px;
  font-weight: 760;
}

.partial-prompt-message-number {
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

.partial-prompt-message-chars {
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

.partial-prompt-message-content {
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
  .partial-prompt-config-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>"""

