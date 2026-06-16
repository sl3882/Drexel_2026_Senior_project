from __future__ import annotations

from html import escape


def render_popup_panel(
    *,
    panel_id: str,
    eyebrow: str,
    title: str,
    body_html: str,
) -> str:
    return f"""<section class="popup-panel-overlay" data-popup-panel="{escape(panel_id)}" hidden>
  <div class="popup-panel" role="dialog" aria-modal="true" aria-label="{escape(title)}">
    <button class="popup-panel-close" type="button" data-popup-close>Close</button>
    <div class="popup-panel-eyebrow">{escape(eyebrow)}</div>
    <h2 class="popup-panel-title">{escape(title)}</h2>
    <div class="popup-panel-rule"></div>
    {body_html}
  </div>
</section>"""


def render_popup_panel_styles() -> str:
    return ""
