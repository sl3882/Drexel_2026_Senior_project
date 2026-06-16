from __future__ import annotations

from dataclasses import dataclass, field
import unittest

from extractor.runtime.config import (
    load_runtime_config,
    set_runtime_config,
    with_active_extraction_profiles,
)
from extractor.lib.flags import FlagName
from extractor.lib.flow_manager import LayerName
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import SingleExtractionReport
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.layers.sub_layers.reference_mapping.calendar_mapping import (
    CalendarCodeMatch,
    CalendarMappingRecord,
    CalendarMappingResult,
)
from extractor.layers.sub_layers.reference_mapping.governing_law_mapping import (
    GoverningLawMappingResult,
)
from extractor.layers.sub_layers.reference_mapping.results import ReferenceMappingResult
from extractor.layers.sub_layers.extraction_result import rule_check


FIELD_NAMES = (
    "business_day_text",
    "security_description",
    "issuer_name",
    "coupon_rate",
    "maturity_date",
    "issue_size",
    "governing_law",
    "cusip",
    "isin",
)


@dataclass
class FakeResolvedField:
    values: list[str] = field(default_factory=list)


@dataclass
class FakeResolvedBundle:
    records: list[object]


@dataclass
class FakeCoreExtractionView:
    resolved_bundle: FakeResolvedBundle


class PatchModule:
    def __init__(self, module, **patches) -> None:
        self.module = module
        self.patches = patches
        self.originals = {}

    def __enter__(self):
        for name, value in self.patches.items():
            self.originals[name] = getattr(self.module, name)
            setattr(self.module, name, value)

    def __exit__(self, exc_type, exc, traceback):
        for name, value in self.originals.items():
            setattr(self.module, name, value)


class ExtractionProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_runtime_config = load_runtime_config()

    def tearDown(self) -> None:
        set_runtime_config(self.base_runtime_config)

    def test_payment_calendar_requires_business_day_and_calendar_mapping(self) -> None:
        self._activate_profiles("payment_calendar")
        checks = self._rule_checks(
            missing_fields={"business_day_text"},
            found_fields={"security_description", "issuer_name", "maturity_date", "cusip"},
        )

        business_day = self._row(checks, "business_day_text")
        self.assertTrue(business_day.required_for_acceptance)
        self.assertTrue(business_day.causes_failure)
        self.assertEqual(
            [FlagName.MISSING_REQUIRED_FIELD.value],
            [flag.name for flag in business_day.flags],
        )

        mapping_flags = rule_check._reference_mapping_flags(
            SingleExtractionReport(input_link="fixture.htm")
        )
        self.assertEqual(["calendar_mapping"], [flag.details["mapping"] for _, flag in mapping_flags])
        self.assertEqual(["business_day_text"], [field for field, _ in mapping_flags])

    def test_governing_law_requires_governing_law_and_mapping(self) -> None:
        self._activate_profiles("governing_law")
        checks = self._rule_checks(missing_fields={"governing_law"})

        governing_law = self._row(checks, "governing_law")
        self.assertTrue(governing_law.required_for_acceptance)
        self.assertTrue(governing_law.causes_failure)

        mapping_flags = rule_check._reference_mapping_flags(
            SingleExtractionReport(input_link="fixture.htm")
        )
        self.assertEqual(
            ["governing_law_mapping"],
            [flag.details["mapping"] for _, flag in mapping_flags],
        )
        self.assertEqual(["governing_law"], [field for field, _ in mapping_flags])

    def test_payment_calendar_does_not_fail_on_missing_governing_law(self) -> None:
        self._activate_profiles("payment_calendar")
        checks = self._rule_checks(
            missing_fields={"governing_law"},
            found_fields={"business_day_text", "security_description", "issuer_name", "maturity_date", "cusip"},
        )

        governing_law = self._row(checks, "governing_law")
        self.assertFalse(governing_law.required_for_acceptance)
        self.assertFalse(governing_law.causes_failure)

    def test_governing_law_does_not_fail_on_missing_business_day_or_calendar(self) -> None:
        self._activate_profiles("governing_law")
        checks = self._rule_checks(
            missing_fields={"business_day_text"},
            found_fields={"governing_law"},
        )

        business_day = self._row(checks, "business_day_text")
        self.assertFalse(business_day.required_for_acceptance)
        self.assertFalse(business_day.causes_failure)

        mapping_flags = rule_check._reference_mapping_flags(
            SingleExtractionReport(input_link="fixture.htm")
        )
        self.assertEqual(
            ["governing_law_mapping"],
            [flag.details["mapping"] for _, flag in mapping_flags],
        )

    def test_merged_profiles_require_both_sets_automatically(self) -> None:
        runtime_config = self._activate_profiles("payment_calendar", "governing_law")
        profile = runtime_config.typed_extraction_profiles_config.merged_profile

        self.assertIn("business_day_text", profile.required_fields)
        self.assertIn("governing_law", profile.required_fields)
        self.assertIn("calendar_mapping", profile.required_reference_mappings)
        self.assertIn("governing_law_mapping", profile.required_reference_mappings)

        checks = self._rule_checks(missing_fields={"business_day_text", "governing_law"})
        self.assertTrue(self._row(checks, "business_day_text").causes_failure)
        self.assertTrue(self._row(checks, "governing_law").causes_failure)

        mapping_flags = rule_check._reference_mapping_flags(
            SingleExtractionReport(input_link="fixture.htm")
        )
        self.assertEqual(
            ["calendar_mapping", "governing_law_mapping"],
            [flag.details["mapping"] for _, flag in mapping_flags],
        )

    def test_required_mapping_found_without_model_verification_fails_rule_check(self) -> None:
        self._activate_profiles("payment_calendar")
        single_report = SingleExtractionReport(input_link="fixture.htm")
        layer_report = LayerReport(
            layer_name=LayerName.REFERENCE_MAPPING,
            total_duration_ms=0.0,
            total_sublayer_count=1,
            description=LayerInfo("", ""),
        )
        layer_report.add_sublayer_report(
            SubLayerReport(
                name="Results",
                total_duration_ms=0.0,
                results=ReferenceMappingResult(
                    calendar_mapping=CalendarMappingResult(
                        records=[
                            CalendarMappingRecord(
                                business_day_text="Business Day means New York.",
                                matches=[CalendarCodeMatch("New York", "US")],
                            )
                        ]
                    ),
                    governing_law_mapping=GoverningLawMappingResult(),
                    required_mappings=("calendar_mapping",),
                ),
            )
        )
        single_report.add_layer_report(layer_report)

        mapping_flags = rule_check._reference_mapping_flags(single_report)

        self.assertEqual(
            [FlagName.REFERENCE_MAPPING_UNVERIFIED.value],
            [flag.name for _, flag in mapping_flags],
        )
        self.assertEqual(["calendar_mapping"], [flag.details["mapping"] for _, flag in mapping_flags])

    def test_missing_cusip_and_isin_is_warning_not_failure(self) -> None:
        self._activate_profiles("payment_calendar")
        checks = self._rule_checks(
            found_fields={
                "business_day_text",
                "security_description",
                "issuer_name",
                "maturity_date",
            },
        )

        cusip = self._row(checks, "cusip")
        isin = self._row(checks, "isin")

        self.assertFalse(cusip.required_for_acceptance)
        self.assertFalse(isin.required_for_acceptance)
        self.assertFalse(cusip.causes_failure)
        self.assertFalse(isin.causes_failure)
        self.assertEqual([], [flag.name for flag in cusip.flags])
        identifier_warning = rule_check._missing_identifier_warning(
            self._resolved_record(
                {
                    "business_day_text",
                    "security_description",
                    "issuer_name",
                    "maturity_date",
                }
            )
        )
        self.assertEqual(FlagName.BOTH_IDENTIFIERS_MISSING.value, identifier_warning.name)
        self.assertNotIn("field", identifier_warning.details)

    def _activate_profiles(self, *profiles: str):
        runtime_config = with_active_extraction_profiles(
            self.base_runtime_config,
            tuple(profiles),
        )
        set_runtime_config(runtime_config)
        return runtime_config

    def _rule_checks(
        self,
        *,
        missing_fields: set[str] | None = None,
        found_fields: set[str] | None = None,
    ):
        missing_fields = missing_fields or set()
        found_fields = found_fields or (set(FIELD_NAMES) - missing_fields)
        resolved = self._resolved_record(found_fields)
        core_view = FakeCoreExtractionView(FakeResolvedBundle([resolved]))
        with PatchModule(rule_check, load_accuracy_check_configs=lambda: {}):
            return rule_check.run_extraction_result_rule_check(core_view)

    def _resolved_record(self, found_fields: set[str]):
        resolved = type("FakeResolvedRecord", (), {})()
        for field_name in FIELD_NAMES:
            value = f"{field_name} value" if field_name in found_fields else ""
            setattr(
                resolved,
                field_name,
                FakeResolvedField([value] if value else []),
            )
        return resolved

    def _row(self, rows, field_name: str):
        for row in rows:
            if row.field == field_name:
                return row
        raise AssertionError(f"Missing rule-check row for {field_name}.")


if __name__ == "__main__":
    unittest.main()
