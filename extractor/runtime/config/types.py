from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LayersConfig:
    version: int
    non_inactivatable_layers: tuple[str, ...]
    activatable_layers: dict[str, bool]
    layer_timeouts_seconds: dict[str, float]
    max_layer_runs_per_extraction: int

    @classmethod
    def from_dict(cls, config: dict) -> "LayersConfig":
        return cls(
            version=int(config.get("version", 1) or 1),
            non_inactivatable_layers=tuple(config.get("non_inactivatable_layers", []) or []),
            activatable_layers=dict(config.get("activatable_layers", {}) or {}),
            layer_timeouts_seconds={
                str(layer_name): float(timeout_seconds)
                for layer_name, timeout_seconds in dict(
                    config.get("layer_timeouts_seconds", {}) or {}
                ).items()
            },
            max_layer_runs_per_extraction=int(
                config.get("max_layer_runs_per_extraction", 20) or 20
            ),
        )

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "non_inactivatable_layers": list(self.non_inactivatable_layers),
            "activatable_layers": dict(self.activatable_layers),
            "layer_timeouts_seconds": dict(self.layer_timeouts_seconds),
            "max_layer_runs_per_extraction": self.max_layer_runs_per_extraction,
        }


@dataclass(frozen=True)
class PartialSearchRule:
    enabled: bool = False
    below_score: float | None = None

    @classmethod
    def from_dict(cls, config: dict | None) -> "PartialSearchRule":
        if not isinstance(config, dict):
            return cls()
        return cls(
            enabled=bool(config.get("enabled", False)),
            below_score=config.get("below_score"),
        )

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "below_score": self.below_score,
        }


@dataclass(frozen=True)
class FieldRule:
    accuracy_check_required: bool = False
    minimum_score_without_check: float | None = None
    partial_search: PartialSearchRule = field(default_factory=PartialSearchRule)


@dataclass(frozen=True)
class FieldRulesConfig:
    version: int
    fields: dict[str, FieldRule]

    @classmethod
    def from_dict(cls, config: dict) -> "FieldRulesConfig":
        fields: dict[str, FieldRule] = {}
        for field_name, rules in dict(config.get("fields", {}) or {}).items():
            fields[str(field_name)] = FieldRule(
                accuracy_check_required=bool(rules.get("accuracy_check_required", False)),
                minimum_score_without_check=rules.get("minimum_score_without_check"),
                partial_search=PartialSearchRule.from_dict(rules.get("partial_search")),
            )
        return cls(version=int(config.get("version", 1) or 1), fields=fields)

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "fields": {
                field_name: {
                    "accuracy_check_required": rule.accuracy_check_required,
                    "minimum_score_without_check": rule.minimum_score_without_check,
                    "partial_search": rule.partial_search.to_dict(),
                }
                for field_name, rule in self.fields.items()
            },
        }


@dataclass(frozen=True)
class ExtractionProfile:
    name: str
    description: str = ""
    required_fields: tuple[str, ...] = ()
    output_fields: tuple[str, ...] = ()
    required_reference_mappings: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, name: str, config: dict) -> "ExtractionProfile":
        return cls(
            name=name,
            description=str(config.get("description") or ""),
            required_fields=tuple(_string_list(config.get("required_fields", []))),
            output_fields=tuple(_string_list(config.get("output_fields", []))),
            required_reference_mappings=tuple(
                _string_list(config.get("required_reference_mappings", []))
            ),
        )

    def to_dict(self) -> dict:
        return {
            "description": self.description,
            "required_fields": list(self.required_fields),
            "output_fields": list(self.output_fields),
            "required_reference_mappings": list(self.required_reference_mappings),
        }


@dataclass(frozen=True)
class MergedExtractionProfile:
    active_profiles: tuple[str, ...]
    required_fields: tuple[str, ...]
    output_fields: tuple[str, ...]
    required_reference_mappings: tuple[str, ...]

    @property
    def display_name(self) -> str:
        return " + ".join(self.active_profiles)

    def to_dict(self) -> dict:
        return {
            "active_profiles": list(self.active_profiles),
            "required_fields": list(self.required_fields),
            "output_fields": list(self.output_fields),
            "required_reference_mappings": list(self.required_reference_mappings),
        }


@dataclass(frozen=True)
class ExtractionProfilesConfig:
    version: int
    active_profiles: tuple[str, ...]
    profiles: dict[str, ExtractionProfile]

    @classmethod
    def from_dict(cls, config: dict) -> "ExtractionProfilesConfig":
        profiles = {
            str(name): ExtractionProfile.from_dict(str(name), profile)
            for name, profile in dict(config.get("profiles", {}) or {}).items()
        }
        return cls(
            version=int(config.get("version", 1) or 1),
            active_profiles=tuple(_string_list(config.get("active_profiles", []))),
            profiles=profiles,
        )

    @property
    def active_profile_objects(self) -> tuple[ExtractionProfile, ...]:
        return tuple(self.profiles[name] for name in self.active_profiles)

    @property
    def merged_profile(self) -> MergedExtractionProfile:
        return MergedExtractionProfile(
            active_profiles=self.active_profiles,
            required_fields=self.required_fields,
            output_fields=self.output_fields,
            required_reference_mappings=self.required_reference_mappings,
        )

    @property
    def required_fields(self) -> tuple[str, ...]:
        return _ordered_unique(
            field
            for profile in self.active_profile_objects
            for field in profile.required_fields
        )

    @property
    def output_fields(self) -> tuple[str, ...]:
        return _ordered_unique(
            field
            for profile in self.active_profile_objects
            for field in profile.output_fields
        )

    @property
    def required_reference_mappings(self) -> tuple[str, ...]:
        return _ordered_unique(
            mapping
            for profile in self.active_profile_objects
            for mapping in profile.required_reference_mappings
        )

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "active_profiles": list(self.active_profiles),
            "profiles": {
                name: profile.to_dict() for name, profile in self.profiles.items()
            },
        }


@dataclass(frozen=True)
class LlmConfig:
    provider: str
    provider_type: str
    model: str
    endpoint: str
    temperature: float
    top_p: float
    num_ctx: int
    num_predict: int | None
    timeout_seconds: int
    technical_failure_retries: int = 1
    max_requests_per_extraction: int | None = None
    max_requests_per_run: int | None = None
    max_prompt_chars: int | None = None
    max_request_bytes: int | None = None
    max_parallel_requests: int = 1
    api_key: str | None = None
    api_key_env: str | None = None
    think_level: str | None = None

    @classmethod
    def from_dict(cls, config: dict) -> "LlmConfig":
        return cls(
            provider=str(config.get("provider") or ""),
            provider_type=str(config.get("type") or ""),
            model=str(config.get("model") or ""),
            endpoint=str(config.get("endpoint") or ""),
            temperature=float(config.get("temperature", 0.1)),
            top_p=float(config.get("top_p", 0.9)),
            num_ctx=int(config.get("num_ctx", 8192)),
            num_predict=(
                int(config["num_predict"]) if config.get("num_predict") is not None else None
            ),
            timeout_seconds=int(config.get("timeout_seconds", 60) or 60),
            technical_failure_retries=max(
                0, int(config.get("technical_failure_retries", 1) or 0)
            ),
            max_requests_per_extraction=_optional_positive_int(
                config.get("max_requests_per_extraction")
            ),
            max_requests_per_run=_optional_positive_int(
                config.get("max_requests_per_run")
            ),
            max_prompt_chars=_optional_positive_int(config.get("max_prompt_chars")),
            max_request_bytes=_optional_positive_int(config.get("max_request_bytes")),
            max_parallel_requests=max(
                1, int(config.get("max_parallel_requests", 1) or 1)
            ),
            api_key=config.get("api_key"),
            api_key_env=config.get("api_key_env"),
            think_level=config.get("think_level"),
        )

    def to_dict(self) -> dict:
        data = {
            "provider": self.provider,
            "type": self.provider_type,
            "model": self.model,
            "endpoint": self.endpoint,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "num_ctx": self.num_ctx,
            "timeout_seconds": self.timeout_seconds,
            "technical_failure_retries": self.technical_failure_retries,
        }
        if self.num_predict is not None:
            data["num_predict"] = self.num_predict
        if self.max_requests_per_extraction is not None:
            data["max_requests_per_extraction"] = self.max_requests_per_extraction
        if self.max_requests_per_run is not None:
            data["max_requests_per_run"] = self.max_requests_per_run
        if self.max_prompt_chars is not None:
            data["max_prompt_chars"] = self.max_prompt_chars
        if self.max_request_bytes is not None:
            data["max_request_bytes"] = self.max_request_bytes
        data["max_parallel_requests"] = self.max_parallel_requests
        if self.api_key:
            data["api_key"] = self.api_key
        if self.api_key_env:
            data["api_key_env"] = self.api_key_env
        if self.think_level:
            data["think_level"] = self.think_level
        return data


@dataclass(frozen=True)
class InputOutputConfig:
    version: int
    max_input_records: int
    visual_report_record_limit: int
    output_types: tuple[str, ...]

    @classmethod
    def from_dict(cls, config: dict) -> "InputOutputConfig":
        has_outputs = "outputs" in config
        outputs = dict(config.get("outputs", {}) or {})
        enabled_outputs = [
            name
            for name, output_config in outputs.items()
            if isinstance(output_config, dict)
            and bool(output_config.get("enabled", False))
        ]
        if not has_outputs and not enabled_outputs:
            enabled_outputs = _string_list(config.get("output_types", ["csv"]))
        return cls(
            version=int(config.get("version", 1) or 1),
            max_input_records=int(config.get("max_input_records", 500) or 500),
            visual_report_record_limit=int(
                config.get("visual_report_record_limit", 10) or 10
            ),
            output_types=tuple(enabled_outputs),
        )

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "max_input_records": self.max_input_records,
            "visual_report_record_limit": self.visual_report_record_limit,
            "output_types": list(self.output_types),
        }


@dataclass(frozen=True)
class ReferenceMappingConfig:
    version: int
    mapping_name: str
    location_mapping: dict[str, str]
    aliases: dict[str, str]

    @classmethod
    def from_dict(cls, config: dict) -> "ReferenceMappingConfig":
        return cls(
            version=int(config.get("version", 1) or 1),
            mapping_name=str(config.get("mapping_name") or ""),
            location_mapping=dict(config.get("location_mapping", {}) or {}),
            aliases=dict(config.get("aliases", {}) or {}),
        )

    def to_dict(self) -> dict:
        data = {
            "version": self.version,
            "mapping_name": self.mapping_name,
            "location_mapping": dict(self.location_mapping),
        }
        if self.aliases:
            data["aliases"] = dict(self.aliases)
        return data


def _string_list(value: object) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and item]


def _ordered_unique(values) -> tuple[str, ...]:
    unique: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        unique.append(value)
    return tuple(unique)


def _optional_positive_int(value: object) -> int | None:
    if value is None:
        return None
    parsed = int(value)
    return parsed if parsed > 0 else None
