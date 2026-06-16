from __future__ import annotations

from extractor.llm import parsing as _parsing
from extractor.llm.errors import LlmError, LlmResourceLimitError
from extractor.llm.providers.ollama import messages_disable_thinking as _messages_disable_thinking
from extractor.llm.registry import provider_for_config
from extractor.llm.types import LlmRequest

_parse_json_content = _parsing.parse_json_content
_parse_response_envelope = _parsing.parse_response_envelope
_strip_json_content_wrappers = _parsing.strip_json_content_wrappers


def call_model(messages: list[dict[str, str]], config: dict) -> dict:
    config = dict(config)
    response = _call_model_response(messages, config)
    content = response.content
    if (
        not str(content or "").strip()
        and config.get("think_level")
        and not _messages_disable_thinking(messages)
    ):
        retry_config = dict(config)
        retry_config["think_level"] = False
        retry_config["disable_thinking"] = True
        response = _call_model_response(messages, retry_config)
        content = response.content

    if not str(content or "").strip() and not config.get("disable_json_format"):
        retry_config = dict(config)
        retry_config["disable_json_format"] = True
        response = _call_model_response(messages, retry_config)
        content = response.content

    if not str(content or "").strip():
        done_reason = response.finish_reason or response.raw.get("done") or "unknown"
        raise LlmError(f"Model returned empty content. done={done_reason}")

    return _parse_json_content(content)


def _call_model_response(messages: list[dict[str, str]], config: dict):
    provider = provider_for_config(config)
    return provider.chat(LlmRequest(messages=messages, config=config))


def call_local_llm(messages: list[dict[str, str]], config: dict) -> dict:
    return call_model(messages, config)


__all__ = [
    "LlmError",
    "LlmResourceLimitError",
    "call_local_llm",
    "call_model",
]
