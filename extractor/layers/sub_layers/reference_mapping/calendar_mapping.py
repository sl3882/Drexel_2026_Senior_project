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
class CalendarCodeMatch:
    location: str
    code: str


@dataclass
class CalendarMappingRecord:
    business_day_text: str
    prompt: "CalendarMappingPrompt | None" = None
    model_response: "CalendarMappingModelResponse | None" = None
    matches: list[CalendarCodeMatch] = field(default_factory=list)
    unknown_locations: list[str] = field(default_factory=list)

    @property
    def mapped_locations(self) -> list[str]:
        return [match.location for match in self.matches]

    @property
    def calendar_codes(self) -> list[str]:
        codes: list[str] = []
        for match in self.matches:
            if match.code not in codes:
                codes.append(match.code)
        return codes

    @property
    def mapped(self) -> bool:
        return (
            not self.model_failed
            and self.model_verified
            and bool(self.matches)
            and not self.unknown_locations
        )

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
    def model_failed(self) -> bool:
        return bool(self.model_response is not None and self.model_response.failed)

    @property
    def status(self) -> str:
        if self.model_failed:
            return "technical_failure"
        if self.unknown_locations:
            return "unmapped_locations_found"
        if self.unverified:
            return "unverified_mapping"
        if self.matches:
            return "mapped"
        return "no_locations_found"


@dataclass
class CalendarMappingPrompt:
    business_day_text: str
    known_calendar_locations: list[str]
    messages: list[dict[str, str]]
    payload: dict
    prompt_chars: int


@dataclass
class CalendarMappingModelResponse:
    locations: list[str] = field(default_factory=list)
    reason: str = ""
    raw_response: dict = field(default_factory=dict)
    model: str = ""
    failed: bool = False
    verified: bool = False
    attempts: int = 0


@dataclass
class CalendarMappingResult:
    records: list[CalendarMappingRecord] = field(default_factory=list)

    @property
    def mapped(self) -> bool:
        return bool(self.records) and all(record.mapped for record in self.records)

    @property
    def unverified(self) -> bool:
        return any(record.unverified for record in self.records)

    @property
    def completed(self) -> bool:
        return bool(self.records) and all(
            record.business_day_text
            and not (
                record.model_response is not None
                and record.model_response.failed
            )
            for record in self.records
        )


class CalendarMappingSubLayer(SubLayer):
    name = "Calendar Mapping"

    def __init__(self, runtime_config: RuntimeConfig) -> None:
        self.runtime_config = runtime_config

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        result = map_business_day_calendars(
            single_extraction_report,
            flag_store,
            self.runtime_config,
        )
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=result,
            _extraction_status=(
                ExtractionStatus.SUCCESS
                if result.completed
                else ExtractionStatus.UNRECOVERABLE_FAILURE
            ),
        )


def map_business_day_calendars(
    single_extraction_report: SingleExtractionReport,
    flag_store: FlagStore,
    runtime_config: RuntimeConfig,
) -> CalendarMappingResult:
    config = runtime_config.reference_mapping_configs.get("calendar", {"version": 1})
    llm_config = runtime_config.llm_config
    core_extraction = latest_core_extraction_view(single_extraction_report)
    records = list(getattr(core_extraction.resolved_bundle, "records", []) or [])
    mapped_records: list[CalendarMappingRecord] = []
    for record in records:
        business_day_text = normalize_spaces(
            getattr(record.business_day_text, "text", "") or ""
        )
        known_from_text = _known_locations_from_text(business_day_text, config)
        if not llm_config:
            prompt = None
            model_response = _deterministic_calendar_mapping_response(
                known_from_text,
                llm_config,
            )
        else:
            prompt = build_calendar_mapping_prompt(business_day_text, config)
            model_response = run_calendar_mapping_model(prompt, llm_config)
        matches, unknown_locations = _calendar_mapping_from_locations(
            model_response.locations,
            config,
        )
        mapped = CalendarMappingRecord(
            business_day_text=business_day_text,
            prompt=prompt,
            model_response=model_response,
            matches=matches,
            unknown_locations=unknown_locations,
        )
        _store_mapping_flags(mapped, flag_store)
        mapped_records.append(mapped)
    return CalendarMappingResult(records=mapped_records)


def build_calendar_mapping_prompt(
    business_day_text: str,
    config: dict,
) -> CalendarMappingPrompt:
    mapping = _location_mapping(config)
    known_calendar_locations = list(mapping)
    payload = {
        "task": (
            "Extract only concrete calendar locations or payment systems from the text. "
            "Known examples show the kind of references to extract, but other concrete "
            "locations may also be returned. Do not return offices, trustees, agents, "
            "corporate trust offices, addresses, generic place of payment references, "
            "document parties, or document sections. Return exact wording from the text. "
            "Do not return mapped codes, generic words, or legal conclusions. "
            "Always include reason as one short sentence."
        ),
        "known_examples": known_calendar_locations,
        "required_json_keys": ["locations", "reason"],
        "text": business_day_text,
    }
    messages = [
        {
            "role": "system",
            "content": "/no_think\nExtract calendar places. Return JSON only.",
        },
        {
            "role": "user",
            "content": (
                "Input:"
                f"{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n"
                'Output schema:{"locations":["exact place text"],"reason":"short sentence"}'
            ),
        },
    ]
    return CalendarMappingPrompt(
        business_day_text=business_day_text,
        known_calendar_locations=known_calendar_locations,
        messages=messages,
        payload=payload,
        prompt_chars=sum(len(message["content"]) for message in messages),
    )


def run_calendar_mapping_model(
    prompt: CalendarMappingPrompt,
    llm_config: dict,
) -> CalendarMappingModelResponse:
    if not prompt.business_day_text:
        return CalendarMappingModelResponse(reason="No Business Day text was available.")
    model = str(llm_config.get("model", ""))
    try:
        retry_result = run_model_task_with_technical_retries(
            lambda: _call_and_parse_calendar_mapping(prompt, llm_config, model),
            llm_config,
        )
        response = retry_result.value
        response.attempts = retry_result.attempts
        return response
    except KeyboardInterrupt:
        raise
    except ModelTechnicalFailure as exc:
        return CalendarMappingModelResponse(
            reason=_technical_failure_message(str(exc), exc.attempts),
            model=model,
            failed=True,
            attempts=exc.attempts,
        )


def _call_and_parse_calendar_mapping(
    prompt: CalendarMappingPrompt,
    llm_config: dict,
    model: str,
) -> CalendarMappingModelResponse:
    raw = call_local_llm(prompt.messages, llm_config)
    return _response_from_model(raw, prompt, model)


def _technical_failure_message(message: str, attempts: int) -> str:
    base = message or "Configured model did not return a valid response."
    return f"{base} Attempts: {attempts}."


def _response_from_model(
    raw: dict,
    prompt: CalendarMappingPrompt,
    model: str,
) -> CalendarMappingModelResponse:
    parsed = parse_calendar_mapping_response(raw)
    return CalendarMappingModelResponse(
        locations=[
            location
            for location in parsed.locations
            if not _is_generic_location_phrase(location)
        ],
        reason=parsed.reason,
        raw_response=raw,
        model=model,
        verified=True,
    )


@dataclass(frozen=True)
class ParsedCalendarMappingResponse:
    locations: list[str]
    reason: str


def parse_calendar_mapping_response(
    raw: dict[str, Any],
) -> ParsedCalendarMappingResponse:
    if not isinstance(raw, dict):
        raise ValueError("Calendar mapping response must be a JSON object.")
    if "locations" not in raw:
        raise ValueError("Calendar mapping response requires locations.")
    locations = _clean_location_list(raw.get("locations"))
    reason = _clean_reason(raw.get("reason"))
    if not reason:
        raise ValueError("Calendar mapping response requires a reason.")
    return ParsedCalendarMappingResponse(locations=locations, reason=reason)


def _clean_reason(value) -> str:
    reason = normalize_spaces(str(value or ""))
    if reason == "short sentence":
        return ""
    return reason


def _clean_location_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned: list[str] = []
    for item in value:
        text = normalize_spaces(str(item or ""))
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _known_location_for(location: str, known_locations: list[str]) -> str | None:
    normalized_location = location.casefold()
    for known_location in known_locations:
        normalized_known = known_location.casefold()
        if normalized_location == normalized_known:
            return known_location
    for known_location in known_locations:
        normalized_known = known_location.casefold()
        if normalized_known in normalized_location:
            return known_location
    return None


def _known_locations_from_text(text: str, config: dict) -> list[str]:
    normalized_text = normalize_spaces(text).casefold()
    found: list[str] = []
    seen_codes: set[str] = set()
    for location, code in _location_mapping(config).items():
        normalized_location = normalize_spaces(location).casefold()
        if not normalized_location or normalized_location not in normalized_text:
            continue
        if code in seen_codes:
            continue
        seen_codes.add(code)
        found.append(location)
    return found


def _deterministic_calendar_mapping_response(
    locations: list[str],
    llm_config: dict,
) -> CalendarMappingModelResponse:
    return CalendarMappingModelResponse(
        locations=list(locations),
        reason="Configured calendar location text was found directly in the Business Day clause.",
        model=f"{str(llm_config.get('model', '') or 'model')} (not requested)",
        verified=False,
    )


def _calendar_mapping_from_locations(
    locations: list[str],
    config: dict,
) -> tuple[list[CalendarCodeMatch], list[str]]:
    matches: list[CalendarCodeMatch] = []
    unknown_locations: list[str] = []
    mapping = _location_mapping(config)
    for location in locations:
        known_location = _known_location_for(location, list(mapping))
        if known_location:
            code = mapping.get(known_location)
            if code and known_location not in [match.location for match in matches]:
                matches.append(CalendarCodeMatch(location=known_location, code=code))
        elif location not in unknown_locations:
            unknown_locations.append(location)
    return matches, unknown_locations


def _location_mapping(config: dict) -> dict[str, str]:
    mapping = config.get("location_mapping", {})
    if not isinstance(mapping, dict):
        return {}
    return {
        str(location): str(code)
        for location, code in mapping.items()
        if isinstance(location, str) and isinstance(code, str)
    }


def _is_generic_location_phrase(location: str) -> bool:
    normalized = location.casefold()
    blocked_phrases = (
        "place of payment",
        "corporate trust office",
        "trust office",
        "office of",
        "trustee",
        "paying agent",
        "registrar",
        "depositary",
        "depository",
        "indenture",
        "note",
        "notes",
        "securities",
    )
    return any(phrase in normalized for phrase in blocked_phrases)


def _store_mapping_flags(
    record: CalendarMappingRecord,
    flag_store: FlagStore,
) -> None:
    if not record.business_day_text:
        flag_store.append(
            "business_day_text",
            make_flag(
                name=FlagName.CALENDAR_BUSINESS_DAY_MISSING,
                label="Calendar text missing",
                message="Calendar mapping could not run because Business Day text is missing.",
                flag_type=FlagType.MANUAL_REVIEW,
                source_step="Calendar Mapping",
                details={"field": "business_day_text"},
            ),
        )
        return
    model_response = record.model_response
    if model_response is not None and model_response.failed:
        flag_store.append_general(
            make_flag(
                name=FlagName.TECHNICAL_FAILURE,
                label="Technical failure on Reference Mapping",
                message=model_response.reason
                or "Calendar mapping had a technical failure.",
                flag_type=FlagType.MANUAL_REVIEW,
                source_step="Calendar Mapping",
                details={
                    "mapping": "calendar",
                    "attempts": model_response.attempts,
                },
            )
        )
        flag_store.append(
            "business_day_text",
            make_flag(
                name=FlagName.CALENDAR_MAPPING_MODEL_FAILED,
                label="Calendar mapping model failed",
                message=model_response.reason
                or "The model did not return a valid calendar mapping response.",
                flag_type=FlagType.MANUAL_REVIEW,
                source_step="Calendar Mapping",
                details={"field": "business_day_text"},
            ),
        )
    if record.unverified:
        flag_store.append(
            "business_day_text",
            make_flag(
                name=FlagName.REFERENCE_MAPPING_UNVERIFIED,
                label="Reference mapping not model verified",
                message=(
                    "Reference mapping found configured calendar value(s), but no model "
                    "selected or verified them."
                ),
                flag_type=FlagType.MANUAL_REVIEW,
                source_step="Calendar Mapping",
                details={
                    "field": "business_day_text",
                    "mapping": "calendar_mapping",
                    "values": record.mapped_locations,
                },
            ),
        )
