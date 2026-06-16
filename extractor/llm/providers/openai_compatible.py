from __future__ import annotations

from extractor.llm.errors import LlmError
from extractor.llm.http import post_json
from extractor.llm.providers.ollama import prompt_chars
from extractor.llm.types import LlmRequest, LlmResponse


class OpenAiCompatibleProvider:
    def chat(self, request: LlmRequest) -> LlmResponse:
        config = dict(request.config)
        endpoint = str(config.get("endpoint") or "").rstrip("/")
        if not endpoint:
            raise LlmError("OpenAI-compatible provider requires an endpoint.")
        payload = {
            "model": config.get("model", ""),
            "messages": request.messages,
            "temperature": float(config.get("temperature", 0.1)),
            "top_p": float(config.get("top_p", 0.9)),
        }
        if config.get("num_predict") is not None:
            payload["max_tokens"] = int(config["num_predict"])
        if not config.get("disable_json_format"):
            payload["response_format"] = {"type": "json_object"}

        response_payload = post_json(
            url=f"{endpoint}/chat/completions",
            payload=payload,
            config=config,
            prompt_chars=prompt_chars(request.messages),
        )
        choices = response_payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LlmError("Model returned no choices.")
        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            raise LlmError("Model returned an invalid choice.")
        message = first_choice.get("message", {})
        if not isinstance(message, dict):
            raise LlmError("Model returned an invalid message.")
        return LlmResponse(
            content=str(message.get("content", "") or ""),
            raw=response_payload,
            provider=str(config.get("provider") or "openai_compatible"),
            model=str(config.get("model") or ""),
            finish_reason=str(first_choice.get("finish_reason") or "") or None,
        )
