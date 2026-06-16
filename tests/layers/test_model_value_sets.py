from __future__ import annotations

from types import SimpleNamespace
import unittest

from extractor.layers.sub_layers.accuracy_check.excerpt import (
    AccuracyCheckExcerptBundle,
    BuildAccuracyCheckExcerptSubLayer,
    build_accuracy_check_excerpt,
)
from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckDecision,
    parse_accuracy_check_response,
)
from extractor.layers.sub_layers.accuracy_check.prompt_generation import (
    AccuracyCheckPromptBundle,
    AccuracyCheckPromptGenerationSubLayer,
)
from extractor.lib.flags import FlagStore
from extractor.layers.sub_layers.partial_search.model_response import (
    PartialSearchDecision,
    parse_partial_search_response,
)
from extractor.text.normalization import typed_result
from extractor.lib.reports.single_extraction_report import SingleExtractionReport


class ModelValueSetTests(unittest.TestCase):
    def test_accuracy_excerpt_matches_normalized_maturity_to_month_name_text(
        self,
    ) -> None:
        blocks = [
            SimpleNamespace(
                block_id="blk_2028",
                order=1,
                block_type="paragraph",
                source_path="source-2028",
                text="The first series will mature on May 15, 2028.",
            ),
            SimpleNamespace(
                block_id="blk_large",
                order=2,
                block_type="paragraph",
                source_path="source-large",
                text="Unrelated long paragraph. " * 40,
            ),
            SimpleNamespace(
                block_id="blk_2030",
                order=3,
                block_type="paragraph",
                source_path="source-2030",
                text="The second series will mature on May 15, 2030.",
            ),
        ]
        core_extraction = SimpleNamespace(
            structured_doc=SimpleNamespace(blocks=blocks),
        )

        result = build_accuracy_check_excerpt(
            core_extraction,
            "maturity_date",
            {
                "target": "Maturity",
                "task": "Check maturity.",
                "excerpt": {"window_char_budget": 1800, "max_excerpt_chars": 4500},
            },
            ("05/15/2030",),
            source_path="source-2028",
        )

        self.assertIn("May 15, 2030", result.payload["excerpt"])
        self.assertNotIn("May 15, 2028", result.payload["excerpt"])

    def test_accuracy_excerpt_combines_multi_values_in_one_context(self) -> None:
        block = SimpleNamespace(
            block_id="blk_series",
            order=1,
            block_type="paragraph",
            source_path="series-source",
            text="The notes include 2028 Notes and 2030 Notes.",
        )
        core_extraction = SimpleNamespace(
            structured_doc=SimpleNamespace(blocks=[block]),
            resolved_bundle=SimpleNamespace(
                records=[
                    SimpleNamespace(
                        maturity_date=SimpleNamespace(
                            values=["2028", "2030", "2030"]
                        )
                    )
                ]
            ),
        )

        report = BuildAccuracyCheckExcerptSubLayer(
            core_extraction,
            [
                (
                    "maturity_date",
                    {
                        "field_name": "maturity_date",
                        "target": "Maturity",
                        "task": "Check maturity.",
                    },
                )
            ],
        ).run(SingleExtractionReport(input_link="fixture.htm"), FlagStore())

        excerpts = typed_result(report.results, AccuracyCheckExcerptBundle).excerpts
        self.assertEqual(1, len(excerpts))
        self.assertEqual(("2028", "2030"), excerpts[0].selected_values)
        self.assertEqual(1, len(excerpts[0].payload["_source_blocks"]))
        self.assertIn("2028 Notes", excerpts[0].payload["excerpt"])
        self.assertIn("2030 Notes", excerpts[0].payload["excerpt"])

    def test_accuracy_excerpt_trim_keeps_all_selected_values(self) -> None:
        long_text = (
            "The 2027 Notes are listed here. "
            + ("unrelated disclosure text. " * 120)
            + "The 2059 Notes are listed here."
        )
        block = SimpleNamespace(
            block_id="blk_large",
            order=1,
            block_type="paragraph",
            source_path="large-source",
            text=long_text,
        )
        core_extraction = SimpleNamespace(
            structured_doc=SimpleNamespace(blocks=[block]),
        )

        result = build_accuracy_check_excerpt(
            core_extraction,
            "maturity_date",
            {
                "target": "Maturity",
                "task": "Check maturity.",
                "excerpt": {"window_char_budget": 1800, "max_excerpt_chars": 4500},
            },
            ("2027", "2059"),
        )

        self.assertIn("2027 Notes", result.payload["excerpt"])
        self.assertIn("2059 Notes", result.payload["excerpt"])
        self.assertLess(len(result.payload["excerpt"]), len(long_text))

    def test_accuracy_prompt_keeps_multi_values_in_one_prompt(self) -> None:
        contexts = [
            SimpleNamespace(
                field_name="maturity_date",
                target="Maturity",
                task="Check maturity.",
                selected_value="05/15/2028",
                selected_values=("05/15/2028", "05/15/2030"),
                config={},
                payload={
                    "field": "maturity_date",
                    "excerpt": "Series mature on May 15, 2028 and May 15, 2030.",
                },
                skipped=False,
            )
        ]

        report = AccuracyCheckPromptGenerationSubLayer(
            contexts,
            {"model": "fixture"},
        ).run(
            SingleExtractionReport(input_link="fixture.htm"),
            FlagStore(),
        )

        prompts = typed_result(report.results, AccuracyCheckPromptBundle).prompts
        self.assertEqual(1, len(prompts))
        self.assertEqual(("05/15/2028", "05/15/2030"), prompts[0].selected_values)
        self.assertIn("May 15, 2028", prompts[0].payload["excerpt"])
        self.assertIn("May 15, 2030", prompts[0].payload["excerpt"])
        self.assertEqual(
            ["v1", "v2"],
            [item["id"] for item in prompts[0].payload["selected_values"]],
        )

    def test_accuracy_prompt_deduplicates_selected_values_before_ids(self) -> None:
        context = SimpleNamespace(
            field_name="coupon_rate",
            target="Coupon",
            task="Check coupon.",
            selected_values=("1.125%", "1.125", "2.000%"),
            config={},
            payload={"field": "coupon_rate", "excerpt": "Coupons are 1.125% and 2.000%."},
            skipped=False,
        )

        report = AccuracyCheckPromptGenerationSubLayer(
            [context],
            {"model": "fixture"},
        ).run(SingleExtractionReport(input_link="fixture.htm"), FlagStore())

        prompts = typed_result(report.results, AccuracyCheckPromptBundle).prompts
        self.assertEqual(("1.125%", "2.000%"), prompts[0].selected_values)
        self.assertEqual(
            [{"id": "v1", "value": "1.125%"}, {"id": "v2", "value": "2.000%"}],
            prompts[0].payload["selected_values"],
        )

    def test_partial_search_accepts_multiple_values(self) -> None:
        parsed = parse_partial_search_response(
            "maturity_date",
            {
                "field": "maturity_date",
                "decision": "data_exists",
                "values": [
                    "September 14, 2033",
                    "September 14, 2051",
                    "September 14, 2033",
                ],
                "reason": "The excerpt lists multiple maturity dates.",
            },
        )

        self.assertEqual(parsed.decision, PartialSearchDecision.DATA_EXISTS)
        self.assertEqual(
            parsed.values,
            ("September 14, 2033", "September 14, 2051"),
        )

    def test_partial_search_keeps_single_value_response_compatible(self) -> None:
        parsed = parse_partial_search_response(
            "issuer_name",
            {
                "field": "issuer_name",
                "decision": "data_exists",
                "value": "Eli Lilly and Company",
                "reason": "The excerpt names the issuer.",
            },
        )

        self.assertEqual(parsed.values, ("Eli Lilly and Company",))
        self.assertEqual(parsed.best_value, "Eli Lilly and Company")

    def test_accuracy_check_accepts_per_value_decisions(self) -> None:
        parsed = parse_accuracy_check_response(
            "maturity_date",
            {
                "field": "maturity_date",
                "values": [
                    {
                        "value": "September 14, 2033",
                        "decision": "valid",
                        "reason": "The excerpt names this maturity date.",
                    },
                    {
                        "value": "September 14, 2051",
                        "decision": "invalid",
                        "reason": "This date is not tied to the selected field.",
                    },
                ],
                "reason": "One selected value is not independently valid.",
            },
        )

        self.assertEqual(parsed.decision, AccuracyCheckDecision.INVALID)
        self.assertEqual(len(parsed.value_results), 2)

    def test_accuracy_check_maps_value_ids_to_selected_values(self) -> None:
        long_clause = (
            "This Supplemental Indenture and the Notes shall be governed by and "
            "construed in accordance with the law of the State of New York."
        )
        parsed = parse_accuracy_check_response(
            "governing_law",
            {
                "field": "governing_law",
                "values": [
                    {
                        "id": "v1",
                        "decision": "valid",
                        "reason": "The excerpt verifies this clause.",
                    }
                ],
                "reason": "The selected clause is verified.",
            },
            selected_value_map={"v1": long_clause},
        )

        self.assertEqual(parsed.decision, AccuracyCheckDecision.VALID)
        self.assertEqual(parsed.value_results[0].value, long_clause)
        self.assertEqual(parsed.value_results[0].value_id, "v1")

    def test_accuracy_check_maps_single_value_top_level_decision(self) -> None:
        parsed = parse_accuracy_check_response(
            "maturity_date",
            {
                "field": "maturity_date",
                "decision": "invalid",
                "reason": "The excerpt does not verify this date.",
            },
            selected_value_map={"v1": "05/15/2030"},
        )

        self.assertEqual(parsed.decision, AccuracyCheckDecision.INVALID)
        self.assertEqual(1, len(parsed.value_results))
        self.assertEqual("05/15/2030", parsed.value_results[0].value)
        self.assertEqual(AccuracyCheckDecision.INVALID, parsed.value_results[0].decision)

    def test_accuracy_check_rejects_missing_value_id(self) -> None:
        with self.assertRaises(ValueError):
            parse_accuracy_check_response(
                "governing_law",
                {
                    "field": "governing_law",
                    "values": [
                        {
                            "id": "v1",
                            "decision": "valid",
                            "reason": "Only one id was returned.",
                        }
                    ],
                    "reason": "Incomplete response.",
                },
                selected_value_map={"v1": "First value", "v2": "Second value"},
            )


if __name__ == "__main__":
    unittest.main()
