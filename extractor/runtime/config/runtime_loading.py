from __future__ import annotations

import json
import os
import tomllib
from dataclasses import replace

from extractor.runtime.config.compiled_regex import (
    CompiledRegexCache,
    build_compiled_regex_cache,
)
from extractor.runtime.config.runtime_constants import (
    DEFINITIONS_CONFIG_DIR,
    LOCAL_RUN_CONFIG_PATH,
    RUN_CONFIG_PATH,
)
from extractor.runtime.config.runtime_utils import _merge_run_config
from extractor.runtime.config.runtime_validation import (
    _validate_extraction_profiles_config,
    _validate_field_config,
    _validate_field_rules_config,
    _validate_layers_config,
    _validate_named_field_config,
    _validate_strategy_config,
    validate_runtime_config,
)
from extractor.runtime.config.schema import RuntimeConfig
from extractor.runtime.config.types import (
    ExtractionProfilesConfig,
    FieldRulesConfig,
    InputOutputConfig,
    LayersConfig,
    LlmConfig,
    ReferenceMappingConfig,
)

def _load_json(path: str):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def _load_toml(path: str) -> dict:
    with open(path, "r", encoding="utf-8-sig") as handle:
        return tomllib.loads(handle.read())


def _load_optional_toml(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    return _load_toml(path)


def load_runtime_config() -> RuntimeConfig:
    run_config = _merge_run_config(
        _load_optional_toml(LOCAL_RUN_CONFIG_PATH),
        _load_toml(RUN_CONFIG_PATH),
    )
    run_config = _with_environment_overrides(run_config)
    definitions_config_id = "definitions"
    definitions_config_dir = DEFINITIONS_CONFIG_DIR
    manifest_config = _load_json(os.path.join(definitions_config_dir, "manifest.json"))
    shared_config = _load_optional_json(
        os.path.join(definitions_config_dir, "shared.json"),
        {"version": 1},
    )
    fields_config = _load_fields_config_from_disk(
        definitions_config_dir,
        manifest_config,
        shared_config,
    )
    field_rules_config = _load_field_rules_config_from_disk(definitions_config_dir)
    field_definition_map = {
        item["field_name"]: _field_definition_with_rules(
            item,
            dict(field_rules_config.get("fields", {})),
        )
        for item in fields_config.get("fields", [])
    }
    strategy_configs = _load_json_dir(
        os.path.join(definitions_config_dir, "extraction_strategies"),
        validator=lambda name, config: _validate_strategy_config(name, config),
    )
    value_extraction_configs = _load_json_dir(
        os.path.join(definitions_config_dir, "value_extraction"),
        validator=_validate_named_field_config,
    )
    normalization_configs = _load_json_dir(
        os.path.join(definitions_config_dir, "normalization"),
        validator=_validate_named_field_config,
    )
    candidate_support_configs = _load_json_dir(
        os.path.join(definitions_config_dir, "candidate_support")
    )
    extraction_profiles_config = _load_extraction_profiles_config_from_disk(
        definitions_config_dir,
        run_config,
    )
    partial_search_configs = _load_json_dir(
        os.path.join(definitions_config_dir, "partial_search"),
        validator=_validate_named_field_config,
    )
    accuracy_check_configs = _load_accuracy_check_configs_from_disk(
        definitions_config_dir,
        field_rules_config,
    )
    reference_mapping_configs = _load_json_dir(
        os.path.join(definitions_config_dir, "reference_mapping")
    )
    sections_config = _load_optional_json(
        os.path.join(definitions_config_dir, "sections.json"),
        {"version": 1, "sections": {}},
    )
    layers_config = _load_layers_config_from_run(run_config)
    llm_config = _load_llm_config_from_run(run_config)
    input_output_config = _load_input_output_config_from_run(run_config)
    typed_reference_mapping_configs = {
        name: ReferenceMappingConfig.from_dict(config)
        for name, config in reference_mapping_configs.items()
    }
    runtime_config = RuntimeConfig(
        run_config=run_config,
        definitions_config_id=definitions_config_id,
        definitions_config_dir=definitions_config_dir,
        manifest_config=manifest_config,
        shared_config=shared_config,
        fields_config=fields_config,
        field_definition_map=field_definition_map,
        extraction_profiles_config=extraction_profiles_config,
        sections_config=sections_config,
        layers_config=layers_config,
        field_rules_config=field_rules_config,
        strategy_configs=strategy_configs,
        value_extraction_configs=value_extraction_configs,
        normalization_configs=normalization_configs,
        candidate_support_configs=candidate_support_configs,
        partial_search_configs=partial_search_configs,
        accuracy_check_configs=accuracy_check_configs,
        reference_mapping_configs=reference_mapping_configs,
        input_output_config=input_output_config,
        llm_config=llm_config,
        typed_layers_config=LayersConfig.from_dict(layers_config),
        typed_extraction_profiles_config=ExtractionProfilesConfig.from_dict(
            extraction_profiles_config
        ),
        typed_field_rules_config=FieldRulesConfig.from_dict(field_rules_config),
        typed_llm_config=LlmConfig.from_dict(llm_config) if llm_config else None,
        typed_input_output_config=InputOutputConfig.from_dict(input_output_config),
        typed_reference_mapping_configs=typed_reference_mapping_configs,
        compiled_regex_cache=CompiledRegexCache(),
    )
    runtime_config = replace(
        runtime_config,
        compiled_regex_cache=build_compiled_regex_cache(runtime_config),
    )
    validate_runtime_config(runtime_config)
    return runtime_config


def _with_environment_overrides(run_config: dict) -> dict:
    llm_enabled = _optional_bool_env("EXTRACTOR_LLM_ENABLED")
    if llm_enabled is None:
        return run_config
    config = dict(run_config)
    llm_config = dict(config.get("llm", {}) or {})
    llm_config["enabled"] = llm_enabled
    config["llm"] = llm_config
    return config


def _optional_bool_env(name: str) -> bool | None:
    raw_value = os.environ.get(name)
    if raw_value is None or not raw_value.strip():
        return None
    value = raw_value.strip().casefold()
    if value in {"1", "true", "yes", "y", "on"}:
        return True
    if value in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError(f'Environment variable "{name}" must be a boolean value.')


def _load_optional_json(path: str, default: dict) -> dict:
    if not os.path.exists(path):
        return dict(default)
    return _load_json(path)


def _load_json_dir(path: str, validator=None) -> dict[str, dict]:
    configs: dict[str, dict] = {}
    if not os.path.isdir(path):
        return configs
    for filename in sorted(os.listdir(path)):
        if not filename.endswith(".json") or filename.startswith("_"):
            continue
        name = filename[:-5]
        config = _load_json(os.path.join(path, filename))
        configs[name] = validator(name, config) if validator else config
    return configs


def _load_fields_config_from_disk(
    definitions_config_dir: str,
    manifest: dict,
    shared_config: dict,
) -> dict:
    fields: list[dict] = []
    field_policy_dir = os.path.join(definitions_config_dir, "field_policy")
    if os.path.isdir(field_policy_dir):
        active_fields = manifest.get("active_fields", [])
        filenames = (
            [f"{field}.json" for field in active_fields]
            if active_fields
            else sorted(os.listdir(field_policy_dir))
        )
        for filename in filenames:
            if not filename.endswith(".json") or filename.startswith("_"):
                continue
            path = os.path.join(field_policy_dir, filename)
            if not os.path.exists(path):
                raise ValueError(f'Manifest references missing field policy file: "{filename}".')
            fields.append(_validate_field_config(_load_json(path)))
    shared_values = shared_config.get("shared")
    if not isinstance(shared_values, dict):
        shared_values = {
            key: value
            for key, value in shared_config.items()
            if key != "version"
        }
    return {
        "fields": fields,
        "shared": shared_values,
        "manifest": manifest,
    }


def _load_layers_config_from_run(run_config: dict) -> dict:
    layers = dict(run_config.get("layers", {}) or {})
    llm_enabled = bool(dict(run_config.get("llm", {}) or {}).get("enabled", True))
    activatable_layers = dict(layers.get("enabled", {}) or {})
    if not llm_enabled:
        for layer_name in ("Partial Search", "Accuracy Check"):
            activatable_layers[layer_name] = False
    config = {
        "version": 1,
        "non_inactivatable_layers": [
            "Entry",
            "Preprocess File",
            "Core Extraction",
            "Extraction Result",
        ],
        "activatable_layers": activatable_layers,
        "max_layer_runs_per_extraction": int(
            layers.get("max_layer_runs_per_extraction", 20) or 20
        ),
        "layer_timeouts_seconds": dict(layers.get("timeouts_seconds", {}) or {}),
    }
    _validate_layers_config(config)
    return config


def _load_field_rules_config_from_disk(definitions_config_dir: str) -> dict:
    path = os.path.join(definitions_config_dir, "field_rules.json")
    if not os.path.exists(path):
        return {"version": 1, "fields": {}}
    config = _load_json(path)
    _validate_field_rules_config(config)
    return config


def _load_extraction_profiles_config_from_disk(
    definitions_config_dir: str,
    run_config: dict,
) -> dict:
    path = os.path.join(definitions_config_dir, "extraction_profiles.json")
    if not os.path.exists(path):
        raise ValueError('Selected config is missing "extraction_profiles.json".')
    config = _load_json(path)
    config["active_profiles"] = list(run_config.get("active_profiles", []) or [])
    _validate_extraction_profiles_config(config)
    return config


def _load_accuracy_check_configs_from_disk(
    definitions_config_dir: str,
    field_rules_config: dict,
) -> dict[str, dict]:
    configs: dict[str, dict] = {}
    fields = set(field_rules_config.get("fields", {}))
    config_dir = os.path.join(definitions_config_dir, "accuracy_check")
    disk_configs = _load_json_dir(config_dir, validator=_validate_named_field_config)
    fields.update(disk_configs)
    for field in sorted(fields):
        rules = dict(field_rules_config.get("fields", {}).get(field, {}))
        config = disk_configs.get(field, {})
        configs[field] = {
            **rules,
            **config,
            "accuracy_check_required": rules.get(
                "accuracy_check_required",
                config.get("accuracy_check_required", False),
            ),
            "minimum_score_without_check": rules.get(
                "minimum_score_without_check",
                config.get("minimum_score_without_check", None),
            ),
            "partial_search": rules.get(
                "partial_search",
                config.get("partial_search", {"enabled": False, "below_score": None}),
            ),
        }
    return configs


def _load_llm_config_from_run(run_config: dict) -> dict:
    config = dict(run_config.get("llm", {}) or {})
    if not config.get("enabled", True):
        return {}
    providers = config.get("providers")
    if not isinstance(providers, dict):
        return config
    active_provider = str(config.get("active_provider") or "").strip()
    if not active_provider:
        raise ValueError('LLM config with "providers" must define "active_provider".')
    provider_config = providers.get(active_provider)
    if not isinstance(provider_config, dict):
        raise ValueError(f'LLM config active_provider "{active_provider}" is not defined.')
    provider_config = dict(provider_config)
    shared_config = {
        key: value
        for key, value in config.items()
        if key not in {"enabled", "active_provider", "providers"}
    }
    return {
        "provider": active_provider,
        **shared_config,
        **provider_config,
        "type": _llm_provider_type(active_provider, provider_config),
    }


def _llm_provider_type(active_provider: str, provider_config: dict) -> str:
    provider_type = str(provider_config.get("type") or "").strip()
    if provider_type:
        return provider_type
    provider_name = str(active_provider or "").strip().casefold()
    if provider_name.startswith("ollama") or provider_name.endswith("_local"):
        return "ollama"
    return "ollama"


def _load_input_output_config_from_run(run_config: dict) -> dict:
    app_config = dict(run_config.get("app", {}) or {})
    output_config = dict(run_config.get("output", {}) or {})
    output_types = dict(output_config.get("types", {}) or {})
    return {
        "version": 1,
        "max_input_records": int(
            app_config.get(
                "max_file_limit",
                app_config.get("max_queued_files", 500),
            )
            or 500
        ),
        "visual_report_record_limit": int(
            output_config.get("visual_report_record_limit", 10) or 10
        ),
        "outputs": {
            name: {"enabled": bool(enabled)}
            for name, enabled in output_types.items()
        },
    }


def _flatten_field_definition(field_config: dict) -> dict:
    merged: dict = {
        "field_name": field_config.get("field_name"),
        "strategy_source": field_config.get("strategy_source", field_config.get("field_name")),
    }
    for key, value in field_config.items():
        if key in {
            "version",
            "field_name",
            "strategy_source",
            "acceptance",
            "candidate_policy",
            "scoring",
            "validation",
            "normalization",
            "resolution",
            "behavior",
        }:
            continue
        merged[key] = value
    for section in (
        "acceptance",
        "candidate_policy",
        "scoring",
        "validation",
        "normalization",
        "resolution",
        "behavior",
    ):
        section_value = field_config.get(section, {})
        if isinstance(section_value, dict):
            merged[section] = section_value
            merged.update(section_value)
    return merged


def _field_definition_with_rules(field_config: dict, field_rules: dict[str, dict]) -> dict:
    definition = _flatten_field_definition(field_config)
    rules = field_rules.get(str(field_config.get("field_name", "")), {})
    if rules:
        definition.update(rules)
    return definition
