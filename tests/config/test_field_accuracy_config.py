from __future__ import annotations

import json
from pathlib import Path
import unittest

CONFIG_DIR = Path(__file__).resolve().parents[2] / "extractor" / "config"


class FieldAccuracyConfigTests(unittest.TestCase):
    def test_issue_size_is_accuracy_checked_but_not_required_for_acceptance(self) -> None:
        field_rules = json.loads((CONFIG_DIR / "field_rules.json").read_text())
        profiles = json.loads((CONFIG_DIR / "extraction_profiles.json").read_text())

        self.assertTrue(
            field_rules["fields"]["issue_size"]["accuracy_check_required"]
        )
        for profile in profiles["profiles"].values():
            self.assertIn("issue_size", profile["output_fields"])
            self.assertNotIn("issue_size", profile["required_fields"])

    def test_issue_size_model_configs_reject_denomination_like_amounts(self) -> None:
        accuracy_config = json.loads(
            (CONFIG_DIR / "accuracy_check" / "issue_size.json").read_text()
        )
        partial_config = json.loads(
            (CONFIG_DIR / "partial_search" / "issue_size.json").read_text()
        )

        for config in (accuracy_config, partial_config):
            task = config["task"].casefold()
            self.assertIn("aggregate", task)
            self.assertIn("denomination", task)
            self.assertIn("threshold", task)
            self.assertIn("permitted multiples", task)

    def test_issuer_model_configs_prefer_issuer_company_over_guarantor(self) -> None:
        accuracy_config = json.loads(
            (CONFIG_DIR / "accuracy_check" / "issuer_name.json").read_text()
        )
        partial_config = json.loads(
            (CONFIG_DIR / "partial_search" / "issuer_name.json").read_text()
        )

        for config in (accuracy_config, partial_config):
            task = config["task"].casefold()
            self.assertIn("company or issuer", task)
            self.assertIn("guarantor", task)
            self.assertIn("not the guarantor", task)


if __name__ == "__main__":
    unittest.main()
