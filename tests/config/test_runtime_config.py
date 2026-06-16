from __future__ import annotations

import unittest

from extractor.runtime.config import (
    get_active_extraction_profiles,
    load_runtime_config,
    set_runtime_config,
    use_runtime_config,
    with_active_extraction_profiles,
)
from extractor.runtime.config.runtime import _merge_run_config


class RuntimeConfigTests(unittest.TestCase):
    def test_local_api_key_survives_empty_run_api_key(self) -> None:
        merged = _merge_run_config(
            {"llm": {"providers": {"ollama_cloud": {"api_key": "local-secret"}}}},
            {"llm": {"providers": {"ollama_cloud": {"api_key": ""}}}},
        )

        self.assertEqual(
            "local-secret",
            merged["llm"]["providers"]["ollama_cloud"]["api_key"],
        )

    def test_run_api_key_overrides_local_api_key_when_present(self) -> None:
        merged = _merge_run_config(
            {"llm": {"providers": {"ollama_cloud": {"api_key": "local-secret"}}}},
            {"llm": {"providers": {"ollama_cloud": {"api_key": "run-secret"}}}},
        )

        self.assertEqual(
            "run-secret",
            merged["llm"]["providers"]["ollama_cloud"]["api_key"],
        )

    def test_use_runtime_config_scopes_cached_accessors(self) -> None:
        base_config = load_runtime_config()
        set_runtime_config(base_config)
        default_profiles = get_active_extraction_profiles()
        override_config = with_active_extraction_profiles(
            base_config,
            ["governing_law"],
        )

        with use_runtime_config(override_config):
            self.assertEqual(("governing_law",), get_active_extraction_profiles())

        self.assertEqual(default_profiles, get_active_extraction_profiles())


if __name__ == "__main__":
    unittest.main()
