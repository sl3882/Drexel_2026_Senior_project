from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any

from extractor.runtime.config import RuntimeConfig
from extractor.state.extraction import latest_core_extraction_view
from extractor.lib.flags import FlagName, FlagStore, FlagType, make_flag
from extractor.lib.flow_manager import SubLayer
from extractor.text.normalization import normalize_spaces
from extractor.llm.client import call_local_llm
from extractor.llm.retry import (
    ModelTechnicalFailure,
    run_model_task_with_technical_retries,
)
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer


@dataclass(frozen=True)
class GoverningLawCodeMatch:
    jurisdiction: str
    code: str


@dataclass
class GoverningLawMappingPrompt:
    governing_law_text: str
    known_jurisdictions: list[str]
    messages: list[dict[str, str]]
    payload: dict
    prompt_chars: int


@dataclass
class GoverningLawMappingModelResponse:
    classification: str = ""
    jurisdictions: list[str] = field(default_factory=list)
    reason: str = ""
    raw_response: dict = field(default_factory=dict)
    model: str = ""
    failed: bool = False
    verified: bool = False
    attempts: int = 0


@dataclass
class GoverningLawMappingRecord:
    governing_law_text: str
    prompt: GoverningLawMappingPrompt | None = None
    model_response: GoverningLawMappingModelResponse | None = None
    matches: list[GoverningLawCodeMatch] = field(default_factory=list)
    unknown_jurisdictions: list[str] = field(default_factory=list)

    @property
    def known_jurisdictions(self) -> list[str]:
        return [match.jurisdiction for match in self.matches]

    @property
    def jurisdiction_codes(self) -> list[str]:
        codes: list[str] = []
        for match in self.matches:
            if match.code not in codes:
                codes.append(match.code)
        return codes

    @property
    def model_failed(self) -> bool:
        return bool(self.model_response is not None and self.model_response.failed)

    @property
    def model_verified(self) -> bool:
        return bool(
            self.model_response is not None
            and self.model_response.verified
            and not self.model_response.failed
        )

    @property
    def unverified(self) -> bool:
        return bool(self.matches) and not self.model_verified and not self.model_failed

    @property
    def completed(self) -> bool:
        return bool(self.governing_law_text) and not self.model_failed

    @property
    def status(self) -> str:
        if self.model_failed:
            return "technical_failure"
        if self.unknown_jurisdictions:
            return "unmapped_jurisdictions_found"
        if self.unverified:
            return "unverified_mapping"
        if self.matches:
            return "mapped"
        if self.governing_law_text:
            return "no_jurisdictions_found"
        return "not_applicable"


@dataclass
class GoverningLawMappingResult:
    records: list[GoverningLawMappingRecord] = field(default_factory=list)

    @property
    def mapped(self) -> bool:
        return bool(self.records) and all(record.status == "mapped" for record in self.records)

    @property
    def unverified(self) -> bool:
        return any(record.unverified for record in self.records)

    @property
    def completed(self) -> bool:
        return self.mapped


class GoverningLawMappingSubLayer(SubLayer):
    name = "Governing Law Mapping"

    def __init__(self, runtime_config: RuntimeConfig) -> None:
        self.runtime_config = runtime_config

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        result = map_governing_law_jurisdictions(
            single_extraction_report,
            flag_store,
            self.runtime_config,
        )
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=result,
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def map_governing_law_jurisdictions(
    single_extraction_report: SingleExtractionReport,
    flag_store: FlagStore,
    runtime_config: RuntimeConfig,
) -> GoverningLawMappingResult:
    config = runtime_config.reference_mapping_configs.get("governing_law", {"version": 1})
    llm_config = runtime_config.llm_config
    core_extraction = latest_core_extraction_view(single_extraction_report)
    records = list(getattr(core_extraction.resolved_bundle, "records", []) or [])
    mapped_records: list[GoverningLawMappingRecord] = []
    for record in records:
        governing_law_text = _governing_law_text_for_mapping(record)
        if not governing_law_text:
            continue
        known_from_text = _known_jurisdictions_from_text(governing_law_text, config)
        if not llm_config:
            prompt = None
            model_response = _deterministic_governing_law_response(
                known_from_text,
                llm_config,
            )
        else:
            prompt = build_governing_law_mapping_prompt(governing_law_text, config)
            model_response = run_governing_law_mapping_model(prompt, llm_config)
        matches, unknown_jurisdictions = _governing_law_mapping_from_jurisdictions(
            model_response.jurisdictions,
            config,
        )
        mapped = GoverningLawMappingRecord(
            governing_law_text=governing_law_text,
            prompt=prompt,
            model_response=model_response,
            matches=matches,
            unknown_jurisdictions=unknown_jurisdictions,
        )
        _store_mapping_flags(mapped, flag_store)
        mapped_records.append(mapped)
    return GoverningLawMappingResult(records=mapped_records)


def _governing_law_text_for_mapping(record) -> str:
    values = [
        normalize_spaces(str(value))
        for value in list(getattr(record.governing_law, "values", []) or [])
        if normalize_spaces(str(value))
    ]
    if values:
        return normalize_spaces(" ".join(values))
    return normalize_spaces(getattr(record.governing_law, "text", "") or "")


def build_governing_law_mapping_prompt(
    governing_law_text: str,
    config: dict,
) -> GoverningLawMappingPrompt:
    mapping = _jurisdiction_mapping(config)
    known_jurisdictions = list(mapping)
    payload = {
        "task": (
            "Classify the clause and extract only governing-law jurisdictions. Known "
            "examples show the kind of references to extract, but other concrete "
            "jurisdictions may also be returned. Return the state, province, country, "
            "or legal system whose law governs the document, notes, securities, "
            "collateral, subordination, or related rights. Do not return courts, venues, "
            "trustees, agents, offices, addresses, places of payment, parties, document "
            "names, or generic legal phrases. Return exact wording from the text. "
            "Do not return mapped codes, generic words, or legal conclusions. "
            "Always include reason as one short sentence."
        ),
        "classification_values": ["governing_law", "choice_of_law", "other"],
        "known_examples": known_jurisdictions,
        "required_json_keys": ["classification", "jurisdictions", "reason"],
        "text": governing_law_text,
    }
    messages = [
        {
            "role": "system",
            "content": "/no_think\nClassify clause and extract jurisdictions. Return JSON only.",
        },
        {
            "role": "user",
            "content": (
                "Input:"
                f"{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n"
                'Output schema:{"classification":"governing_law","jurisdictions":["exact jurisdiction text"],"reason":"short sentence"}'
            ),
        },
    ]
    return GoverningLawMappingPrompt(
        governing_law_text=governing_law_text,
        known_jurisdictions=known_jurisdictions,
        messages=messages,
        payload=payload,
        prompt_chars=sum(len(message["content"]) for message in messages),
    )


def run_governing_law_mapping_model(
    prompt: GoverningLawMappingPrompt,
    llm_config: dict,
) -> GoverningLawMappingModelResponse:
    if not prompt.governing_law_text:
        return GoverningLawMappingModelResponse(reason="No governing law text was available.")
    model = str(llm_config.get("model", ""))
    try:
        retry_result = run_model_task_with_technical_retries(
            lambda: _call_and_parse_governing_law_mapping(prompt, llm_config, model),
            llm_config,
        )
        response = retry_result.value
        response.attempts = retry_result.attempts
        return response
    except KeyboardInterrupt:
        raise
    except ModelTechnicalFailure as exc:
        return GoverningLawMappingModelResponse(
            reason=_technical_failure_message(str(exc), exc.attempts),
            model=model,
            failed=True,
            attempts=exc.attempts,
        )


def _call_and_parse_governing_law_mapping(
    prompt: GoverningLawMappingPrompt,
    llm_config: dict,
    model: str,
) -> GoverningLawMappingModelResponse:
    raw = call_local_llm(prompt.messages, llm_config)
    return _response_from_model(raw, model)


def _technical_failure_message(message: str, attempts: int) -> str:
    base = message or "Configured model did not return a valid response."
    return f"{base} Attempts: {attempts}."


def _response_from_model(
    raw: dict,
    model: str,
) -> GoverningLawMappingModelResponse:
    parsed = parse_governing_law_mapping_response(raw)
    return GoverningLawMappingModelResponse(
        classification=parsed.classification,
        jurisdictions=parsed.jurisdictions,
        reason=parsed.reason,
        raw_response=raw,
        model=model,
        verified=True,
    )


@dataclass(frozen=True)
class ParsedGoverningLawMappingResponse:
    classification: str
    jurisdictions: list[str]
    reason: str


def parse_governing_law_mapping_response(
    raw: dict[str, Any],
) -> ParsedGoverningLawMappingResponse:
    if not isinstance(raw, dict):
        raise ValueError("Governing law mapping response must be a JSON object.")
    classification = normalize_spaces(str(raw.get("classification") or ""))
    if classification not in {"governing_law", "choice_of_law", "other"}:
        raise ValueError("Governing law mapping response has invalid classification.")
    if "jurisdictions" not in raw:
        raise ValueError("Governing law mapping response requires jurisdictions.")
    reason = _clean_reason(raw.get("reason"))
    if not reason:
        raise ValueError("Governing law mapping response requires a reason.")
    return ParsedGoverningLawMappingResponse(
        classification=classification,
        jurisdictions=_clean_jurisdiction_list(raw.get("jurisdictions")),
        reason=reason,
    )


def _clean_reason(value) -> str:
    reason = normalize_spaces(str(value or ""))
    if reason == "short sentence":
        return ""
    return reason


def _clean_jurisdiction_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned: list[str] = []
    for item in value:
        text = normalize_spaces(str(item or ""))
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _governing_law_mapping_from_jurisdictions(
    jurisdictions: list[str],
    config: dict,
) -> tuple[list[GoverningLawCodeMatch], list[str]]:
    matches: list[GoverningLawCodeMatch] = []
    unknown_jurisdictions: list[str] = []
    mapping = _jurisdiction_mapping(config)
    for jurisdiction in jurisdictions:
        known_jurisdiction = _known_jurisdiction_for(jurisdiction, list(mapping))
        if known_jurisdiction:
            code = mapping.get(known_jurisdiction)
            if code and known_jurisdiction not in [match.jurisdiction for match in matches]:
                matches.append(GoverningLawCodeMatch(jurisdiction=known_jurisdiction, code=code))
        elif jurisdiction not in unknown_jurisdictions:
            unknown_jurisdictions.append(jurisdiction)
    return matches, unknown_jurisdictions


def _known_jurisdictions_from_text(text: str, config: dict) -> list[str]:
    normalized_text = f" {normalize_spaces(text).casefold()} "
    mapping = _jurisdiction_mapping(config)
    found: list[str] = []
    seen_codes: set[str] = set()
    for jurisdiction, code in sorted(
        mapping.items(),
        key=lambda item: len(item[0]),
        reverse=True,
    ):
        normalized_jurisdiction = normalize_spaces(jurisdiction).casefold()
        if not normalized_jurisdiction:
            continue
        if normalized_jurisdiction not in normalized_text:
            continue
        if code in seen_codes:
            continue
        seen_codes.add(code)
        found.append(jurisdiction)
    return found


def _deterministic_governing_law_response(
    jurisdictions: list[str],
    llm_config: dict,
) -> GoverningLawMappingModelResponse:
    return GoverningLawMappingModelResponse(
        classification="governing_law",
        jurisdictions=list(jurisdictions),
        reason="Configured jurisdiction text was found directly in the governing law clause.",
        model=f"{str(llm_config.get('model', '') or 'model')} (not requested)",
        verified=False,
    )


def _known_jurisdiction_for(jurisdiction: str, known_jurisdictions: list[str]) -> str | None:
    normalized_jurisdiction = jurisdiction.casefold()
    for known_jurisdiction in known_jurisdictions:
        if normalized_jurisdiction == known_jurisdiction.casefold():
            return known_jurisdiction
    for known_jurisdiction in known_jurisdictions:
        if known_jurisdiction.casefold() in normalized_jurisdiction:
            return known_jurisdiction
    return None


def _jurisdiction_mapping(config: dict) -> dict[str, str]:
    mapping = config.get("location_mapping", {})
    if not isinstance(mapping, dict):
        return {}
    return {
        str(jurisdiction): str(code)
        for jurisdiction, code in mapping.items()
        if isinstance(jurisdiction, str) and isinstance(code, str)
    }


def _store_mapping_flags(
    record: GoverningLawMappingRecord,
    flag_store: FlagStore,
) -> None:
    model_response = record.model_response
    if model_response is not None and model_response.failed:
        flag_store.append_general(
            make_flag(
                name=FlagName.TECHNICAL_FAILURE,
                label="Technical failure on Reference Mapping",
                message=model_response.reason
                or "Governing law mapping had a technical failure.",
                flag_type=FlagType.MANUAL_REVIEW,
                source_step="Governing Law Mapping",
                details={
                    "mapping": "governing_law",
                    "attempts": model_response.attempts,
                },
            )
        )
        flag_store.append(
            "governing_law",
            make_flag(
                name=FlagName.GOVERNING_LAW_MAPPING_MODEL_FAILED,
                label="Governing law mapping model failed",
                message=model_response.reason
                or "The model did not return a valid governing law mapping response.",
                flag_type=FlagType.WARNING,
                source_step="Governing Law Mapping",
                details={"field": "governing_law"},
            ),
        )
    if record.unverified:
        flag_store.append(
            "governing_law",
            make_flag(
                name=FlagName.REFERENCE_MAPPING_UNVERIFIED,
                label="Reference mapping not model verified",
                message=(
                    "Reference mapping found configured governing-law value(s), but "
                    "no model selected or verified them."
                ),
                flag_type=FlagType.MANUAL_REVIEW,
                source_step="Governing Law Mapping",
                details={
                    "field": "governing_law",
                    "mapping": "governing_law_mapping",
                    "values": record.known_jurisdictions,
                },
            ),
        )
    if record.unknown_jurisdictions:
        flag_store.append(
            "governing_law",
            make_flag(
                name=FlagName.GOVERNING_LAW_UNMAPPED_JURISDICTIONS,
                label="Unmapped governing law jurisdictions",
                message="The governing law text contains jurisdictions with no configured mapping.",
                flag_type=FlagType.WARNING,
                source_step="Governing Law Mapping",
                details={
                    "field": "governing_law",
                    "jurisdictions": record.unknown_jurisdictions,
                },
            ),
        )
