from __future__ import annotations

import os

from extractor.runtime.config.runtime_constants import (
    FIELD_REQUIRED_KEYS,
    FIELD_SECTION_KEYS,
    KNOWN_LAYER_NAMES,
    KNOWN_REFERENCE_MAPPING_NAMES,
    REFERENCE_MAPPING_CONFIG_KEYS,
    RUN_CONFIG_PATH,
    STRATEGY_MODE_REQUIRED_KEYS,
    STRATEGY_REQUIRED_KEYS,
)
from extractor.runtime.config.runtime_utils import _coerce_string_list
from extractor.runtime.config.schema import RuntimeConfig
from extractor.lib.flags import is_known_flag_name

def validate_runtime_config(runtime_config: RuntimeConfig) -> None:
    field_names = set(runtime_config.field_definition_map)
    _validate_required_config_files(runtime_config)
    _validate_startup_layer_names(runtime_config.layers_config)
    _validate_startup_field_names(runtime_config, field_names)
    _validate_startup_extraction_profiles(runtime_config, field_names)
    _validate_startup_flag_names(runtime_config)
    _validate_startup_reference_mappings(runtime_config)
    _validate_startup_llm_config(runtime_config.llm_config)
    _validate_startup_input_output_config(runtime_config.input_output_config)


def _validate_required_config_files(runtime_config: RuntimeConfig) -> None:
    required_paths = [
        RUN_CONFIG_PATH,
        os.path.join(runtime_config.definitions_config_dir, "manifest.json"),
        os.path.join(runtime_config.definitions_config_dir, "extraction_profiles.json"),
        os.path.join(runtime_config.definitions_config_dir, "field_rules.json"),
        os.path.join(runtime_config.definitions_config_dir, "field_policy"),
        os.path.join(runtime_config.definitions_config_dir, "extraction_strategies"),
        os.path.join(runtime_config.definitions_config_dir, "value_extraction"),
        os.path.join(runtime_config.definitions_config_dir, "partial_search"),
        os.path.join(runtime_config.definitions_config_dir, "reference_mapping"),
    ]
    missing = [path for path in required_paths if not os.path.exists(path)]
    if missing:
        raise ValueError("Missing required config paths: " + ", ".join(missing))


def _validate_startup_layer_names(layers_config: dict) -> None:
    configured = set(layers_config.get("non_inactivatable_layers", [])) | set(
        layers_config.get("activatable_layers", {})
    ) | set(layers_config.get("layer_timeouts_seconds", {}))
    unknown = sorted(configured - KNOWN_LAYER_NAMES)
    if unknown:
        raise ValueError("Layers config contains unknown layer names: " + ", ".join(unknown))
    for layer_name, timeout_seconds in dict(
        layers_config.get("layer_timeouts_seconds", {}) or {}
    ).items():
        if not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0:
            raise ValueError(
                f'Layers config timeout for "{layer_name}" must be a positive number.'
            )
    max_layer_runs = layers_config.get("max_layer_runs_per_extraction", 20)
    if not isinstance(max_layer_runs, int) or max_layer_runs < 1:
        raise ValueError(
            'Layers config "max_layer_runs_per_extraction" must be a positive integer.'
        )


def _validate_startup_field_names(
    runtime_config: RuntimeConfig,
    field_names: set[str],
) -> None:
    active_fields = set(runtime_config.manifest_config.get("active_fields", []) or [])
    if active_fields and active_fields != field_names:
        missing = sorted(active_fields - field_names)
        extra = sorted(field_names - active_fields)
        details = []
        if missing:
            details.append("missing field policies: " + ", ".join(missing))
        if extra:
            details.append("extra field policies: " + ", ".join(extra))
        raise ValueError("Manifest active fields do not match loaded fields: " + "; ".join(details))
    named_config_sections = {
        "field_rules": set(runtime_config.field_rules_config.get("fields", {})),
        "value_extraction": set(runtime_config.value_extraction_configs),
        "normalization": set(runtime_config.normalization_configs),
        "partial_search": set(runtime_config.partial_search_configs),
        "accuracy_check": set(runtime_config.accuracy_check_configs),
    }
    for section_name, names in named_config_sections.items():
        unknown = sorted(names - field_names)
        if unknown:
            raise ValueError(
                f"{section_name} config contains unknown field names: "
                + ", ".join(unknown)
            )
    strategy_fields = set(runtime_config.strategy_configs)
    unknown_strategies = sorted(strategy_fields - field_names)
    if unknown_strategies:
        raise ValueError(
            "Extraction strategy config contains unknown field names: "
            + ", ".join(unknown_strategies)
        )


def _validate_startup_extraction_profiles(
    runtime_config: RuntimeConfig,
    field_names: set[str],
) -> None:
    profiles = runtime_config.typed_extraction_profiles_config
    if not profiles.profiles:
        raise ValueError("Extraction profiles config must define at least one profile.")
    if not profiles.active_profiles:
        raise ValueError("Extraction profiles config must define at least one active profile.")
    unknown_active = sorted(
        profile for profile in profiles.active_profiles if profile not in profiles.profiles
    )
    if unknown_active:
        raise ValueError(
            "Extraction profiles config contains unknown active profiles: "
            + ", ".join(unknown_active)
        )

    for profile_name, profile in profiles.profiles.items():
        unknown_required = sorted(set(profile.required_fields) - field_names)
        unknown_output = sorted(set(profile.output_fields) - field_names)
        unknown_mappings = sorted(
            set(profile.required_reference_mappings) - KNOWN_REFERENCE_MAPPING_NAMES
        )
        if unknown_required:
            raise ValueError(
                f'Extraction profile "{profile_name}" requires unknown fields: '
                + ", ".join(unknown_required)
            )
        if unknown_output:
            raise ValueError(
                f'Extraction profile "{profile_name}" outputs unknown fields: '
                + ", ".join(unknown_output)
            )
        if unknown_mappings:
            raise ValueError(
                f'Extraction profile "{profile_name}" requires unknown reference mappings: '
                + ", ".join(unknown_mappings)
            )

    merged_fields = set(profiles.required_fields)
    merged_output_fields = set(profiles.output_fields)
    merged_mappings = set(profiles.required_reference_mappings)
    if not (merged_fields or merged_output_fields or merged_mappings):
        raise ValueError("Merged active extraction profiles contain no requirements.")
    missing_mapping_configs = sorted(
        mapping
        for mapping in merged_mappings
        if REFERENCE_MAPPING_CONFIG_KEYS[mapping]
        not in runtime_config.reference_mapping_configs
    )
    if missing_mapping_configs:
        raise ValueError(
            "Active extraction profiles require reference mappings with no config file: "
            + ", ".join(missing_mapping_configs)
        )
    if merged_mappings and not _layer_enabled_from_config(
        runtime_config.layers_config,
        "Reference Mapping",
    ):
        raise ValueError(
            "Active extraction profiles require reference mappings, but Reference Mapping layer is disabled."
        )


def _layer_enabled_from_config(layers_config: dict, layer_name: str) -> bool:
    if layer_name in set(layers_config.get("non_inactivatable_layers", [])):
        return True
    activatable_layers = dict(layers_config.get("activatable_layers", {}) or {})
    if layer_name in activatable_layers:
        return bool(activatable_layers[layer_name])
    return True


def _validate_startup_flag_names(runtime_config: RuntimeConfig) -> None:
    unknown: list[str] = []
    for field_name, policy in runtime_config.field_definition_map.items():
        for flag in (policy.get("scoring", {}) or {}).get("flags", []) or []:
            flag_id = str(flag.get("flag_id") or "")
            if flag_id and not is_known_flag_name(flag_id):
                unknown.append(f"{field_name}:{flag_id}")
    if unknown:
        raise ValueError(
            "Config contains unknown flag names: " + ", ".join(sorted(unknown))
        )


def _validate_startup_reference_mappings(runtime_config: RuntimeConfig) -> None:
    for name, config in runtime_config.reference_mapping_configs.items():
        mapping = config.get("location_mapping")
        if not isinstance(mapping, dict) or not mapping:
            raise ValueError(f'Reference mapping "{name}" must define non-empty location_mapping.')
        lowered_locations = [str(location).casefold() for location in mapping]
        duplicates = sorted(
            {location for location in lowered_locations if lowered_locations.count(location) > 1}
        )
        if duplicates:
            raise ValueError(
                f'Reference mapping "{name}" contains duplicate case-insensitive locations: '
                + ", ".join(duplicates)
            )
        aliases = config.get("aliases", {}) or {}
        if not isinstance(aliases, dict):
            raise ValueError(f'Reference mapping "{name}" aliases must be an object.')
        known_locations = {str(location).casefold() for location in mapping}
        unknown_alias_targets = sorted(
            target
            for target in aliases.values()
            if str(target).casefold() not in known_locations
        )
        if unknown_alias_targets:
            raise ValueError(
                f'Reference mapping "{name}" aliases point to unknown locations: '
                + ", ".join(unknown_alias_targets)
            )


def _validate_startup_llm_config(config: dict) -> None:
    if not config:
        return
    required = ("provider", "model", "endpoint")
    missing = [key for key in required if not str(config.get(key) or "").strip()]
    if missing:
        raise ValueError("LLM config is missing required keys: " + ", ".join(missing))
    provider_type = str(config.get("type") or "ollama").strip()
    if provider_type not in {"ollama", "openai_compatible"}:
        raise ValueError(f'LLM config provider type "{provider_type}" is not supported.')
    for number_key in ("temperature", "top_p", "num_ctx", "timeout_seconds"):
        if not isinstance(config.get(number_key), (int, float)):
            raise ValueError(f'LLM config "{number_key}" must be numeric.')
    if config.get("num_predict") is not None and not isinstance(config.get("num_predict"), int):
        raise ValueError('LLM config "num_predict" must be an integer or null.')
    retry_count = config.get("technical_failure_retries", 1)
    if not isinstance(retry_count, int) or retry_count < 0:
        raise ValueError('LLM config "technical_failure_retries" must be a non-negative integer.')
    max_parallel = config.get("max_parallel_requests", 1)
    if not isinstance(max_parallel, int) or max_parallel < 1:
        raise ValueError('LLM config "max_parallel_requests" must be a positive integer.')
    for limit_key in (
        "max_requests_per_extraction",
        "max_requests_per_run",
        "max_prompt_chars",
        "max_request_bytes",
    ):
        value = config.get(limit_key)
        if value is not None and (not isinstance(value, int) or value < 1):
            raise ValueError(f'LLM config "{limit_key}" must be a positive integer or null.')


def _validate_startup_input_output_config(config: dict) -> None:
    if not isinstance(config, dict):
        raise ValueError("Input/output config must be an object.")
    max_input_records = config.get("max_input_records")
    visual_report_record_limit = config.get("visual_report_record_limit")
    if not isinstance(max_input_records, int) or max_input_records < 1:
        raise ValueError('Input/output config "max_input_records" must be a positive integer.')
    if not isinstance(visual_report_record_limit, int) or visual_report_record_limit < 1:
        raise ValueError(
            'Input/output config "visual_report_record_limit" must be a positive integer.'
        )
    outputs = config.get("outputs", {})
    if outputs is not None and not isinstance(outputs, dict):
        raise ValueError('Input/output config "outputs" must be an object.')
    allowed_outputs = {
        "csv",
        "xlsx",
        "txt",
        "review_report",
        "highlighted_html",
        "visual_report",
    }
    for output_name, output_config in dict(outputs or {}).items():
        if output_name not in allowed_outputs:
            raise ValueError(f'Input/output config contains unknown output "{output_name}".')
        if not isinstance(output_config, dict):
            raise ValueError(f'Input/output config output "{output_name}" must be an object.')
        if not isinstance(output_config.get("enabled", False), bool):
            raise ValueError(
                f'Input/output config output "{output_name}.enabled" must be a boolean.'
            )


def _validate_named_field_config(field: str, config: dict) -> dict:
    config_field = config.get("field_name")
    if config_field != field:
        raise ValueError(
            f'Config mismatch for "{field}": expected field_name "{field}", got "{config_field}".'
        )
    return config


def _validate_layers_config(config: dict) -> None:
    non_inactivatable_layers = config.get("non_inactivatable_layers", [])
    activatable_layers = config.get("activatable_layers", {})
    if not isinstance(non_inactivatable_layers, list) or not all(
        isinstance(layer, str) and layer for layer in non_inactivatable_layers
    ):
        raise ValueError('Layers config must define "non_inactivatable_layers" as a list of strings.')
    if not isinstance(activatable_layers, dict) or not all(
        isinstance(layer, str) and isinstance(enabled, bool)
        for layer, enabled in activatable_layers.items()
    ):
        raise ValueError('Layers config must define "activatable_layers" as an object mapping layer names to booleans.')
    protected = set(non_inactivatable_layers)
    overlap = sorted(layer for layer in activatable_layers if layer in protected)
    if overlap:
        raise ValueError(
            'Layers config cannot list protected layers in "activatable_layers": '
            + ", ".join(overlap)
        )


def _validate_extraction_profiles_config(config: dict) -> None:
    active_profiles = config.get("active_profiles", [])
    profiles = config.get("profiles", {})
    if not isinstance(active_profiles, list) or not all(
        isinstance(profile, str) and profile for profile in active_profiles
    ):
        raise ValueError(
            'Extraction profiles config must define "active_profiles" as a list of strings.'
        )
    if not isinstance(profiles, dict) or not profiles:
        raise ValueError(
            'Extraction profiles config must define "profiles" as a non-empty object.'
        )
    for profile_name, profile in profiles.items():
        if not isinstance(profile_name, str) or not profile_name:
            raise ValueError("Extraction profiles config contains an invalid profile name.")
        if not isinstance(profile, dict):
            raise ValueError(f'Extraction profile "{profile_name}" must be an object.')
        for key in (
            "required_fields",
            "output_fields",
            "required_reference_mappings",
        ):
            if key not in profile:
                continue
            value = profile[key]
            if not isinstance(value, list) or not all(
                isinstance(item, str) and item for item in value
            ):
                raise ValueError(
                    f'Extraction profile "{profile_name}.{key}" must be a list of strings.'
                )


def _validate_field_rules_config(config: dict) -> None:
    fields = config.get("fields", {})
    if not isinstance(fields, dict):
        raise ValueError('Field rules config must define "fields" as an object.')
    for field_name, rules in fields.items():
        if not isinstance(field_name, str) or not field_name:
            raise ValueError("Field rules config contains an invalid field name.")
        if not isinstance(rules, dict):
            raise ValueError(f'Field rules for "{field_name}" must be an object.')
        accuracy_required = rules.get("accuracy_check_required", False)
        minimum = rules.get("minimum_score_without_check", None)
        partial_search = rules.get("partial_search", {})
        if not isinstance(accuracy_required, bool):
            raise ValueError(f'Field rule "{field_name}.accuracy_check_required" must be a boolean.')
        if minimum is not None and not isinstance(minimum, (int, float)):
            raise ValueError(f'Field rule "{field_name}.minimum_score_without_check" must be a number or null.')
        if not isinstance(partial_search, dict):
            raise ValueError(f'Field rule "{field_name}.partial_search" must be an object.')
        partial_enabled = partial_search.get("enabled", False)
        partial_below_score = partial_search.get("below_score", None)
        if not isinstance(partial_enabled, bool):
            raise ValueError(f'Field rule "{field_name}.partial_search.enabled" must be a boolean.')
        if partial_below_score is not None and not isinstance(partial_below_score, (int, float)):
            raise ValueError(f'Field rule "{field_name}.partial_search.below_score" must be a number or null.')


def _normalize_field_config_regex_keys(config: dict) -> dict:
    validation = config.get("validation")
    if isinstance(validation, dict):
        if "validation_regexes" not in validation and validation.get("validation_regex"):
            validation["validation_regexes"] = _coerce_string_list(validation.get("validation_regex"))
        if "exclude_regexes" not in validation and validation.get("exclude_regex"):
            validation["exclude_regexes"] = _coerce_string_list(validation.get("exclude_regex"))
        if "entity_regexes" not in validation and validation.get("entity_regex"):
            validation["entity_regexes"] = _coerce_string_list(validation.get("entity_regex"))
    return config


def _normalize_strategy_config_regex_keys(config: dict) -> dict:
    if "strategies" not in config and isinstance(config.get("candidate_finders"), list):
        config["strategies"] = config["candidate_finders"]
    strategies = config.get("strategies")
    if not isinstance(strategies, list):
        return config
    for strategy in strategies:
        if not isinstance(strategy, dict):
            continue
        if "match_regexes" not in strategy and strategy.get("value_regex"):
            strategy["match_regexes"] = _coerce_string_list(strategy.get("value_regex"))
    return config


def _validate_field_config(config: dict) -> dict:
    config = _normalize_field_config_regex_keys(config)
    missing = sorted(key for key in FIELD_REQUIRED_KEYS if key not in config)
    if missing:
        field_name = config.get("field_name", "<unknown>")
        raise ValueError(
            f'Field config "{field_name}" is missing required keys: {", ".join(missing)}.'
        )
    for section in FIELD_SECTION_KEYS:
        value = config.get(section)
        if value is not None and not isinstance(value, dict):
            raise ValueError(
                f'Field config "{config["field_name"]}" must define "{section}" as an object when present.'
            )
    return config


def _validate_strategy_config(field: str, config: dict) -> dict:
    config = _normalize_strategy_config_regex_keys(config)
    if "version" not in config:
        raise ValueError(f'Strategy config for "{field}" must contain a top-level "version".')
    config_field = config.get("field")
    if config_field != field:
        raise ValueError(
            f'Strategy config mismatch for "{field}": expected top-level "field" to equal "{field}", got "{config_field}".'
        )
    strategies = config.get("strategies")
    if not isinstance(strategies, list):
        raise ValueError(
            f'Strategy config for "{field}" must contain a "strategies" or "candidate_finders" list.'
        )

    for index, strategy in enumerate(strategies):
        if not isinstance(strategy, dict):
            raise ValueError(f'Strategy #{index + 1} for "{field}" must be a JSON object.')
        missing = sorted(key for key in STRATEGY_REQUIRED_KEYS if key not in strategy)
        if missing:
            raise ValueError(
                f'Strategy "{strategy.get("strategy_id", f"#{index + 1}")}" for "{field}" is missing required keys: {", ".join(missing)}.'
            )
        search_mode = strategy.get("search_mode")
        mode_required = STRATEGY_MODE_REQUIRED_KEYS.get(search_mode, set())
        missing_mode_keys = []
        for key in mode_required:
            value = strategy.get(key)
            if key == "match_regexes":
                value = _coerce_string_list(value)
            if value is None or value == "" or value == []:
                missing_mode_keys.append(key)
        if missing_mode_keys:
            raise ValueError(
                f'Strategy "{strategy.get("strategy_id")}" for "{field}" with search_mode "{search_mode}" is missing required mode keys: {", ".join(sorted(missing_mode_keys))}.'
            )
    return config
