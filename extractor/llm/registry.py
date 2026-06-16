from __future__ import annotations

from extractor.llm.errors import LlmError
from extractor.llm.providers.ollama import OllamaProvider
from extractor.llm.providers.openai_compatible import OpenAiCompatibleProvider
from extractor.llm.types import LlmProvider


def provider_for_config(config: dict) -> LlmProvider:
    provider_type = provider_type_from_config(config)
    if provider_type == "ollama":
        return OllamaProvider()
    if provider_type == "openai_compatible":
        return OpenAiCompatibleProvider()
    raise LlmError(f'Unsupported LLM provider type "{provider_type}".')


def provider_type_from_config(config: dict) -> str:
    explicit_type = str(config.get("type") or "").strip()
    if explicit_type:
        return explicit_type
    provider_name = str(config.get("provider") or "").strip().casefold()
    if provider_name.startswith("ollama") or provider_name.endswith("_local"):
        return "ollama"
    return "ollama"
