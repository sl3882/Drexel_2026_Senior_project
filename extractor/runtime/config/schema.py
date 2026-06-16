from __future__ import annotations

from dataclasses import dataclass

from extractor.runtime.config.types import (
    ExtractionProfilesConfig,
    FieldRulesConfig,
    InputOutputConfig,
    LayersConfig,
    LlmConfig,
    ReferenceMappingConfig,
)
from extractor.runtime.config.compiled_regex import CompiledRegexCache


@dataclass(frozen=True)
class RuntimeConfig:
    run_config: dict
    definitions_config_id: str
    definitions_config_dir: str
    manifest_config: dict
    shared_config: dict
    fields_config: dict
    field_definition_map: dict[str, dict]
    extraction_profiles_config: dict
    sections_config: dict
    layers_config: dict
    field_rules_config: dict
    strategy_configs: dict[str, dict]
    value_extraction_configs: dict[str, dict]
    normalization_configs: dict[str, dict]
    candidate_support_configs: dict[str, dict]
    partial_search_configs: dict[str, dict]
    accuracy_check_configs: dict[str, dict]
    reference_mapping_configs: dict[str, dict]
    input_output_config: dict
    llm_config: dict
    typed_layers_config: LayersConfig
    typed_extraction_profiles_config: ExtractionProfilesConfig
    typed_field_rules_config: FieldRulesConfig
    typed_llm_config: LlmConfig | None
    typed_input_output_config: InputOutputConfig
    typed_reference_mapping_configs: dict[str, ReferenceMappingConfig]
    compiled_regex_cache: CompiledRegexCache
