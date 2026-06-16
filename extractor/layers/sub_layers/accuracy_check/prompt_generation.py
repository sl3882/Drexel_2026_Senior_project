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
from extractor.layers.sub_layers.accuracy_check.excerpt import (
    AccuracyCheckExcerptResult,
)
from extractor.text.value_identity import ordered_distinct_values


@dataclass
class AccuracyCheckPrompt:
    field_name: str
    config: dict
    payload: dict
    messages: list[dict[str, str]]
    llm_config: dict
    prompt_chars: int
    selected_values: tuple[str, ...]
    selected_value_map: dict[str, str] = field(default_factory=dict)
    skipped: bool = False
    skipped_reason: str = ""


@dataclass
class AccuracyCheckPromptBundle:
    prompts: list[AccuracyCheckPrompt] = field(default_factory=list)


class AccuracyCheckPromptGenerationSubLayer(SubLayer):
    def __init__(
        self,
        contexts: list[AccuracyCheckExcerptResult],
        llm_config: dict,
    ) -> None:
        self.contexts = list(contexts)
        self.llm_config = dict(llm_config)

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        prompts = [
            _prompt_from_context(context, self.llm_config)
            for context in self.contexts
        ]
        return SubLayerReport(
            name="Prompt Generation",
            total_duration_ms=elapsed_ms(started_at),
            results=AccuracyCheckPromptBundle(prompts=prompts),
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def build_accuracy_check_prompt(
    context: AccuracyCheckExcerptResult, llm_config: dict
) -> AccuracyCheckPrompt:
    payload = _model_payload(context.payload)
    selected_value_map = _selected_value_map(context.field_name, context.selected_values)
    payload["selected_values"] = [
        {"id": value_id, "value": value}
        for value_id, value in selected_value_map.items()
    ]
    messages = _build_messages(payload)
    prompt_chars = sum(len(message.get("content", "")) for message in messages)
    return AccuracyCheckPrompt(
        field_name=context.field_name,
        config=context.config,
        payload=payload,
        messages=messages,
        llm_config=llm_config,
        prompt_chars=prompt_chars,
        selected_values=tuple(selected_value_map.values()),
        selected_value_map=selected_value_map,
    )


def skipped_accuracy_check_prompt(
    context: AccuracyCheckExcerptResult,
    llm_config: dict,
) -> AccuracyCheckPrompt:
    return AccuracyCheckPrompt(
        field_name=context.field_name,
        config=context.config,
        payload={},
        messages=[],
        llm_config=llm_config,
        prompt_chars=0,
        selected_values=tuple(context.selected_values),
        selected_value_map=_selected_value_map(context.field_name, context.selected_values),
        skipped=True,
        skipped_reason=context.skipped_reason or "No prompt was generated.",
    )


def _model_payload(payload: dict) -> dict:
    return {
        key: value
        for key, value in payload.items()
        if not str(key).startswith("_")
    }


def _selected_value_map(field_name: str, values: tuple[str, ...]) -> dict[str, str]:
    return {
        f"v{index}": str(value)
        for index, value in enumerate(
            ordered_distinct_values(field_name, values), start=1
        )
    }


def _prompt_from_context(
    context: AccuracyCheckExcerptResult,
    llm_config: dict,
) -> AccuracyCheckPrompt:
    if context.skipped:
        return skipped_accuracy_check_prompt(context, llm_config)
    return build_accuracy_check_prompt(context, llm_config)


def _build_messages(payload: dict) -> list[dict[str, str]]:
    system = (
        "/no_think\n"
        "Verify selected values against the excerpt. Return raw valid JSON only. "
        "No markdown. No prose."
    )
    user = (
        "Input:"
        f"{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n"
        "Rules:"
        "Use exactly the input field. "
        "The same schema is used for one selected value or many selected values. "
        "Return exactly one values item for every selected_values id. "
        "Do not add, remove, rename, merge, or duplicate ids. "
        "Judge each id independently against only the provided excerpt. "
        "One invalid value does not make other values invalid. "
        "A value is valid if nearby excerpt context directly supports it, including table rows, security titles, captions, or offering summaries. "
        "Do not copy selected value text. Each decision must be valid or invalid. "
        "Every values item needs a short reason. Top-level reason is one sentence. "
        "JSON object only.\n"
        'Output schema:{"field":"<input field>","values":[{"id":"v1","decision":"valid|invalid","reason":"short sentence"}],"reason":"short sentence"}'
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
