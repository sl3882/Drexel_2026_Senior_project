from __future__ import annotations

from datetime import datetime
import json
import re

from extractor.reports.highlighted_html.models import HighlightedHtmlDocument
from extractor.reports.highlighted_html.styles import _highlighter_style


def _render_highlighted_document(document: HighlightedHtmlDocument) -> str:
    payload = {
        "title": document.title,
        "source_url": document.source_url,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "fields": [
            {
                "field": field.field,
                "label": field.label,
                "color": field.color,
                "values": [
                    {
                        "value": value.value,
                        "variants": list(value.variants),
                        "source": (
                            {
                                "source_path": value.source.source_path,
                                "source_kind": value.source.source_kind,
                                "block_id": value.source.block_id,
                                "table_id": value.source.table_id,
                                "source_text": value.source.source_text,
                            }
                            if value.source is not None
                            else None
                        ),
                    }
                    for value in field.values
                ],
            }
            for field in document.fields
        ],
    }
    raw_html = _with_utf8_charset(document.raw_html)
    raw_html = _with_highlighter_style(raw_html)
    raw_html = _with_highlighter_loader(raw_html)
    highlighter = _highlighter_markup(payload)
    if re.search(r"</body\s*>", raw_html, flags=re.IGNORECASE):
        return re.sub(
            r"</body\s*>",
            lambda match: highlighter + "\n" + match.group(0),
            raw_html,
            count=1,
            flags=re.IGNORECASE,
        )
    return raw_html + highlighter


def _with_utf8_charset(html: str) -> str:
    utf8_meta = '<meta charset="utf-8">'
    without_old_charset = re.sub(
        r"<meta\b[^>]*(?:charset\s*=|http-equiv\s*=\s*['\"]?content-type)[^>]*>",
        "",
        html,
        flags=re.IGNORECASE,
    )
    if re.search(r"<head\b[^>]*>", without_old_charset, flags=re.IGNORECASE):
        return re.sub(
            r"<head\b[^>]*>",
            lambda match: match.group(0) + "\n" + utf8_meta,
            without_old_charset,
            count=1,
            flags=re.IGNORECASE,
        )
    if re.search(r"<html\b[^>]*>", without_old_charset, flags=re.IGNORECASE):
        return re.sub(
            r"<html\b[^>]*>",
            lambda match: match.group(0) + "\n<head>" + utf8_meta + "</head>",
            without_old_charset,
            count=1,
            flags=re.IGNORECASE,
        )
    return utf8_meta + "\n" + without_old_charset


def _with_highlighter_style(html: str) -> str:
    style = _highlighter_style()
    if re.search(r"</head\s*>", html, flags=re.IGNORECASE):
        return re.sub(
            r"</head\s*>",
            lambda match: style + "\n" + match.group(0),
            html,
            count=1,
            flags=re.IGNORECASE,
        )
    return style + "\n" + html


def _with_highlighter_loader(html: str) -> str:
    loader = _highlighter_loader()
    if re.search(r"<body\b[^>]*>", html, flags=re.IGNORECASE):
        return re.sub(
            r"<body\b[^>]*>",
            lambda match: match.group(0) + "\n" + loader,
            html,
            count=1,
            flags=re.IGNORECASE,
        )
    return loader + "\n" + html


def _highlighter_loader() -> str:
    return """
<div id="extractor-highlighter-loading" aria-live="polite">
  <div class="cf-loading-card">
    <div class="cf-loading-spinner"></div>
    <div class="cf-loading-text">Loading highlights</div>
  </div>
</div>
"""


def _highlighter_markup(payload: dict) -> str:
    payload_json = _safe_json_script_text(json.dumps(payload, ensure_ascii=True))
    return f"""
<script id="extractor-highlighted-data" type="application/json">{payload_json}</script>
<script>
(function () {{
  let payload = {{}};
  try {{
    const dataNode = document.getElementById("extractor-highlighted-data");
    if (!dataNode) throw new Error("Highlighted data payload is missing.");
    payload = JSON.parse(dataNode.textContent || "{{}}");
  }} catch (error) {{
    showHighlighterFailure(error);
    return;
  }}
  const fields = payload.fields || [];
  const hitIndex = new Map();
  const tokens = [];

  fields.forEach((field) => {{
    (field.values || []).forEach((value, valueIndex) => {{
      const source = value.source || {{}};
      (value.variants || []).forEach((variant) => {{
        const text = String(variant || "").trim();
        if (text.length >= 3) {{
          const words = text.match(/[A-Za-z0-9][A-Za-z0-9.$%,-]*/g) || [];
          tokens.push({{
            text,
            lower: text.toLowerCase(),
            words,
            field: field.field,
            label: field.label,
            color: field.color,
            value: value.value,
            valueIndex,
            sourcePath: source.source_path || "",
            sourceKind: source.source_kind || "",
            blockId: source.block_id || "",
            tableId: source.table_id || "",
            sourceText: source.source_text || ""
          }});
        }}
      }});
    }});
  }});
  tokens.sort((a, b) => b.text.length - a.text.length);

  function markerKey(token) {{
    return token.field + "::" + token.valueIndex;
  }}

  function shouldSkip(node) {{
    const parent = node.parentElement;
    if (!parent) return true;
    if (parent.closest("#extractor-highlighter")) return true;
    if (parent.closest(".cf-highlighted-hit")) return true;
    return !!parent.closest("script, style, noscript, template, textarea, input, select, option");
  }}

  function sourceRootsForToken(token) {{
    const exactRoot = exactSourceRoot(token);
    const roots = textSearchRoots();
    const exactIndex = exactRoot ? roots.indexOf(exactRoot) : -1;
    const ranked = [];
    const seen = new Set();

    function addRoot(root, score, distance) {{
      if (!root || seen.has(root)) return;
      seen.add(root);
      ranked.push({{ root, score, distance }});
    }}

    if (exactRoot) addRoot(exactRoot, 1000000, 0);
    roots.forEach((root, index) => {{
      const text = root.textContent || "";
      const sourceScore = sourceTextScore(token, text);
      const tokenScore = tokenTextScore(token, text);
      const distance = exactIndex >= 0 ? Math.abs(index - exactIndex) : index;
      if (sourceScore > 0) {{
        addRoot(root, sourceScore + tokenScore, distance);
      }} else if (tokenScore > 0) {{
        addRoot(root, tokenScore, distance);
      }} else if (exactRoot) {{
        addRoot(root, Math.max(1, 10000 - distance), distance);
      }}
    }});

    ranked.sort((a, b) => b.score - a.score || a.distance - b.distance);
    return ranked.map((item) => item.root);
  }}

  function exactSourceRoot(token) {{
    const selector = String(token.sourcePath || "").trim();
    if (!selector) return null;
    try {{
      return document.querySelector(selector);
    }} catch (error) {{
      return null;
    }}
  }}

  function textSearchRoots() {{
    return Array.from(document.querySelectorAll("p, tr, td, th, li, h1, h2, h3, h4, h5, h6, center"))
      .filter((root) => {{
        if (root.closest("#extractor-highlighter")) return false;
        if (root.closest("script, style, noscript, template")) return false;
        return normalizeForSearch(root.textContent || "").length >= 3;
      }});
  }}

  function tokenTextScore(token, text) {{
    const haystack = normalizeForSearch(text);
    if (!haystack) return 0;
    const direct = normalizeForSearch(token.text || "");
    if (direct && haystack.includes(direct)) return 20000 + direct.length;
    const words = token.words || [];
    if (words.length >= 2 && words.every((word) => haystack.includes(normalizeForSearch(word)))) {{
      return 12000 + words.join(" ").length;
    }}
    return 0;
  }}

  function sourceTextScore(token, text) {{
    const haystack = normalizeForSearch(text);
    const sourceText = normalizeForSearch(token.sourceText || "");
    if (!haystack || !sourceText) return 0;
    if (haystack.includes(sourceText)) return 500000 + sourceText.length;
    let score = 0;
    for (const anchor of sourceTextAnchors(sourceText)) {{
      if (haystack.includes(anchor)) score = Math.max(score, 100000 + anchor.length);
    }}
    return score;
  }}

  function sourceTextAnchors(text) {{
    const words = normalizeForSearch(text).match(/[a-z0-9][a-z0-9.$%,-]*/g) || [];
    if (words.length < 5) return [];
    const anchors = [];
    const first = words.slice(0, Math.min(12, words.length)).join(" ");
    const last = words.slice(Math.max(0, words.length - 12)).join(" ");
    anchors.push(first, last);
    if (words.length > 16) {{
      const middle = Math.floor(words.length / 2);
      anchors.push(words.slice(middle, Math.min(words.length, middle + 12)).join(" "));
    }}
    return anchors.filter((anchor, index) => anchor.length >= 20 && anchors.indexOf(anchor) === index);
  }}

  function normalizeForSearch(value) {{
    return String(value || "")
      .toLowerCase()
      .replace(/[\\s\\u00a0\\u202f]+/g, " ")
      .trim();
  }}

  function regexMatchForToken(token, text, start) {{
    const patterns = [];
    if (token.text.length <= 1600) patterns.push(flexibleTextPattern(token.text));
    if (token.words.length >= 2) {{
      const escaped = token.words.map(escapeRegExp);
      patterns.push(escaped.join(String.raw`[\\s\\S]{{0,28}}`));
    }}
    const slice = text.slice(start);
    for (const pattern of patterns) {{
      if (!pattern) continue;
      const regex = new RegExp(pattern, "i");
      const match = regex.exec(slice);
      if (match) return {{ index: start + match.index, length: match[0].length }};
    }}
    return null;
  }}

  function flexibleTextPattern(text) {{
    let pattern = "";
    let inWhitespace = false;
    for (const char of String(text)) {{
      if (/\\s/.test(char)) {{
        if (!inWhitespace) {{
          pattern += String.raw`[\\s\\u00a0]+`;
          inWhitespace = true;
        }}
      }} else {{
        pattern += escapeRegExp(char);
        inWhitespace = false;
      }}
    }}
    return pattern;
  }}

  function escapeRegExp(value) {{
    const backslash = String.fromCharCode(92);
    const specials = new Set([backslash, ".", "*", "+", "?", "^", "$", "{{", "}}", "(", ")", "|", "[", "]"]);
    return String(value)
      .split("")
      .map((char) => specials.has(char) ? backslash + char : char)
      .join("");
  }}

  function registerHit(token, mark) {{
    const key = markerKey(token);
    if (!hitIndex.has(key)) hitIndex.set(key, mark);
  }}

  function registerContainedHits(matchText, mark) {{
    const lower = String(matchText || "").toLowerCase();
    for (const token of tokens) {{
      const key = markerKey(token);
      if (hitIndex.has(key)) continue;
      if (lower.includes(token.lower)) hitIndex.set(key, mark);
    }}
  }}

  function collectText(root) {{
    const searchRoot = root || document.body || document.documentElement;
    const walker = document.createTreeWalker(searchRoot, NodeFilter.SHOW_TEXT);
    const entries = [];
    let text = "";
    while (walker.nextNode()) {{
      const node = walker.currentNode;
      if (shouldSkip(node)) continue;
      const value = node.nodeValue || "";
      if (!value) continue;
      entries.push({{ node, start: text.length, end: text.length + value.length }});
      text += value;
    }}
    return {{ entries, text }};
  }}

  function firstMatchForToken(token, text) {{
    const match = bestSingleTokenMatch(token, text, 0);
    if (!match) return null;
    const start = match.index;
    const end = match.index + match.length;
    return {{ token, start, end, text: text.slice(start, end), firstMark: null }};
  }}

  function bestSingleTokenMatch(token, text, start) {{
    const lower = text.toLowerCase();
    const index = lower.indexOf(token.lower, start);
    const direct = index >= 0 ? {{ index, length: token.text.length }} : null;
    const regex = regexMatchForToken(token, text, start);
    if (!direct) return regex;
    if (!regex) return direct;
    if (regex.index < direct.index) return regex;
    if (regex.index === direct.index && regex.length > direct.length) return regex;
    return direct;
  }}

  function applyMatches(entries, matches) {{
    for (let entryIndex = entries.length - 1; entryIndex >= 0; entryIndex -= 1) {{
      const entry = entries[entryIndex];
      const segments = matches
        .filter((match) => match.start < entry.end && match.end > entry.start)
        .map((match) => ({{
          match,
          globalStart: Math.max(entry.start, match.start),
          start: Math.max(0, match.start - entry.start),
          end: Math.min(entry.end - entry.start, match.end - entry.start)
        }}))
        .sort((a, b) => a.start - b.start);
      if (!segments.length) continue;
      replaceNodeSegments(entry.node, segments);
    }}
  }}

  function replaceNodeSegments(node, segments) {{
    const text = node.nodeValue || "";
    const fragment = document.createDocumentFragment();
    let cursor = 0;
    for (const segment of segments) {{
      if (segment.start > cursor) {{
        fragment.appendChild(document.createTextNode(text.slice(cursor, segment.start)));
      }}
      const mark = buildMark(segment, text.slice(segment.start, segment.end));
      fragment.appendChild(mark);
      cursor = segment.end;
    }}
    if (cursor < text.length) {{
      fragment.appendChild(document.createTextNode(text.slice(cursor)));
    }}
    node.parentNode.replaceChild(fragment, node);
  }}

  function buildMark(segment, text) {{
    const match = segment.match;
    const mark = document.createElement("mark");
    const background = match.token.color + "33";
    mark.className = "cf-highlighted-hit";
    mark.dataset.cfField = match.token.field;
    mark.dataset.cfValueIndex = String(match.token.valueIndex);
    mark.style.background = background;
    mark.style.borderBottom = "2px solid " + match.token.color;
    mark.textContent = text;
    if (!match.firstMark && segment.globalStart === match.start) {{
      match.firstMark = mark;
      registerHit(match.token, mark);
      registerContainedHits(match.text, mark);
    }}
    return mark;
  }}

  function walk() {{
    for (const token of tokens.filter((item) => item.sourcePath)) {{
      if (hitIndex.has(markerKey(token))) continue;
      for (const root of sourceRootsForToken(token)) {{
        const collected = collectText(root);
        const match = firstMatchForToken(token, collected.text);
        if (!match) continue;
        applyMatches(collected.entries, [match]);
        break;
      }}
    }}
  }}

  async function copyText(value) {{
    const text = String(value || "");
    if (!text) return false;
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      try {{
        await navigator.clipboard.writeText(text);
        return true;
      }} catch (error) {{
        // Fall through to the local-file friendly fallback.
      }}
    }}
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "readonly");
    textarea.style.position = "fixed";
    textarea.style.left = "-9999px";
    textarea.style.top = "0";
    document.body.appendChild(textarea);
    textarea.focus();
    textarea.select();
    let copied = false;
    try {{
      copied = document.execCommand("copy");
    }} catch (error) {{
      copied = false;
    }}
    textarea.remove();
    return copied;
  }}

  function showCopiedState(button, copied) {{
    const original = button.dataset.originalText || button.textContent || "Copy";
    button.dataset.originalText = original;
    button.textContent = copied ? "Copied" : "Failed";
    button.classList.toggle("is-copied", copied);
    window.setTimeout(() => {{
      button.textContent = original;
      button.classList.remove("is-copied");
    }}, 1200);
  }}

  function buildPanel() {{
    const panel = document.createElement("aside");
    panel.id = "extractor-highlighter";
    panel.innerHTML = `
      <div class="cf-panel-header">
        <div class="cf-panel-title">Extraction Highlights</div>
        <button class="cf-panel-toggle" type="button">Hide</button>
      </div>
      <div class="cf-panel-body">
        <p class="cf-source"></p>
        <div class="cf-field-list"></div>
      </div>
    `;
    const source = panel.querySelector(".cf-source");
    source.textContent = payload.title || payload.source_url || "";
    const list = panel.querySelector(".cf-field-list");
    fields.forEach((field) => {{
      const fieldBox = document.createElement("section");
      fieldBox.className = "cf-field";
      const values = field.values || [];
      fieldBox.innerHTML = `
        <div class="cf-field-title">
          <span>${{field.label}}</span>
          <span class="cf-count">${{values.length}}</span>
        </div>
      `;
      values.forEach((value, valueIndex) => {{
        const row = document.createElement("div");
        row.className = "cf-value-row";
        const button = document.createElement("button");
        button.type = "button";
        button.className = "cf-value-button";
        button.style.borderLeftColor = field.color || "#334155";
        button.textContent = value.value;
        button.title = "Go to highlighted source text";
        const key = field.field + "::" + valueIndex;
        if (!hitIndex.has(key)) {{
          button.classList.add("is-missing");
          button.title = "No source-text highlight found";
        }}
        button.addEventListener("click", () => {{
          const target = hitIndex.get(key);
          if (!target) return;
          document.querySelectorAll(".cf-highlighted-hit.is-focused").forEach((node) => node.classList.remove("is-focused"));
          target.classList.add("is-focused");
          target.scrollIntoView({{ behavior: "smooth", block: "center", inline: "nearest" }});
        }});
        const copyButton = document.createElement("button");
        copyButton.type = "button";
        copyButton.className = "cf-copy-button";
        copyButton.textContent = "Copy";
        copyButton.title = "Copy value";
        copyButton.setAttribute("aria-label", "Copy " + value.value);
        copyButton.addEventListener("click", async () => {{
          showCopiedState(copyButton, await copyText(value.value));
        }});
        row.appendChild(button);
        row.appendChild(copyButton);
        fieldBox.appendChild(row);
      }});
      list.appendChild(fieldBox);
    }});
    const toggle = panel.querySelector(".cf-panel-toggle");
    toggle.addEventListener("click", () => {{
      panel.classList.toggle("is-collapsed");
      toggle.textContent = panel.classList.contains("is-collapsed") ? "Show" : "Hide";
    }});
    document.body.appendChild(panel);
  }}

  function ensureLoader() {{
    let loader = document.getElementById("extractor-highlighter-loading");
    if (loader) return loader;
    loader = document.createElement("div");
    loader.id = "extractor-highlighter-loading";
    loader.setAttribute("aria-live", "polite");
    loader.innerHTML = `
      <div class="cf-loading-card">
        <div class="cf-loading-spinner"></div>
        <div>
          <div class="cf-loading-text">Loading highlights</div>
        </div>
      </div>
    `;
    (document.body || document.documentElement).appendChild(loader);
    return loader;
  }}

  function closeLoaderAfterPanelReady() {{
    const panel = document.getElementById("extractor-highlighter");
    if (!panel) throw new Error("Highlight panel did not open.");
    const loader = document.getElementById("extractor-highlighter-loading");
    if (loader) loader.remove();
  }}

  function showHighlighterFailure(error) {{
    const loader = ensureLoader();
    loader.classList.add("is-error");
    const message = error && error.message ? error.message : "Unknown highlighter failure.";
    loader.innerHTML = `
      <div class="cf-loading-card">
        <div class="cf-loading-spinner"></div>
        <div>
          <div class="cf-loading-text">Highlight loading failed</div>
          <div class="cf-loading-detail">${{message}}</div>
        </div>
      </div>
    `;
  }}

  function init() {{
    ensureLoader();
    try {{
      walk();
      buildPanel();
      closeLoaderAfterPanelReady();
    }} catch (error) {{
      showHighlighterFailure(error);
    }}
  }}
  if (document.readyState === "loading") {{
    document.addEventListener("DOMContentLoaded", () => {{
      requestAnimationFrame(() => setTimeout(init, 0));
    }});
  }} else {{
    requestAnimationFrame(() => setTimeout(init, 0));
  }}
}})();
</script>
"""


def _safe_json_script_text(value: str) -> str:
    return (
        value.replace("</", "<\\/")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
