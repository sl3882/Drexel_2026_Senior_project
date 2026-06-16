from __future__ import annotations

import json
import re

from extractor.llm.errors import LlmError


def parse_response_envelope(raw: str) -> dict:
    try:
        response_payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LlmError("Model returned a malformed response envelope.") from exc
    if not isinstance(response_payload, dict):
        raise LlmError("Model returned a non-object response envelope.")
    return response_payload


def parse_json_content(content: str) -> dict:
    content = strip_json_content_wrappers(content)
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LlmError("Model did not return valid JSON content.") from exc
    if not isinstance(parsed, dict):
        raise LlmError("Model JSON content must be an object.")
    return parsed


def strip_json_content_wrappers(content: str) -> str:
    text = str(content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text).strip()
    if text.startswith("{") and text.endswith("}"):
        return text
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start : end + 1]
    return text
