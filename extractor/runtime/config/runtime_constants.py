from __future__ import annotations

import os

PROJECT_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..")
)
CONFIG_DIR = os.path.join(PROJECT_ROOT, "extractor", "config")
DEFINITIONS_CONFIG_DIR = CONFIG_DIR
RUN_CONFIG_PATH = os.path.join(PROJECT_ROOT, "run.toml")
LOCAL_RUN_CONFIG_PATH = os.path.join(PROJECT_ROOT, "run.local.toml")
KNOWN_LAYER_NAMES = {
    "Entry",
    "Preprocess File",
    "Core Extraction",
    "Partial Search",
    "Accuracy Check",
    "Reference Mapping",
    "Extraction Result",
}
STRATEGY_REQUIRED_KEYS = {
    "strategy_id",
    "search_mode",
    "description",
    "priority",
}
STRATEGY_MODE_REQUIRED_KEYS = {
    "title_regex": {"match_regexes"},
    "block_regex": {"match_regexes"},
    "top_blocks_regex": {"match_regexes"},
    "section_then_block_regex": {"match_regexes"},
    "neighbor_block": {"label_patterns", "relation"},
    "css_text": {"container_selector"},
    "label_value_pair": {"container_selector", "label_selector", "value_selector", "label_patterns"},
    "regex_near_phrase": {"phrase_patterns"},
    "regex_near_label": {"label_patterns", "match_regexes", "relation"},
    "keyword_context": {"keywords", "context"},
    "rule_match": {"output_label"},
}
FIELD_REQUIRED_KEYS = {
    "version",
    "field_name",
}
FIELD_SECTION_KEYS = {
    "acceptance",
    "candidate_policy",
    "scoring",
    "validation",
    "normalization",
    "resolution",
    "behavior",
}
KNOWN_REFERENCE_MAPPING_NAMES = {
    "calendar_mapping",
    "governing_law_mapping",
}
REFERENCE_MAPPING_CONFIG_KEYS = {
    "calendar_mapping": "calendar",
    "governing_law_mapping": "governing_law",
}


