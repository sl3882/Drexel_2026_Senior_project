from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, StrEnum


class FlagType(str, Enum):
    INFO = "info"
    WARNING = "warning"
    MANUAL_REVIEW = "manual_review"


class FlagName(StrEnum):
    ACCURACY_CHECK_MODEL_FAILED = "accuracy_check_model_failed"
    ACCURACY_CHECK_NOT_RUN = "accuracy_check_not_run"
    BOTH_IDENTIFIERS_MISSING = "both_identifiers_missing"
    CALENDAR_BUSINESS_DAY_MISSING = "calendar_business_day_missing"
    CALENDAR_MAPPING_MODEL_FAILED = "calendar_mapping_model_failed"
    GOVERNING_LAW_MAPPING_MODEL_FAILED = "governing_law_mapping_model_failed"
    GOVERNING_LAW_UNMAPPED_JURISDICTIONS = "governing_law_unmapped_jurisdictions"
    LAYER_TIMEOUT = "layer_timeout"
    LOW_OVERALL_CONFIDENCE = "low_overall_confidence"
    MISSING_REQUIRED_FIELD = "missing_required_field"
    MISSING_STRUCTURED_DOC = "missing_structured_doc"
    MODEL_REVIEWED = "model_reviewed"
    NO_BLOCKS_FOUND = "no_blocks_found"
    NO_BODY_TAG = "no_body_tag"
    NO_RECORD_PRODUCED = "no_record_produced"
    PARTIAL_SEARCH_MODEL_FAILED = "partial_search_model_failed"
    PARTIAL_SEARCH_SELECTED_VALUE = "partial_search_selected_value"
    PLACE_OF_PAYMENT_UNKNOWN_LOCATION = "place_of_payment_unknown_location"
    REFERENCE_MAPPING_FAILED = "reference_mapping_failed"
    REFERENCE_MAPPING_NOT_RUN = "reference_mapping_not_run"
    REFERENCE_MAPPING_UNVERIFIED = "reference_mapping_unverified"
    RESOURCE_LIMIT_EXCEEDED = "resource_limit_exceeded"
    TECHNICAL_FAILURE = "technical_failure"
    VERY_SMALL_DOCUMENT = "very_small_document"


KNOWN_FLAG_NAMES = frozenset(flag.value for flag in FlagName)
KNOWN_FLAG_PREFIXES = (
    "multiple_high_score_",
    "tied_top_",
    "too_many_high_score_",
)


def is_known_flag_name(name: str) -> bool:
    return name in KNOWN_FLAG_NAMES or any(
        name.startswith(prefix) for prefix in KNOWN_FLAG_PREFIXES
    )


@dataclass
class Flag:
    message: str
    label: str
    type: FlagType
    name: str = ""
    source_step: str = ""
    details: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.name and not is_known_flag_name(self.name):
            raise ValueError(f"Unknown flag name: {self.name}")


def make_flag(
    name: FlagName | str,
    label: str,
    message: str,
    flag_type: FlagType,
    source_step: str = "",
    details: dict | None = None,
) -> Flag:
    name_value = name.value if isinstance(name, FlagName) else str(name)
    return Flag(
        name=name_value,
        label=label,
        message=message,
        type=flag_type,
        source_step=source_step,
        details=details or {},
    )


@dataclass
class FlagRecord:
    field_name: str | None
    flag: Flag


@dataclass
class FlagStore:
    records: list[FlagRecord] = field(default_factory=list)

    def append(self, field_name: str, flag: Flag) -> Flag:
        if self._contains(field_name, flag):
            return flag
        self.records.append(FlagRecord(field_name=field_name, flag=flag))
        return flag

    def append_general(self, flag: Flag) -> Flag:
        if self._contains(None, flag):
            return flag
        self.records.append(FlagRecord(field_name=None, flag=flag))
        return flag

    def extend(self, field_name: str, flags: list[Flag]) -> list[Flag]:
        return [self.append(field_name, flag) for flag in flags]

    def extend_general(self, flags: list[Flag]) -> list[Flag]:
        return [self.append_general(flag) for flag in flags]

    def remove(self, name: str, field_name: str | None = None) -> None:
        self.records = [
            record
            for record in self.records
            if not (
                record.flag.name == name
                and (field_name is None or record.field_name == field_name)
            )
        ]

    def flags(self, field_name: str | None = None) -> list[Flag]:
        if field_name is None:
            return [record.flag for record in self.records]
        return [
            record.flag
            for record in self.records
            if record.field_name == field_name
        ]

    def general_flags(self) -> list[Flag]:
        return [record.flag for record in self.records if record.field_name is None]

    def by_field(self) -> dict[str, list[Flag]]:
        grouped: dict[str, list[Flag]] = {}
        for record in self.records:
            if record.field_name is None:
                continue
            grouped.setdefault(record.field_name, []).append(record.flag)
        return grouped

    def _contains(self, field_name: str | None, flag: Flag) -> bool:
        key = self._key(field_name, flag)
        return any(
            self._key(record.field_name, record.flag) == key
            for record in self.records
        )

    @staticmethod
    def _key(field_name: str | None, flag: Flag) -> tuple[str | None, str, str, str]:
        return (
            field_name,
            str(getattr(flag, "name", "") or ""),
            str(getattr(flag, "label", "") or ""),
            str(getattr(flag, "message", "") or ""),
        )
