from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re
import tomllib
import unittest

from extractor.runtime.config.runtime_loading import (
    _load_input_output_config_from_run,
    _load_layers_config_from_run,
    _load_llm_config_from_run,
)
from extractor.runtime.config.runtime_validation import (
    _validate_extraction_profiles_config,
    _validate_field_config,
    _validate_field_rules_config,
    _validate_named_field_config,
    _validate_startup_input_output_config,
    _validate_startup_llm_config,
    _validate_strategy_config,
)
from extractor.runtime.config.types import ReferenceMappingConfig


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "extractor" / "config"
DEFINITIONS_DIR = CONFIG_DIR
RUN_CONFIG_PATH = PROJECT_ROOT / "run.toml"
LOCAL_ONLY_CONFIGS = {PROJECT_ROOT / "run.local.toml"}


class ConfigSchemaValidationTests(unittest.TestCase):
    def test_every_checked_in_json_and_toml_config_parses(self) -> None:
        config_paths = [
            path
            for path in [*sorted(CONFIG_DIR.rglob("*")), RUN_CONFIG_PATH]
            if path.suffix in {".json", ".toml"} and path not in LOCAL_ONLY_CONFIGS
        ]
        self.assertGreater(len(config_paths), 50)

        for path in config_paths:
            with self.subTest(path=_relative(path)):
                if path.suffix == ".json":
                    data = _load_json_object(path)
                    self.assert_valid_version(data, path)
                else:
                    data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
                    self.assertIsInstance(data, dict)

    def test_every_json_definition_file_matches_expected_schema(self) -> None:
        json_paths = sorted(DEFINITIONS_DIR.rglob("*.json"))
        self.assertGreater(len(json_paths), 50)

        for path in json_paths:
            with self.subTest(path=_relative(path)):
                data = _load_json_object(path)
                _validate_definition_json(path, data)
                _assert_regex_values_compile(path, data)

    def test_run_toml_matches_runtime_schema(self) -> None:
        run_config = tomllib.loads(RUN_CONFIG_PATH.read_text(encoding="utf-8-sig"))
        profiles = _load_json_object(DEFINITIONS_DIR / "extraction_profiles.json")

        layers_config = _load_layers_config_from_run(deepcopy(run_config))
        llm_config = _load_llm_config_from_run(deepcopy(run_config))
        input_output_config = _load_input_output_config_from_run(deepcopy(run_config))

        _validate_startup_llm_config(llm_config)
        _validate_startup_input_output_config(input_output_config)

        self.assertEqual(
            run_config["llm"]["max_parallel_requests"],
            llm_config["max_parallel_requests"],
        )
        active_profiles = run_config.get("active_profiles", [])
        self.assertIsInstance(active_profiles, list)
        for profile_name in active_profiles:
            self.assertIn(profile_name, profiles["profiles"])
        self.assertIn("activatable_layers", layers_config)
        self.assertEqual(
            run_config["app"]["max_file_limit"],
            input_output_config["max_input_records"],
        )

    def assert_valid_version(self, data: dict, path: Path) -> None:
        self.assertIn("version", data, msg=f"{_relative(path)} must define version")
        self.assertIsInstance(
            data["version"],
            int,
            msg=f"{_relative(path)} version must be an integer",
        )


def _validate_definition_json(path: Path, data: dict) -> None:
    relative = path.relative_to(DEFINITIONS_DIR)
    directory = relative.parts[0] if len(relative.parts) > 1 else ""
    stem = path.stem

    if relative == Path("manifest.json"):
        _validate_manifest(data)
        return
    if relative == Path("shared.json"):
        _validate_shared(data)
        return
    if relative == Path("sections.json"):
        _validate_sections(data)
        return
    if relative == Path("field_rules.json"):
        _validate_field_rules_config(deepcopy(data))
        return
    if relative == Path("extraction_profiles.json"):
        _validate_extraction_profiles_config(deepcopy(data))
        return

    if directory == "field_policy":
        _validate_field_config(deepcopy(data))
        return
    if directory == "extraction_strategies":
        expected_field = str(data.get("field") or stem)
        if stem != "_template":
            expected_field = stem
        _validate_strategy_config(expected_field, deepcopy(data))
        return
    if directory in {
        "accuracy_check",
        "normalization",
        "partial_search",
        "value_extraction",
    }:
        expected_field = str(data.get("field_name") or stem)
        if stem != "_template":
            expected_field = stem
        _validate_named_field_config(expected_field, deepcopy(data))
        return
    if directory == "reference_mapping":
        _validate_reference_mapping(stem, data)
        return
    if directory == "candidate_support":
        _validate_candidate_support(data)
        return

    raise AssertionError(f"No config schema test registered for {_relative(path)}")


def _validate_manifest(data: dict) -> None:
    structure = data.get("structure")
    self_description = data.get("description")
    if not isinstance(structure, dict) or not structure:
        raise AssertionError("manifest.json must define a non-empty structure object")
    if not isinstance(self_description, str) or not self_description.strip():
        raise AssertionError("manifest.json must define a description")
    for relative_path in structure.values():
        target = DEFINITIONS_DIR / str(relative_path)
        if not target.exists():
            raise AssertionError(f"manifest.json references missing path: {relative_path}")


def _validate_shared(data: dict) -> None:
    candidate_defaults = data.get("candidate_defaults")
    if not isinstance(candidate_defaults, dict):
        raise AssertionError("shared.json must define candidate_defaults")
    max_candidates = candidate_defaults.get("max_candidates_per_field")
    if not isinstance(max_candidates, int) or max_candidates < 1:
        raise AssertionError("shared.json candidate max must be a positive integer")


def _validate_sections(data: dict) -> None:
    sections = data.get("sections")
    if not isinstance(sections, dict) or not sections:
        raise AssertionError("sections.json must define sections")
    for name, config in sections.items():
        if not isinstance(name, str) or not name:
            raise AssertionError("sections.json contains an invalid section name")
        if not isinstance(config, dict):
            raise AssertionError(f'sections.json section "{name}" must be an object')
        selector_type = config.get("selector_type")
        if selector_type not in {"all_blocks", "block_slice"}:
            raise AssertionError(
                f'sections.json section "{name}" has invalid selector_type'
            )
        if selector_type == "block_slice":
            for key in ("start", "limit"):
                value = config.get(key)
                if not isinstance(value, int) or value < 0:
                    raise AssertionError(
                        f'sections.json section "{name}.{key}" must be non-negative int'
                    )


def _validate_reference_mapping(stem: str, data: dict) -> None:
    typed = ReferenceMappingConfig.from_dict(data)
    if typed.mapping_name != stem:
        raise AssertionError(
            f'reference mapping "{stem}" must have mapping_name "{stem}"'
        )
    if not typed.location_mapping:
        raise AssertionError(f'reference mapping "{stem}" must define location_mapping')
    for location, code in typed.location_mapping.items():
        if not str(location).strip() or not str(code).strip():
            raise AssertionError(
                f'reference mapping "{stem}" contains empty location/code'
            )


def _validate_candidate_support(data: dict) -> None:
    rules = data.get("support_rules")
    if not isinstance(rules, list) or not rules:
        raise AssertionError("candidate support config must define support_rules")
    for rule in rules:
        if not isinstance(rule, dict):
            raise AssertionError("candidate support rule must be an object")
        for key in ("support_id", "source_field", "target_field", "reason"):
            if not isinstance(rule.get(key), str) or not rule[key].strip():
                raise AssertionError(f"candidate support rule missing {key}")
        score = rule.get("score")
        if not isinstance(score, (int, float)):
            raise AssertionError("candidate support rule score must be numeric")


def _assert_regex_values_compile(path: Path, data: object) -> None:
    for key, value in _walk_config(data):
        if not _regex_key(key):
            continue
        patterns = value if isinstance(value, list) else [value]
        for pattern in patterns:
            if isinstance(pattern, str):
                try:
                    re.compile(pattern)
                except re.error as exc:
                    raise AssertionError(
                        f"{_relative(path)} has invalid regex in {key}: {exc}"
                    ) from exc


def _regex_key(key: str) -> bool:
    return (
        key == "regex"
        or key.endswith("_regex")
        or key.endswith("_regexes")
        or key in {"match_regexes", "label_patterns", "phrase_patterns"}
    )


def _walk_config(value: object):
    if isinstance(value, dict):
        for key, child in value.items():
            yield str(key), child
            yield from _walk_config(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_config(child)


def _load_json_object(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise AssertionError(f"{_relative(path)} must contain a JSON object")
    return data


def _relative(path: Path) -> str:
    return str(path.relative_to(PROJECT_ROOT))


if __name__ == "__main__":
    unittest.main()
