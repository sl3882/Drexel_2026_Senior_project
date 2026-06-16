from __future__ import annotations


def _highlighter_style() -> str:
    return """
<style>
  #extractor-highlighter-loading {{
    position: fixed;
    inset: 0;
    z-index: 2147483646;
    display: grid;
    place-items: center;
    background: rgba(0, 0, 0, 0.32);
    font-family: Arial, Helvetica, sans-serif;
  }}
  .cf-loading-card {{
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 14px 18px;
    color: #f8fafc;
    background: rgba(15, 23, 42, 0.86);
    border: 1px solid rgba(255, 255, 255, 0.2);
    border-radius: 12px;
    box-shadow: 0 20px 55px rgba(0, 0, 0, 0.35);
  }}
  .cf-loading-spinner {{
    width: 22px;
    height: 22px;
    border-radius: 999px;
    border: 3px solid rgba(255, 255, 255, 0.28);
    border-top-color: #ffffff;
    animation: cf-spin 0.82s linear infinite;
  }}
  .cf-loading-text {{
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }}
  .cf-loading-detail {{
    margin-top: 4px;
    color: rgba(248, 250, 252, 0.78);
    font-size: 12px;
    letter-spacing: 0;
    text-transform: none;
  }}
  #extractor-highlighter-loading.is-error .cf-loading-card {{
    align-items: flex-start;
    max-width: min(520px, calc(100vw - 36px));
    background: rgba(127, 29, 29, 0.94);
  }}
  #extractor-highlighter-loading.is-error .cf-loading-spinner {{
    display: none;
  }}
  @keyframes cf-spin {{
    to {{ transform: rotate(360deg); }}
  }}
  #extractor-highlighter {{
    position: fixed;
    top: 18px;
    right: 18px;
    z-index: 2147483647;
    width: min(360px, calc(100vw - 36px));
    max-height: calc(100vh - 36px);
    overflow: auto;
    font-family: Arial, Helvetica, sans-serif;
    color: #0f172a;
    background: rgba(255, 252, 246, 0.98);
    border: 1px solid #cbd5e1;
    border-radius: 12px;
    box-shadow: 0 18px 45px rgba(15, 23, 42, 0.22);
  }}
  #extractor-highlighter * {{ box-sizing: border-box; }}
  .cf-panel-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 14px;
    background: #102a33;
    color: #fff;
    border-radius: 11px 11px 0 0;
  }}
  .cf-panel-title {{
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }}
  .cf-panel-toggle {{
    border: 1px solid rgba(255,255,255,0.45);
    background: rgba(255,255,255,0.12);
    color: #fff;
    border-radius: 999px;
    padding: 5px 9px;
    cursor: pointer;
    font-size: 12px;
  }}
  .cf-panel-body {{ padding: 12px; }}
  .cf-source {{
    margin: 0 0 10px;
    color: #64748b;
    font-size: 12px;
    line-height: 1.35;
    word-break: break-word;
  }}
  .cf-field {{
    border: 1px solid #d8e1e8;
    border-radius: 10px;
    background: #fff;
    margin-bottom: 9px;
    overflow: hidden;
  }}
  .cf-field-title {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    background: #f1f5f9;
  }}
  .cf-count {{
    min-width: 24px;
    text-align: center;
    border-radius: 999px;
    padding: 2px 7px;
    font-size: 11px;
    background: #e2e8f0;
  }}
  .cf-value-button {{
    display: block;
    flex: 1 1 auto;
    min-width: 0;
    width: 100%;
    padding: 8px 10px;
    border: 1px solid #cbd5e1;
    border-left-width: 5px;
    border-radius: 8px;
    background: #fff;
    color: #111827;
    text-align: left;
    cursor: pointer;
    font-size: 12px;
    line-height: 1.35;
  }}
  .cf-value-button:hover {{ background: #f8fafc; transform: translateX(1px); }}
  .cf-value-button.is-missing {{ opacity: 0.62; cursor: default; }}
  .cf-value-row {{
    display: flex;
    align-items: stretch;
    gap: 6px;
    margin: 8px;
  }}
  .cf-copy-button {{
    flex: 0 0 auto;
    min-width: 52px;
    padding: 0 9px;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    background: #f8fafc;
    color: #334155;
    cursor: pointer;
    font-size: 11px;
    font-weight: 700;
    line-height: 1;
  }}
  .cf-copy-button:hover {{ background: #eef4f8; color: #0f172a; }}
  .cf-copy-button.is-copied {{
    border-color: #94d3b6;
    background: #ecfdf5;
    color: #047857;
  }}
  .cf-highlighted-hit {{
    padding: 0 2px;
    border-radius: 3px;
    box-shadow: 0 0 0 1px rgba(15, 23, 42, 0.1);
  }}
  .cf-highlighted-hit.is-focused {{
    outline: 3px solid #0f172a;
    outline-offset: 2px;
  }}
  #extractor-highlighter.is-collapsed .cf-panel-body {{ display: none; }}
  #extractor-highlighter.is-collapsed {{ width: auto; }}
</style>
""".replace("{{", "{").replace("}}", "}")
