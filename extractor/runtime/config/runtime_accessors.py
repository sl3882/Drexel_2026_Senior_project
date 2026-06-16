from __future__ import annotations

from functools import lru_cache

from extractor.runtime.config.runtime_state import get_runtime_config
from extractor.runtime.config.runtime_utils import _coerce_string_list
from extractor.runtime.config.types import MergedExtractionProfile

def _clear_compatibility_caches() -> None:
    for function in (
        load_shared_config,
        load_manifest_config,
        load_fields_config,
        load_sections_config,
        load_layers_config,
        load_extraction_profiles_config,
        load_field_rules_config,
        get_field_definition_map,
        get_section_map,
        load_field_strategy_config,
        get_field_strategies,
        load_field_value_extraction_config,
        load_field_normalization_config,
        load_candidate_support_config,
        load_llm_config,
        load_partial_search_config,
        load_accuracy_check_config,
        load_accuracy_check_configs,
        load_reference_mapping_config,
        get_field_strategy_map,
    ):
        function.cache_clear()


@lru_cache(maxsize=1)
def load_shared_config() -> dict:
    return dict(get_runtime_config().shared_config)


@lru_cache(maxsize=1)
def load_manifest_config() -> dict:
    return dict(get_runtime_config().manifest_config)


@lru_cache(maxsize=1)
def load_fields_config() -> dict:
    return dict(get_runtime_config().fields_config)


@lru_cache(maxsize=1)
def load_sections_config() -> dict:
    return dict(get_runtime_config().sections_config)


@lru_cache(maxsize=1)
def load_layers_config() -> dict:
    return dict(get_runtime_config().layers_config)


@lru_cache(maxsize=1)
def load_extraction_profiles_config() -> dict:
    return dict(get_runtime_config().extraction_profiles_config)


def get_active_extraction_profiles() -> tuple[str, ...]:
    return get_runtime_config().typed_extraction_profiles_config.active_profiles


def get_merged_extraction_profile() -> MergedExtractionProfile:
    return get_runtime_config().typed_extraction_profiles_config.merged_profile


def get_required_profile_fields() -> tuple[str, ...]:
    return get_merged_extraction_profile().required_fields


def get_required_profile_reference_mappings() -> tuple[str, ...]:
    return get_merged_extraction_profile().required_reference_mappings


def get_profile_output_fields() -> tuple[str, ...]:
    return get_merged_extraction_profile().output_fields


@lru_cache(maxsize=1)
def load_field_rules_config() -> dict:
    return dict(get_runtime_config().field_rules_config)


def get_field_rule_map() -> dict[str, dict]:
    return dict(load_field_rules_config().get("fields", {}))


def get_field_rule(field: str) -> dict:
    return dict(get_field_rule_map().get(field, {}))


def get_non_inactivatable_layers() -> set[str]:
    return set(load_layers_config().get("non_inactivatable_layers", []))


def get_activatable_layer_map() -> dict[str, bool]:
    return dict(load_layers_config().get("activatable_layers", {}))


def is_layer_enabled(layer_name: str) -> bool:
    if layer_name in get_non_inactivatable_layers():
        return True
    activatable_layers = get_activatable_layer_map()
    if layer_name in activatable_layers:
        return activatable_layers[layer_name]
    return True


@lru_cache(maxsize=1)
def get_field_definition_map() -> dict[str, dict]:
    return dict(get_runtime_config().field_definition_map)


def get_field_definition(field: str) -> dict:
    return get_field_definition_map().get(field, {})


def get_field_setting(field: str, key: str, default=None):
    return get_field_definition(field).get(key, default)


def get_field_regex_list(field: str, plural_key: str, singular_key: str) -> list[str]:
    definition = get_field_definition(field)
    return _coerce_string_list(definition.get(plural_key)) or _coerce_string_list(definition.get(singular_key))


def get_first_field_regex(field: str, plural_key: str, singular_key: str, default: str = r"$^") -> str:
    regexes = get_field_regex_list(field, plural_key, singular_key)
    return regexes[0] if regexes else default


def get_field_resolution_settings(field: str) -> dict:
    return get_field_definition(field).get("resolution", {})


def get_shared_setting(key: str, default=None):
    return load_fields_config().get("shared", {}).get(key, default)


@lru_cache(maxsize=1)
def get_section_map() -> dict[str, dict]:
    return load_sections_config().get("sections", {})


def get_section_definition(section_name: str) -> dict:
    return get_section_map().get(section_name, {})


def get_resolution_policy(field: str) -> dict:
    definition = get_field_definition(field)
    sort_policy = definition.get("sort", [])
    return {"sort": sort_policy} if sort_policy else {}


def get_field_scoring_policy(field: str) -> dict:
    return get_field_definition(field).get("scoring", {})


def get_strategy_source(field: str) -> str:
    definition = get_field_definition(field)
    return definition.get("strategy_source", field)


@lru_cache(maxsize=32)
def load_field_strategy_config(field: str) -> dict:
    config = get_runtime_config().strategy_configs.get(field)
    if config is None:
        raise FileNotFoundError(
            f'Extraction strategy config not loaded for "{field}".'
        )
    return dict(config)


@lru_cache(maxsize=32)
def get_field_strategies(field: str) -> list[dict]:
    config = load_field_strategy_config(get_strategy_source(field))
    strategies = config.get("strategies", [])
    return sorted(strategies, key=lambda strategy: strategy.get("priority", 0), reverse=True)


@lru_cache(maxsize=32)
def load_field_value_extraction_config(field: str) -> dict:
    return dict(
        get_runtime_config().value_extraction_configs.get(
            field,
            {"version": 1, "field_name": field, "value_regexes": []},
        )
    )


@lru_cache(maxsize=32)
def load_field_normalization_config(field: str) -> dict:
    return dict(
        get_runtime_config().normalization_configs.get(
            field,
            {"version": 1, "field_name": field, "rules": []},
        )
    )


def get_field_value_regexes(field: str) -> list[str]:
    return _coerce_string_list(
        load_field_value_extraction_config(field).get("value_regexes")
    )


def get_compiled_field_value_regexes(field: str):
    return get_runtime_config().compiled_regex_cache.value_regexes.get(field, ())


def get_field_normalization_rules(field: str) -> list[dict]:
    rules = load_field_normalization_config(field).get("rules", [])
    return [rule for rule in rules if isinstance(rule, dict)]


def get_compiled_field_normalization_rules(field: str):
    return get_runtime_config().compiled_regex_cache.normalization_rules.get(field, ())


def get_compiled_strategy_patterns(
    field: str,
    strategy_id: str,
    key: str,
):
    return get_runtime_config().compiled_regex_cache.strategy_patterns(
        get_strategy_source(field),
        strategy_id,
        key,
    )


def get_compiled_signal_regex(field: str, signal_id: str):
    return (
        get_runtime_config()
        .compiled_regex_cache
        .signal_regexes
        .get(field, {})
        .get(signal_id)
    )


def get_compiled_flag_regex(field: str, flag_id: str):
    return (
        get_runtime_config()
        .compiled_regex_cache
        .flag_regexes
        .get(field, {})
        .get(flag_id)
    )


def get_compiled_expansion_trigger_regex(field: str, expansion_id: str):
    return (
        get_runtime_config()
        .compiled_regex_cache
        .expansion_trigger_regexes
        .get(field, {})
        .get(expansion_id)
    )


def get_compiled_expansion_definition_regexes(field: str, expansion_id: str):
    return (
        get_runtime_config()
        .compiled_regex_cache
        .expansion_definition_regexes
        .get(field, {})
        .get(expansion_id, ())
    )


@lru_cache(maxsize=32)
def load_candidate_support_config(name: str) -> dict:
    return dict(
        get_runtime_config().candidate_support_configs.get(
            name,
            {"version": 1, "support_rules": []},
        )
    )


def get_candidate_support_rules(name: str) -> list[dict]:
    rules = load_candidate_support_config(name).get("support_rules", [])
    return [rule for rule in rules if isinstance(rule, dict)]


@lru_cache(maxsize=1)
def load_llm_config() -> dict:
    return dict(get_runtime_config().llm_config)


@lru_cache(maxsize=32)
def load_partial_search_config(field: str) -> dict:
    return dict(
        get_runtime_config().partial_search_configs.get(
            field,
            {"version": 1, "field_name": field},
        )
    )


@lru_cache(maxsize=32)
def load_accuracy_check_config(field: str) -> dict:
    return dict(get_runtime_config().accuracy_check_configs.get(field, {}))


@lru_cache(maxsize=1)
def load_accuracy_check_configs() -> dict[str, dict]:
    return dict(get_runtime_config().accuracy_check_configs)


@lru_cache(maxsize=32)
def load_reference_mapping_config(name: str) -> dict:
    return dict(
        get_runtime_config().reference_mapping_configs.get(name, {"version": 1})
    )


@lru_cache(maxsize=128)
def get_field_strategy_map(field: str) -> dict[str, dict]:
    return {
        strategy["strategy_id"]: strategy
        for strategy in get_field_strategies(field)
    }


def get_strategy_value_regexes(field: str) -> list[str]:
    regexes: list[str] = []
    for strategy in get_field_strategies(field):
        regexes.extend(_coerce_string_list(strategy.get("match_regexes")))
    return regexes


def get_strategy_phrase_patterns(field: str) -> list[str]:
    patterns: list[str] = []
    for strategy in get_field_strategies(field):
        patterns.extend(strategy.get("phrase_patterns", []))
        patterns.extend(strategy.get("label_patterns", []))
    return patterns
