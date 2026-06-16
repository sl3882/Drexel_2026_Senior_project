from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from extractor.layers.reference_mapping import ReferenceMappingLayer
from extractor.lib.flags import FlagName, FlagStore, FlagType, make_flag
from extractor.lib.flow_manager import LayerName
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.layers.sub_layers.reference_mapping import (
    calendar_mapping,
    governing_law_mapping,
)


class ReferenceMappingTests(unittest.TestCase):
    def test_reference_mapping_layer_runs_required_mappings_with_isolated_flag_stores(
        self,
    ) -> None:
        runtime_config = SimpleNamespace(
            typed_extraction_profiles_config=SimpleNamespace(
                merged_profile=SimpleNamespace(
                    required_reference_mappings=(
                        "calendar_mapping",
                        "governing_law_mapping",
                    )
                )
            ),
            llm_config={"max_parallel_requests": 2},
        )
        layer = ReferenceMappingLayer(runtime_config)
        layer.calendar_mapping_sublayer = _FakeMappingSubLayer(
            "Calendar Mapping",
            calendar_mapping.CalendarMappingResult(
                records=[
                    calendar_mapping.CalendarMappingRecord(
                        business_day_text="Business Day means New York.",
                        model_response=calendar_mapping.CalendarMappingModelResponse(
                            locations=["New York"],
                            verified=True,
                        ),
                        matches=[
                            calendar_mapping.CalendarCodeMatch("New York", "US-NY")
                        ],
                    )
                ]
            ),
            "business_day_text",
        )
        layer.governing_law_mapping_sublayer = _FakeMappingSubLayer(
            "Governing Law Mapping",
            governing_law_mapping.GoverningLawMappingResult(
                records=[
                    governing_law_mapping.GoverningLawMappingRecord(
                        governing_law_text="Governed by New York law.",
                        model_response=governing_law_mapping.GoverningLawMappingModelResponse(
                            jurisdictions=["State of New York"],
                            verified=True,
                        ),
                        matches=[
                            governing_law_mapping.GoverningLawCodeMatch(
                                "State of New York",
                                "US-NY",
                            )
                        ],
                    )
                ]
            ),
            "governing_law",
        )
        single_report = SingleExtractionReport(input_link="fixture.htm")

        report = layer.run(single_report)

        self.assertEqual(LayerName.REFERENCE_MAPPING, report.layer_name)
        self.assertEqual(
            ["Calendar Mapping", "Governing Law Mapping", "Results"],
            [item.name for item in report.ordered_sublayer_reports],
        )
        self.assertEqual(ExtractionStatus.SUCCESS, report.extraction_status)
        self.assertEqual(
            [FlagName.MODEL_REVIEWED.value],
            [flag.name for flag in single_report.flag_store.flags("business_day_text")],
        )
        self.assertEqual(
            [FlagName.MODEL_REVIEWED.value],
            [flag.name for flag in single_report.flag_store.flags("governing_law")],
        )

    def test_calendar_mapping_is_case_insensitive_and_preserves_known_name(self) -> None:
        matches, unknown = calendar_mapping._calendar_mapping_from_locations(
            ["new york, new york", "Toronto"],
            {"location_mapping": {"New York": "US", "Toronto": "CA"}},
        )

        self.assertEqual(["New York", "Toronto"], [match.location for match in matches])
        self.assertEqual(["US", "CA"], [match.code for match in matches])
        self.assertEqual([], unknown)

    def test_calendar_mapping_keeps_unknown_locations_separate(self) -> None:
        matches, unknown = calendar_mapping._calendar_mapping_from_locations(
            ["New York", "Zurich"],
            {"location_mapping": {"New York": "US"}},
        )

        self.assertEqual(["New York"], [match.location for match in matches])
        self.assertEqual(["Zurich"], unknown)

    def test_calendar_prompt_includes_known_examples(self) -> None:
        prompt = calendar_mapping.build_calendar_mapping_prompt(
            "Business Day means a day banks are open in New York.",
            {"location_mapping": {"New York": "US", "London": "EN"}},
        )

        self.assertEqual(["New York", "London"], prompt.payload["known_examples"])

    def test_calendar_response_filters_non_calendar_office_phrases(self) -> None:
        response = calendar_mapping._response_from_model(
            {
                "locations": ["New York", "Corporate Trust Office of the Trustee"],
                "reason": "The text names these places.",
            },
            calendar_mapping.CalendarMappingPrompt(
                business_day_text="text",
                known_calendar_locations=["New York"],
                messages=[],
                payload={},
                prompt_chars=0,
            ),
            "model",
        )

        self.assertEqual(["New York"], response.locations)

    def test_calendar_response_parser_requires_locations_and_reason(self) -> None:
        parsed = calendar_mapping.parse_calendar_mapping_response(
            {"locations": ["London"], "reason": "London is named in the text."}
        )

        self.assertEqual(["London"], parsed.locations)
        with self.assertRaises(ValueError):
            calendar_mapping.parse_calendar_mapping_response({"locations": ["London"]})

    def test_governing_law_parser_accepts_known_classification(self) -> None:
        parsed = governing_law_mapping.parse_governing_law_mapping_response(
            {
                "classification": "governing_law",
                "jurisdictions": ["State of New York"],
                "reason": "The clause says it is governed by New York law.",
            }
        )

        self.assertEqual("governing_law", parsed.classification)
        self.assertEqual(["State of New York"], parsed.jurisdictions)

    def test_governing_law_parser_rejects_invalid_classification(self) -> None:
        with self.assertRaises(ValueError):
            governing_law_mapping.parse_governing_law_mapping_response(
                {
                    "classification": "venue",
                    "jurisdictions": ["New York"],
                    "reason": "Venue is not a supported mapping category.",
                }
            )

    def test_governing_law_prompt_includes_known_examples(self) -> None:
        prompt = governing_law_mapping.build_governing_law_mapping_prompt(
            "This indenture is governed by the laws of the State of New York.",
            {"location_mapping": {"State of New York": "US-NY", "Delaware": "US-DE"}},
        )

        self.assertEqual(
            ["State of New York", "Delaware"],
            prompt.payload["known_examples"],
        )

    def test_governing_law_mapping_is_case_insensitive_and_preserves_known_name(self) -> None:
        matches, unknown = governing_law_mapping._governing_law_mapping_from_jurisdictions(
            ["laws of the state of new york", "DELAWARE"],
            {
                "location_mapping": {
                    "Laws of the State of New York": "US-NY",
                    "Delaware": "US-DE",
                }
            },
        )

        self.assertEqual(
            ["Laws of the State of New York", "Delaware"],
            [match.jurisdiction for match in matches],
        )
        self.assertEqual(["US-NY", "US-DE"], [match.code for match in matches])
        self.assertEqual([], unknown)

    def test_governing_law_mapping_keeps_unknown_jurisdictions_separate(self) -> None:
        matches, unknown = governing_law_mapping._governing_law_mapping_from_jurisdictions(
            ["New York", "Atlantis"],
            {"location_mapping": {"New York": "US-NY"}},
        )

        self.assertEqual(["New York"], [match.jurisdiction for match in matches])
        self.assertEqual(["Atlantis"], unknown)

    def test_governing_law_known_jurisdictions_from_text_prefers_longest_per_code(self) -> None:
        found = governing_law_mapping._known_jurisdictions_from_text(
            "This note shall be governed by the laws of the State of New York.",
            {
                "location_mapping": {
                    "New York": "US-NY",
                    "State of New York": "US-NY",
                    "Laws of the State of New York": "US-NY",
                    "Delaware": "US-DE",
                }
            },
        )

        self.assertEqual(["Laws of the State of New York"], found)

    def test_governing_law_mapping_text_uses_all_resolved_values(self) -> None:
        record = SimpleNamespace(
            governing_law=SimpleNamespace(
                values=[
                    "This indenture is governed by the laws of the State of New York.",
                    "Other claims are governed by the laws of the Province of Ontario and the federal laws of Canada.",
                ],
                text="This indenture is governed by the laws of the State of New York.",
            )
        )

        text = governing_law_mapping._governing_law_text_for_mapping(record)
        found = governing_law_mapping._known_jurisdictions_from_text(
            text,
            {
                "location_mapping": {
                    "State of New York": "US-NY",
                    "Province of Ontario": "CA-ON",
                    "Federal laws of Canada": "CA",
                }
            },
        )

        self.assertCountEqual(
            ["State of New York", "Province of Ontario", "Federal laws of Canada"],
            found,
        )

    def test_governing_law_unmapped_jurisdiction_adds_warning_flag(self) -> None:
        flag_store = FlagStore()
        record = governing_law_mapping.GoverningLawMappingRecord(
            governing_law_text="This indenture is governed by the laws of Atlantis.",
            unknown_jurisdictions=["Atlantis"],
        )

        governing_law_mapping._store_mapping_flags(record, flag_store)

        flags = flag_store.flags("governing_law")
        self.assertEqual(1, len(flags))
        self.assertEqual(FlagName.GOVERNING_LAW_UNMAPPED_JURISDICTIONS.value, flags[0].name)
        self.assertEqual(FlagType.WARNING, flags[0].type)
        self.assertEqual(["Atlantis"], flags[0].details["jurisdictions"])

    def test_calendar_deterministic_mapping_is_unverified_manual_review(self) -> None:
        flag_store = FlagStore()
        record = calendar_mapping.CalendarMappingRecord(
            business_day_text="Business Day means a day banks are open in New York.",
            model_response=calendar_mapping._deterministic_calendar_mapping_response(
                ["New York"],
                {},
            ),
            matches=[calendar_mapping.CalendarCodeMatch("New York", "US")],
        )

        calendar_mapping._store_mapping_flags(record, flag_store)

        self.assertFalse(record.mapped)
        self.assertTrue(record.unverified)
        self.assertEqual("unverified_mapping", record.status)
        flags = flag_store.flags("business_day_text")
        self.assertEqual([FlagName.REFERENCE_MAPPING_UNVERIFIED.value], [flag.name for flag in flags])
        self.assertEqual(FlagType.MANUAL_REVIEW, flags[0].type)

    def test_calendar_known_text_uses_model_when_llm_configured(self) -> None:
        flag_store = FlagStore()
        record = SimpleNamespace(
            business_day_text=SimpleNamespace(
                text="Business Day means a day banks are open in New York."
            )
        )
        core_view = SimpleNamespace(resolved_bundle=SimpleNamespace(records=[record]))
        runtime_config = SimpleNamespace(
            reference_mapping_configs={"calendar": {"location_mapping": {"New York": "US"}}},
            llm_config={"model": "fixture"},
        )
        response = calendar_mapping.CalendarMappingModelResponse(
            locations=["New York"],
            reason="The text names New York.",
            model="fixture",
            verified=True,
        )

        with (
            patch.object(calendar_mapping, "latest_core_extraction_view", return_value=core_view),
            patch.object(calendar_mapping, "run_calendar_mapping_model", return_value=response) as run_model,
        ):
            result = calendar_mapping.map_business_day_calendars(
                SimpleNamespace(),
                flag_store,
                runtime_config,
            )

        run_model.assert_called_once()
        self.assertTrue(result.mapped)
        self.assertFalse(result.unverified)

    def test_governing_law_no_llm_keeps_known_values_unverified_without_model_call(self) -> None:
        flag_store = FlagStore()
        record = SimpleNamespace(
            governing_law=SimpleNamespace(
                values=["This indenture is governed by the laws of the State of New York."],
                text="",
            )
        )
        core_view = SimpleNamespace(resolved_bundle=SimpleNamespace(records=[record]))
        runtime_config = SimpleNamespace(
            reference_mapping_configs={
                "governing_law": {"location_mapping": {"State of New York": "US-NY"}}
            },
            llm_config={},
        )

        with (
            patch.object(governing_law_mapping, "latest_core_extraction_view", return_value=core_view),
            patch.object(governing_law_mapping, "run_governing_law_mapping_model") as run_model,
        ):
            result = governing_law_mapping.map_governing_law_jurisdictions(
                SimpleNamespace(),
                flag_store,
                runtime_config,
            )

        run_model.assert_not_called()
        self.assertFalse(result.mapped)
        self.assertTrue(result.unverified)
        self.assertEqual("unverified_mapping", result.records[0].status)
        flags = flag_store.flags("governing_law")
        self.assertEqual([FlagName.REFERENCE_MAPPING_UNVERIFIED.value], [flag.name for flag in flags])


class _FakeMappingSubLayer:
    def __init__(self, name: str, result, flag_field: str) -> None:
        self.name = name
        self.result = result
        self.flag_field = flag_field

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        flag_store.append(
            self.flag_field,
            make_flag(
                name=FlagName.MODEL_REVIEWED,
                label="Model Reviewed",
                message=f"{self.name} reviewed this mapping.",
                flag_type=FlagType.INFO,
                source_step=self.name,
            ),
        )
        return SubLayerReport(
            name=self.name,
            total_duration_ms=1.0,
            results=self.result,
            _extraction_status=ExtractionStatus.SUCCESS,
        )


if __name__ == "__main__":
    unittest.main()
