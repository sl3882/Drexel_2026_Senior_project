from __future__ import annotations

from extractor.llm.http import post_json
from extractor.llm.types import LlmRequest, LlmResponse


class OllamaProvider:
    def chat(self, request: LlmRequest) -> LlmResponse:
        config = dict(request.config)
        endpoint = str(config.get("endpoint") or "http://localhost:11434").rstrip("/")
        payload = {
            "model": config.get("model", "qwen3:8b"),
            "messages": request.messages,
            "stream": False,
            "options": _options(config),
        }
        if not config.get("disable_json_format"):
            payload["format"] = "json"
        if config.get("disable_thinking") or messages_disable_thinking(request.messages):
            payload["think"] = False
        elif config.get("think_level"):
            payload["think"] = config["think_level"]
        elif str(config.get("provider", "")).endswith("_local"):
            payload["think"] = False

        response_payload = post_json(
            url=f"{endpoint}/api/chat",
            payload=payload,
            config=config,
            prompt_chars=prompt_chars(request.messages),
        )
        content = str(response_payload.get("message", {}).get("content", "") or "")
        finish_reason = str(
            response_payload.get("done_reason") or response_payload.get("done") or ""
        )
        return LlmResponse(
            content=content,
            raw=response_payload,
            provider=str(config.get("provider") or "ollama"),
            model=str(config.get("model") or ""),
            finish_reason=finish_reason or None,
        )


def _options(config: dict) -> dict:
    options = {
        "temperature": float(config.get("temperature", 0.1)),
        "top_p": float(config.get("top_p", 0.9)),
        "num_ctx": int(config.get("num_ctx", 8192)),
    }
    if config.get("num_predict") is not None:
        options["num_predict"] = int(config["num_predict"])
    return options


def messages_disable_thinking(messages: list[dict[str, str]]) -> bool:
    return any("/no_think" in str(message.get("content", "")) for message in messages)


def prompt_chars(messages: list[dict[str, str]]) -> int:
    return sum(len(str(message.get("content", ""))) for message in messages)
