from __future__ import annotations

from dataclasses import dataclass, field
import json

from extractor.lib.flags import FlagStore
from extractor.lib.flow_manager import SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.partial_search.excerpt import (
    ExcerptResult,
)


@dataclass
class PromptGenerationResult:
    field_name: str
    config: dict
    payload: dict
    messages: list[dict[str, str]]
    llm_config: dict
    prompt_chars: int
    skipped: bool = False
    skipped_reason: str = ""


@dataclass
class PromptGenerationBundle:
    prompts: list[PromptGenerationResult] = field(default_factory=list)


class PromptGenerationSubLayer(SubLayer):
    def __init__(self, contexts: list[ExcerptResult], llm_config: dict) -> None:
        self.contexts = list(contexts)
        self.llm_config = dict(llm_config)

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        prompts = [
            skipped_partial_search_prompt(context, self.llm_config)
            if context.skipped
            else build_partial_search_prompt(context, self.llm_config)
            for context in self.contexts
        ]
        return SubLayerReport(
            name="Prompt Generation",
            total_duration_ms=elapsed_ms(started_at),
            results=PromptGenerationBundle(prompts=prompts),
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def build_partial_search_prompt(
    context: ExcerptResult,
    llm_config: dict,
) -> PromptGenerationResult:
    payload = _model_payload(context.payload)
    messages = _build_messages(payload)
    prompt_chars = sum(len(message.get("content", "")) for message in messages)
    return PromptGenerationResult(
        field_name=context.field_name,
        config=context.config,
        payload=payload,
        messages=messages,
        llm_config=llm_config,
        prompt_chars=prompt_chars,
    )


def skipped_partial_search_prompt(
    context: ExcerptResult,
    llm_config: dict,
) -> PromptGenerationResult:
    return PromptGenerationResult(
        field_name=context.field_name,
        config=context.config,
        payload={},
        messages=[],
        llm_config=llm_config,
        prompt_chars=0,
        skipped=True,
        skipped_reason=context.skipped_reason or "No prompt was generated.",
    )


def _model_payload(payload: dict) -> dict:
    return {
        key: value for key, value in payload.items() if not str(key).startswith("_")
    }


def _build_messages(payload: dict) -> list[dict[str, str]]:
    system = (
        "/no_think\n"
        "Extract values from excerpt or return absent. Return raw valid JSON only. "
        "No markdown. No prose."
    )
    user = (
        "Input:"
        f"{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n"
        "Rules:"
        "Use exactly the input field. If data exists, values must contain exact text "
        "from the excerpt. Do not infer, normalize, convert, or rewrite values. "
        "If absent, values must be empty. decision must be "
        "data_exists or absent. reason is one short sentence. JSON object only.\n"
        'Output schema:{"field":"<input field>","decision":"data_exists|absent","values":[],"reason":"short sentence"}'
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
