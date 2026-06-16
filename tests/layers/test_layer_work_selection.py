from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
import unittest

from extractor.layers.accuracy_check import (
    _fields_to_check,
    _model_handled_fields,
)
from extractor.layers.partial_search import (
    fields_for_partial_search,
    recoverable_accuracy_fields_for_partial_search,
)
from extractor.state.extraction import latest_core_extraction_view
from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckDecision,
    AccuracyCheckResult,
    AccuracyCheckValueResult,
    _result_from_model_response,
)
from extractor.layers.sub_layers.accuracy_check.results import (
    AccuracyCheckLayerResult,
    apply_accuracy_check_results,
)
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedBusinessDay,
    ResolvedCoupon,
    ResolvedCusip,
    ResolvedExtractionRecord,
    ResolvedExtractionResult,
    ResolvedGoverningLaw,
    ResolvedIsin,
    ResolvedIssueSize,
    ResolvedIssuer,
    ResolvedMaturity,
    ResolvedSecurity,
)
from extractor.layers.sub_layers.partial_search.model_response import (
    ModelResponseResult,
    PartialSearchDecision,
)
from extractor.layers.sub_layers.partial_search.excerpt import (
    build_partial_search_excerpt,
)
from extractor.layers.sub_layers.partial_search.results import (
    PartialSearchResult,
    apply_model_results,
)
from extractor.layers.sub_layers.extraction_result.rule_check import (
    run_extraction_result_rule_check,
)
from extractor.lib.flow_manager import (
    FlowManager,
    LayerName,
    ON_LAYER_DEACTIVATION,
)
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.flags import FlagName, FlagStore, FlagType, make_flag


@dataclass
class FakeField:
    values: list[str]
    score: float


class FakeResolvedRecord:
    issuer_name = FakeField(["Issuer Inc."], 0.95)
    maturity_date = FakeField(["01/15/2030"], 0.95)


class FakeResolvedBundle:
    records = [FakeResolvedRecord()]


class FakeCoreExtraction:
    resolved_bundle = FakeResolvedBundle()


class FakeLayer:
    def __init__(self, layer_name: LayerName) -> None:
        self.layer_name = layer_name


def layer_report(layer_name: LayerName, results: object) -> LayerReport:
    report = LayerReport(
        layer_name=layer_name,
        total_duration_ms=1.0,
        total_sublayer_count=1,
        description=LayerInfo("", ""),
    )
    report.add_sublayer_report(SubLayerReport("Results", 1.0, results=results))
    report.set_extraction_status(ExtractionStatus.SUCCESS)
    return report


def _resolved_record_for_rule_check() -> ResolvedExtractionRecord:
    return ResolvedExtractionRecord(
        exhibit_no="1",
        exhibit_description="fixture",
        source_url="fixture.htm",
        business_day_text=ResolvedBusinessDay(
            ["Business Day means New York."],
            None,
            None,
            None,
            None,
            0.95,
            None,
        ),
        security_description=ResolvedSecurity(
            ["5.000% Notes due 2030"],
            None,
            None,
            None,
            None,
            0.99,
            None,
        ),
        cusip=ResolvedCusip(["123456AB1"], 1.0),
        isin=ResolvedIsin(["US123456AB12"], 1.0),
        issuer_name=ResolvedIssuer(["Issuer Inc."], 0.95, None),
        coupon_rate=ResolvedCoupon([5.0], 1.0, None),
        maturity_date=ResolvedMaturity(["01/15/2030"], 0.99, None, "full_date"),
        issue_size=ResolvedIssueSize(
            ["$500,000,000"],
            1.0,
            None,
            500000000,
            "USD",
        ),
        governing_law=ResolvedGoverningLaw(
            ["laws of the State of New York"],
            0.95,
            None,
        ),
        overall_confidence=1.0,
    )


class LayerWorkSelectionTests(unittest.TestCase):
    def test_deactivated_partial_search_after_recoverable_core_continues_forward(
        self,
    ) -> None:
        self.assertEqual(
            LayerName.ACCURACY_CHECK,
            ON_LAYER_DEACTIVATION[LayerName.PARTIAL_SEARCH][
                ExtractionStatus.RECOVERABLE_FAILURE
            ],
        )

    def test_deactivated_accuracy_check_after_recoverable_path_runs_mapping(
        self,
    ) -> None:
        self.assertEqual(
            LayerName.REFERENCE_MAPPING,
            ON_LAYER_DEACTIVATION[LayerName.ACCURACY_CHECK][
                ExtractionStatus.RECOVERABLE_FAILURE
            ],
        )

    def test_flow_manager_identifies_and_skips_llm_layers(self) -> None:
        manager = FlowManager.__new__(FlowManager)
        manager._single_extraction_report = SingleExtractionReport(
            input_link="fixture.htm"
        )
        manager._layers = {
            LayerName.ACCURACY_CHECK: FakeLayer(LayerName.ACCURACY_CHECK),
            LayerName.REFERENCE_MAPPING: FakeLayer(LayerName.REFERENCE_MAPPING),
        }
        manager._next_layer = manager._layers[LayerName.ACCURACY_CHECK]
        manager._is_layer_runnable = lambda layer_name: True

        self.assertTrue(manager.next_layer_requires_llm())
        manager.deactivate_next_layer()

        self.assertIs(manager._layers[LayerName.REFERENCE_MAPPING], manager.next_layer)

    def test_model_handled_fields_accumulates_across_partial_and_accuracy_layers(
        self,
    ) -> None:
        single_report = SingleExtractionReport(input_link="fixture.htm")
        single_report.add_layer_report(
            layer_report(
                LayerName.PARTIAL_SEARCH,
                PartialSearchResult(
                    original_core_extraction=None,
                    core_extraction=None,
                    model_results=[
                        ModelResponseResult(
                            field_name="issuer_name",
                            decision=PartialSearchDecision.DATA_EXISTS,
                            values=("Issuer Inc.",),
                        )
                    ],
                ),
            )
        )
        single_report.add_layer_report(
            layer_report(
                LayerName.ACCURACY_CHECK,
                AccuracyCheckLayerResult(
                    original_core_extraction=None,
                    core_extraction=None,
                    accuracy_check_results=[
                        AccuracyCheckResult(
                            field_name="maturity_date",
                            decision=AccuracyCheckDecision.VALID,
                        )
                    ],
                ),
            )
        )

        self.assertEqual(
            {"issuer_name", "maturity_date"},
            _model_handled_fields(single_report),
        )

    def test_accuracy_selection_skips_model_handled_fields(self) -> None:
        selected = _fields_to_check(
            FakeCoreExtraction(),
            {"issuer_name"},
            {
                "issuer_name": {"accuracy_check_required": True},
                "maturity_date": {"accuracy_check_required": True},
            },
        )

        self.assertEqual(["maturity_date"], [field_name for field_name, _ in selected])

    def test_accuracy_selection_skips_technical_failure_fields(self) -> None:
        single_report = SingleExtractionReport(input_link="fixture.htm")
        single_report.add_layer_report(
            layer_report(
                LayerName.ACCURACY_CHECK,
                AccuracyCheckLayerResult(
                    original_core_extraction=None,
                    core_extraction=None,
                    accuracy_check_results=[
                        AccuracyCheckResult(
                            field_name="issuer_name",
                            decision=AccuracyCheckDecision.TECHNICAL_FAILURE,
                        )
                    ],
                ),
            )
        )

        selected = _fields_to_check(
            FakeCoreExtraction(),
            _model_handled_fields(single_report),
            {
                "issuer_name": {"accuracy_check_required": True},
                "maturity_date": {"accuracy_check_required": True},
            },
        )

        self.assertEqual(["maturity_date"], [field_name for field_name, _ in selected])

    def test_accuracy_selection_skips_current_model_selected_fields(self) -> None:
        resolved = SimpleNamespace(
            issuer_name=SimpleNamespace(
                values=["Issuer Inc."],
                score=None,
                resolution_reasons=["partial_search_selected_value"],
                flags=[
                    make_flag(
                        name=FlagName.PARTIAL_SEARCH_SELECTED_VALUE,
                        label="Model Selected",
                        message="Model selected this value.",
                        flag_type=FlagType.INFO,
                    )
                ],
            ),
            maturity_date=SimpleNamespace(
                values=["01/15/2030"],
                score=0.95,
                resolution_reasons=[],
                flags=[],
            ),
        )
        core_extraction = SimpleNamespace(
            resolved_bundle=SimpleNamespace(records=[resolved])
        )

        selected = _fields_to_check(
            core_extraction,
            set(),
            {
                "issuer_name": {"accuracy_check_required": True},
                "maturity_date": {"accuracy_check_required": True},
            },
        )

        self.assertEqual(["maturity_date"], [field_name for field_name, _ in selected])

    def test_accuracy_selection_skips_required_field_above_no_check_score(self) -> None:
        selected = _fields_to_check(
            FakeCoreExtraction(),
            set(),
            {
                "issuer_name": {
                    "accuracy_check_required": True,
                    "minimum_score_without_check": 0.9,
                },
                "maturity_date": {
                    "accuracy_check_required": True,
                    "minimum_score_without_check": 0.95,
                },
            },
        )

        self.assertEqual([], selected)

    def test_accuracy_selection_checks_required_field_below_no_check_score(self) -> None:
        selected = _fields_to_check(
            FakeCoreExtraction(),
            set(),
            {
                "issuer_name": {
                    "accuracy_check_required": True,
                    "minimum_score_without_check": 0.96,
                },
                "maturity_date": {
                    "accuracy_check_required": True,
                    "minimum_score_without_check": 0.96,
                },
            },
        )

        self.assertEqual(
            ["issuer_name", "maturity_date"],
            [field_name for field_name, _ in selected],
        )

    def test_invalid_accuracy_check_clears_value_without_failure_flag(self) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay(["Business Day means..."], None, None, None, None, 1.0, None),
            security_description=ResolvedSecurity(["5.000% Notes due 2030"], None, None, None, None, 1.0, None),
            cusip=ResolvedCusip(["123456AB1"], 1.0),
            isin=ResolvedIsin(["US123456AB12"], 1.0),
            issuer_name=ResolvedIssuer(["Issuer Inc."], 1.0, None),
            coupon_rate=ResolvedCoupon([5.0], 1.0, None),
            maturity_date=ResolvedMaturity(["01/15/2030"], 1.0, None, "full_date"),
            issue_size=ResolvedIssueSize(["$500,000,000"], 1.0, None, 500000000, "USD"),
            governing_law=ResolvedGoverningLaw(["laws of the State of New York"], 1.0, None),
            overall_confidence=1.0,
        )
        core_extraction = SimpleNamespace(
            resolved_bundle=ResolvedExtractionResult(records=[record], stats={}),
            result_bundle=None,
        )
        flag_store = FlagStore()

        apply_accuracy_check_results(
            core_extraction,
            [
                AccuracyCheckResult(
                    field_name="maturity_date",
                    decision=AccuracyCheckDecision.INVALID,
                    reason="Wrong maturity date.",
                )
            ],
            flag_store=flag_store,
        )

        self.assertEqual([], record.maturity_date.values)
        self.assertEqual([], record.maturity_date.flags)
        self.assertEqual([], flag_store.flags("maturity_date"))

    def test_invalid_accuracy_check_removes_only_invalid_multi_values(self) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay(["Business Day means..."], None, None, None, None, 1.0, None),
            security_description=ResolvedSecurity(["5.000% Notes due 2030"], None, None, None, None, 1.0, None),
            cusip=ResolvedCusip(["123456AB1"], 1.0),
            isin=ResolvedIsin(["US123456AB12"], 1.0),
            issuer_name=ResolvedIssuer(["Issuer Inc."], 1.0, None),
            coupon_rate=ResolvedCoupon([5.0], 1.0, None),
            maturity_date=ResolvedMaturity(
                ["01/15/2030", "01/15/2031"],
                1.0,
                None,
                "full_date",
            ),
            issue_size=ResolvedIssueSize(["$500,000,000"], 1.0, None, 500000000, "USD"),
            governing_law=ResolvedGoverningLaw(["laws of the State of New York"], 1.0, None),
            overall_confidence=1.0,
        )
        core_extraction = SimpleNamespace(
            resolved_bundle=ResolvedExtractionResult(records=[record], stats={}),
            result_bundle=None,
        )

        apply_accuracy_check_results(
            core_extraction,
            [
                AccuracyCheckResult(
                    field_name="maturity_date",
                    decision=AccuracyCheckDecision.INVALID,
                    reason="One date was wrong.",
                    value_results=(
                        SimpleNamespace(
                            value="01/15/2030",
                            decision=AccuracyCheckDecision.VALID,
                        ),
                        SimpleNamespace(
                            value="01/15/2031",
                            decision=AccuracyCheckDecision.INVALID,
                        ),
                    ),
                )
            ],
            flag_store=FlagStore(),
        )

        self.assertEqual(["01/15/2030"], record.maturity_date.values)
        self.assertEqual("full_date", record.maturity_date.precision)

    def test_split_accuracy_check_results_are_combined_before_applying(
        self,
    ) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay(["Business Day means..."], None, None, None, None, 1.0, None),
            security_description=ResolvedSecurity(["Notes due 2028", "Notes due 2030"], None, None, None, None, 1.0, None),
            cusip=ResolvedCusip(["123456AB1"], 1.0),
            isin=ResolvedIsin(["US123456AB12"], 1.0),
            issuer_name=ResolvedIssuer(["Issuer Inc."], 1.0, None),
            coupon_rate=ResolvedCoupon([5.0], 1.0, None),
            maturity_date=ResolvedMaturity(
                ["05/15/2028", "05/15/2030"],
                1.0,
                None,
                "full_date",
            ),
            issue_size=ResolvedIssueSize(["$500,000,000"], 1.0, None, 500000000, "USD"),
            governing_law=ResolvedGoverningLaw(["laws of the State of New York"], 1.0, None),
            overall_confidence=1.0,
        )
        core_extraction = SimpleNamespace(
            resolved_bundle=ResolvedExtractionResult(records=[record], stats={}),
            result_bundle=None,
        )

        apply_accuracy_check_results(
            core_extraction,
            [
                AccuracyCheckResult(
                    field_name="maturity_date",
                    decision=AccuracyCheckDecision.VALID,
                    reason="First date verified.",
                    value_results=(
                        AccuracyCheckValueResult(
                            value="05/15/2028",
                            decision=AccuracyCheckDecision.VALID,
                        ),
                    ),
                ),
                AccuracyCheckResult(
                    field_name="maturity_date",
                    decision=AccuracyCheckDecision.VALID,
                    reason="Second date verified.",
                    value_results=(
                        AccuracyCheckValueResult(
                            value="05/15/2030",
                            decision=AccuracyCheckDecision.VALID,
                        ),
                    ),
                ),
            ],
            flag_store=FlagStore(),
        )

        self.assertEqual(["05/15/2028", "05/15/2030"], record.maturity_date.values)
        self.assertEqual("full_date", record.maturity_date.precision)

    def test_accuracy_check_removes_invalid_maturity_year_even_when_security_title_matches(
        self,
    ) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay(["Business Day means..."], None, None, None, None, 1.0, None),
            security_description=ResolvedSecurity(
                [
                    "5.625% Notes due 2029",
                    "5.750% Notes due 2025",
                    "3.875% Notes due 2028",
                ],
                None,
                None,
                None,
                None,
                1.0,
                None,
            ),
            cusip=ResolvedCusip(["123456AB1"], 1.0),
            isin=ResolvedIsin(["US123456AB12"], 1.0),
            issuer_name=ResolvedIssuer(["Issuer Inc."], 1.0, None),
            coupon_rate=ResolvedCoupon([5.625, 5.75, 3.875], 1.0, None),
            maturity_date=ResolvedMaturity(
                ["2029", "2025", "2028"],
                1.0,
                None,
                "year_only",
            ),
            issue_size=ResolvedIssueSize(["$500,000,000"], 1.0, None, 500000000, "USD"),
            governing_law=ResolvedGoverningLaw(["laws of the State of New York"], 1.0, None),
            overall_confidence=1.0,
        )
        core_extraction = SimpleNamespace(
            resolved_bundle=ResolvedExtractionResult(records=[record], stats={}),
            result_bundle=None,
        )

        apply_accuracy_check_results(
            core_extraction,
            [
                AccuracyCheckResult(
                    field_name="maturity_date",
                    decision=AccuracyCheckDecision.INVALID,
                    reason="One date was wrong.",
                    value_results=(
                        AccuracyCheckValueResult(
                            value="2029",
                            decision=AccuracyCheckDecision.VALID,
                        ),
                        AccuracyCheckValueResult(
                            value="2025",
                            decision=AccuracyCheckDecision.INVALID,
                        ),
                        AccuracyCheckValueResult(
                            value="2028",
                            decision=AccuracyCheckDecision.VALID,
                        ),
                    ),
                )
            ],
            flag_store=FlagStore(),
        )

        self.assertEqual(["2029", "2028"], record.maturity_date.values)
        self.assertEqual("year_only", record.maturity_date.precision)
        self.assertIn(
            "accuracy_check_removed_invalid_values",
            record.maturity_date.resolution_reasons,
        )

    def test_accuracy_check_removes_invalid_full_maturity_dates(
        self,
    ) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay(["Business Day means..."], None, None, None, None, 1.0, None),
            security_description=ResolvedSecurity(
                [
                    "5.400% Notes due 2029",
                    "5.450% Notes due 2031",
                ],
                None,
                None,
                None,
                None,
                1.0,
                None,
            ),
            cusip=ResolvedCusip(["123456AB1"], 1.0),
            isin=ResolvedIsin(["US123456AB12"], 1.0),
            issuer_name=ResolvedIssuer(["Issuer Inc."], 1.0, None),
            coupon_rate=ResolvedCoupon([5.4, 5.45], 1.0, None),
            maturity_date=ResolvedMaturity(
                ["03/01/2029", "03/13/2031"],
                1.0,
                None,
                "full_date",
            ),
            issue_size=ResolvedIssueSize(["$500,000,000"], 1.0, None, 500000000, "USD"),
            governing_law=ResolvedGoverningLaw(["laws of the State of New York"], 1.0, None),
            overall_confidence=1.0,
        )
        core_extraction = SimpleNamespace(
            resolved_bundle=ResolvedExtractionResult(records=[record], stats={}),
            result_bundle=None,
        )

        apply_accuracy_check_results(
            core_extraction,
            [
                AccuracyCheckResult(
                    field_name="maturity_date",
                    decision=AccuracyCheckDecision.INVALID,
                    reason="Model rejected supported dates.",
                    value_results=(
                        AccuracyCheckValueResult(
                            value="03/01/2029",
                            decision=AccuracyCheckDecision.INVALID,
                        ),
                        AccuracyCheckValueResult(
                            value="03/13/2031",
                            decision=AccuracyCheckDecision.INVALID,
                        ),
                    ),
                )
            ],
            flag_store=FlagStore(),
        )

        self.assertEqual([], record.maturity_date.values)
        self.assertIsNone(record.maturity_date.precision)
        self.assertIn(
            "accuracy_check_invalidated_value",
            record.maturity_date.resolution_reasons,
        )

    def test_accuracy_check_model_reviewed_flag_only_on_valid_result(self) -> None:
        prompt = SimpleNamespace(
            field_name="maturity_date",
            selected_value_map={},
        )

        invalid = _result_from_model_response(
            prompt,
            {
                "field": "maturity_date",
                "decision": "invalid",
                "reason": "Wrong date.",
            },
            {"model": "test-model"},
        )
        valid = _result_from_model_response(
            prompt,
            {
                "field": "maturity_date",
                "decision": "valid",
                "reason": "Correct date.",
            },
            {"model": "test-model"},
        )

        self.assertEqual([], invalid.flags)
        self.assertEqual(["model_reviewed"], [flag.name for flag in valid.flags])

    def test_rule_check_fails_unreviewed_enforced_accuracy_field(self) -> None:
        core_extraction = SimpleNamespace(
            resolved_bundle=ResolvedExtractionResult(
                records=[_resolved_record_for_rule_check()],
                stats={},
            )
        )

        rows = run_extraction_result_rule_check(core_extraction)
        issue_size = next(row for row in rows if row.field == "issue_size")

        self.assertTrue(issue_size.accuracy_check_required)
        self.assertFalse(issue_size.model_reviewed)
        self.assertTrue(issue_size.causes_failure)
        self.assertEqual(
            ["accuracy_check_not_run"],
            [flag.name for flag in issue_size.flags],
        )

    def test_rule_check_accepts_valid_reviewed_accuracy_field(self) -> None:
        core_extraction = SimpleNamespace(
            resolved_bundle=ResolvedExtractionResult(
                records=[_resolved_record_for_rule_check()],
                stats={},
            )
        )
        accuracy_result = AccuracyCheckLayerResult(
            original_core_extraction=None,
            core_extraction=None,
            accuracy_check_results=[
                AccuracyCheckResult(
                    field_name="issue_size",
                    decision=AccuracyCheckDecision.VALID,
                )
            ],
        )

        rows = run_extraction_result_rule_check(
            core_extraction,
            accuracy_check_result=accuracy_result,
        )
        issue_size = next(row for row in rows if row.field == "issue_size")

        self.assertTrue(issue_size.model_reviewed)
        self.assertFalse(issue_size.causes_failure)
        self.assertEqual([], issue_size.flags)

    def test_rule_check_allows_high_score_accuracy_field_without_review(self) -> None:
        core_extraction = SimpleNamespace(
            resolved_bundle=ResolvedExtractionResult(
                records=[_resolved_record_for_rule_check()],
                stats={},
            )
        )

        rows = run_extraction_result_rule_check(core_extraction)
        issuer = next(row for row in rows if row.field == "issuer_name")

        self.assertTrue(issuer.accuracy_check_required)
        self.assertFalse(issuer.model_reviewed)
        self.assertFalse(issuer.causes_failure)
        self.assertEqual([], issuer.flags)

    def test_rule_check_treats_model_selected_field_as_reviewed(self) -> None:
        record = _resolved_record_for_rule_check()
        record.issuer_name.score = 0.1
        record.issuer_name.resolution_reasons.append("partial_search_selected_value")
        record.issuer_name.flags.append(
            make_flag(
                name=FlagName.PARTIAL_SEARCH_SELECTED_VALUE,
                label="Model Selected",
                message="Model selected this value.",
                flag_type=FlagType.INFO,
            )
        )
        core_extraction = SimpleNamespace(
            resolved_bundle=ResolvedExtractionResult(records=[record], stats={})
        )

        rows = run_extraction_result_rule_check(core_extraction)
        issuer = next(row for row in rows if row.field == "issuer_name")

        self.assertTrue(issuer.accuracy_check_required)
        self.assertTrue(issuer.model_reviewed)
        self.assertFalse(issuer.causes_failure)
        self.assertEqual([], issuer.flags)

    def test_invalid_accuracy_result_can_queue_optional_partial_search(self) -> None:
        single_report = SingleExtractionReport(input_link="fixture.htm")
        single_report.add_layer_report(
            layer_report(
                LayerName.ACCURACY_CHECK,
                AccuracyCheckLayerResult(
                    original_core_extraction=None,
                    core_extraction=None,
                    accuracy_check_results=[
                        AccuracyCheckResult(
                            field_name="issue_size",
                            decision=AccuracyCheckDecision.INVALID,
                        ),
                        AccuracyCheckResult(
                            field_name="coupon_rate",
                            decision=AccuracyCheckDecision.INVALID,
                        ),
                    ],
                ),
            )
        )

        fields = recoverable_accuracy_fields_for_partial_search(
            single_report,
            {"issue_size": {"field_name": "issue_size"}},
        )

        self.assertEqual(("issue_size",), fields)

    def test_low_score_candidate_can_queue_optional_partial_search(self) -> None:
        core_extraction = SimpleNamespace(
            extraction_bundle=SimpleNamespace(
                exhibits=[
                    SimpleNamespace(
                        issue_size_candidates=[
                            SimpleNamespace(score=0.55),
                            SimpleNamespace(score=0.29),
                        ]
                    )
                ]
            ),
            result_bundle=SimpleNamespace(
                successful_records=[
                    SimpleNamespace(
                        field_status=[
                            SimpleNamespace(field="issue_size", found=False),
                        ]
                    )
                ],
                manual_review_records=[],
            ),
        )

        fields = fields_for_partial_search(
            core_extraction,
            {"issue_size": {}},
            (),
            ("issue_size",),
            {"issue_size": {"field_name": "issue_size"}},
            {
                "issue_size": {
                    "partial_search": {"enabled": True, "below_score": 0.6}
                }
            },
        )

        self.assertEqual(["issue_size"], fields)

    def test_partial_search_excerpt_uses_issue_size_candidates(self) -> None:
        block = SimpleNamespace(
            order=1,
            text="The aggregate principal amount of the notes is $500,000,000.",
            block_type="paragraph",
            block_id="b1",
            source_path="fixture.htm#b1",
            table_id="",
        )
        core_extraction = SimpleNamespace(
            extraction_bundle=SimpleNamespace(
                exhibits=[
                    SimpleNamespace(
                        issue_size_candidates=[
                            SimpleNamespace(
                                raw_value="$500,000,000",
                                candidate_value="$500,000,000",
                                order=1,
                            )
                        ]
                    )
                ]
            ),
            structured_doc=SimpleNamespace(blocks=[block], tables=[]),
        )

        excerpt = build_partial_search_excerpt(
            core_extraction,
            "issue_size",
            {"field_name": "issue_size"},
        )

        self.assertFalse(excerpt.skipped)
        self.assertIn("$500,000,000", excerpt.payload["excerpt"])

    def test_partial_search_preserves_source_metadata_for_issuer(self) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay(["Business Day means..."], None, None, None, None, 1.0, None),
            security_description=ResolvedSecurity(["5.000% Notes due 2030"], None, None, None, None, 1.0, None),
            cusip=ResolvedCusip(["123456AB1"], 1.0),
            isin=ResolvedIsin(["US123456AB12"], 1.0),
            issuer_name=ResolvedIssuer([], 0.0, None),
            coupon_rate=ResolvedCoupon([5.0], 1.0, None),
            maturity_date=ResolvedMaturity(["01/15/2030"], 1.0, None, "full_date"),
            issue_size=ResolvedIssueSize(["$500,000,000"], 1.0, None, 500000000, "USD"),
            governing_law=ResolvedGoverningLaw(["laws of the State of New York"], 1.0, None),
            overall_confidence=1.0,
        )
        candidate = SimpleNamespace(
            candidate_value="Issuer Inc.",
            name="Issuer Inc.",
            source_kind="block",
            block_id="blk_000007",
            table_id=None,
            order=7,
            source_path="html:nth-of-type(1) > body:nth-of-type(1) > p:nth-of-type(7)",
            flags=[],
        )
        core_extraction = SimpleNamespace(
            extraction_bundle=SimpleNamespace(
                exhibits=[SimpleNamespace(issuer_candidates=[candidate])]
            ),
            resolved_bundle=ResolvedExtractionResult(records=[record], stats={}),
            result_bundle=None,
        )

        apply_model_results(
            core_extraction,
            [
                ModelResponseResult(
                    field_name="issuer_name",
                    decision=PartialSearchDecision.DATA_EXISTS,
                    values=("Issuer Inc.",),
                )
            ],
            flag_store=FlagStore(),
        )

        self.assertEqual(["Issuer Inc."], record.issuer_name.values)
        self.assertEqual("block", record.issuer_name.source_kind)
        self.assertEqual("blk_000007", record.issuer_name.block_id)
        self.assertEqual(7, record.issuer_name.order)

    def test_latest_core_extraction_uses_latest_stateful_layer_by_order(self) -> None:
        single_report = SingleExtractionReport(input_link="fixture.htm")
        accuracy_core = object()
        partial_core = object()
        single_report.add_layer_report(
            layer_report(
                LayerName.ACCURACY_CHECK,
                AccuracyCheckLayerResult(
                    original_core_extraction=None,
                    core_extraction=accuracy_core,
                    accuracy_check_results=[
                        AccuracyCheckResult(
                            field_name="maturity_date",
                            decision=AccuracyCheckDecision.INVALID,
                        )
                    ],
                ),
            )
        )
        single_report.add_layer_report(
            layer_report(
                LayerName.PARTIAL_SEARCH,
                PartialSearchResult(
                    original_core_extraction=None,
                    core_extraction=partial_core,
                    model_results=[
                        ModelResponseResult(
                            field_name="maturity_date",
                            decision=PartialSearchDecision.DATA_EXISTS,
                            values=("01/15/2030",),
                        )
                    ],
                ),
            )
        )

        self.assertIs(partial_core, latest_core_extraction_view(single_report))


if __name__ == "__main__":
    unittest.main()
