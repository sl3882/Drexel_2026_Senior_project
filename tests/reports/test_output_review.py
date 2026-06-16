from __future__ import annotations

from types import SimpleNamespace
import unittest

from extractor.lib.flow_manager import LayerName
from extractor.reports.review import (
    _accuracy_check_rows,
    _optimization_notes_markdown,
)
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckDecision,
    AccuracyCheckResponseBundle,
    AccuracyCheckResult,
    AccuracyCheckValueResult,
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
from extractor.layers.sub_layers.extraction_result.results import (
    ExtractionResultFieldRow,
)


def _layer_report(
    layer_name: LayerName,
    sublayer_name: str,
    results: object,
) -> LayerReport:
    report = LayerReport(
        layer_name=layer_name,
        total_duration_ms=1.0,
        total_sublayer_count=1,
        description=LayerInfo("", ""),
    )
    report.add_sublayer_report(SubLayerReport(sublayer_name, 1.0, results=results))
    report.set_extraction_status(ExtractionStatus.SUCCESS)
    return report


class OutputReviewTests(unittest.TestCase):
    def test_superseded_accuracy_rejection_is_not_reported_for_model_selected_field(
        self,
    ) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay([], None, None, None, None, None, None),
            security_description=ResolvedSecurity([], None, None, None, None, None, None),
            cusip=ResolvedCusip([], None),
            isin=ResolvedIsin([], None),
            issuer_name=ResolvedIssuer([], None, None),
            coupon_rate=ResolvedCoupon([], None, None),
            maturity_date=ResolvedMaturity(
                ["07/15/2029"],
                None,
                None,
                "full_date",
                resolution_reasons=["partial_search_selected_value"],
            ),
            issue_size=ResolvedIssueSize([], None, None, None, None),
            governing_law=ResolvedGoverningLaw([], None, None),
            overall_confidence=1.0,
        )
        single_report = SingleExtractionReport(input_link="fixture.htm")
        single_report.add_layer_report(
            _layer_report(
                LayerName.ACCURACY_CHECK,
                "Model Response",
                AccuracyCheckResponseBundle(
                    responses=[
                        AccuracyCheckResult(
                            field_name="maturity_date",
                            decision=AccuracyCheckDecision.INVALID,
                            reason="Rejected earlier value.",
                            value_results=(
                                AccuracyCheckValueResult(
                                    value="07/15/2029",
                                    decision=AccuracyCheckDecision.INVALID,
                                ),
                            ),
                        )
                    ]
                ),
            )
        )
        single_report.add_layer_report(
            _layer_report(
                LayerName.EXTRACTION_RESULT,
                "Results",
                SimpleNamespace(
                    core_extraction=SimpleNamespace(
                        resolved_bundle=ResolvedExtractionResult(
                            records=[record],
                            stats={},
                        )
                    ),
                    rule_checks=[],
                    result_rows=[],
                ),
            )
        )

        self.assertEqual([], _accuracy_check_rows(single_report))
        self.assertNotIn(
            "Accuracy check removed invalid",
            "\n".join(_optimization_notes_markdown(single_report)),
        )

    def test_low_score_note_is_suppressed_for_model_reviewed_field(self) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay([], None, None, None, None, None, None),
            security_description=ResolvedSecurity([], None, None, None, None, None, None),
            cusip=ResolvedCusip([], None),
            isin=ResolvedIsin([], None),
            issuer_name=ResolvedIssuer(["BOOKING HOLDINGS INC"], 0.66, None),
            coupon_rate=ResolvedCoupon([], None, None),
            maturity_date=ResolvedMaturity([], None, None, None),
            issue_size=ResolvedIssueSize([], None, None, None, None),
            governing_law=ResolvedGoverningLaw([], None, None),
            overall_confidence=1.0,
        )
        single_report = SingleExtractionReport(input_link="fixture.htm")
        single_report.add_layer_report(
            _layer_report(
                LayerName.ACCURACY_CHECK,
                "Model Response",
                AccuracyCheckResponseBundle(
                    responses=[
                        AccuracyCheckResult(
                            field_name="issuer_name",
                            decision=AccuracyCheckDecision.VALID,
                            reason="Issuer validated.",
                            value_results=(
                                AccuracyCheckValueResult(
                                    value="BOOKING HOLDINGS INC",
                                    decision=AccuracyCheckDecision.VALID,
                                ),
                            ),
                        )
                    ]
                ),
            )
        )
        single_report.add_layer_report(
            _layer_report(
                LayerName.EXTRACTION_RESULT,
                "Results",
                SimpleNamespace(
                    core_extraction=SimpleNamespace(
                        resolved_bundle=ResolvedExtractionResult(
                            records=[record],
                            stats={},
                        )
                    ),
                    rule_checks=[],
                    result_rows=[
                        ExtractionResultFieldRow(
                            field="issuer_name",
                            values=["BOOKING HOLDINGS INC"],
                            flags=[],
                        )
                    ],
                ),
            )
        )

        notes = "\n".join(_optimization_notes_markdown(single_report))

        self.assertNotIn("Low selected score for Issuer", notes)


if __name__ == "__main__":
    unittest.main()
