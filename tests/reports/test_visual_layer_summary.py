from __future__ import annotations

from types import SimpleNamespace
import unittest

from extractor.lib.reports.single_extraction_report import ExtractionStatus
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.reports.visual.report_app.layer_summary import _effective_sublayer_statuses


class VisualLayerSummaryTests(unittest.TestCase):
    def test_technical_failure_results_render_as_failed_step_status(self) -> None:
        statuses = _effective_sublayer_statuses(
            (
                _sublayer("Build Excerpt", ExtractionStatus.SUCCESS),
                _sublayer(
                    "Model Response",
                    ExtractionStatus.SUCCESS,
                    results=SimpleNamespace(
                        responses=[
                            SimpleNamespace(
                                decision="technical_failure",
                            )
                        ]
                    ),
                ),
                _sublayer("Results", ExtractionStatus.RECOVERABLE_FAILURE),
            )
        )

        self.assertEqual(
            (
                ExtractionStatus.SUCCESS,
                ExtractionStatus.UNRECOVERABLE_FAILURE,
                ExtractionStatus.UNRECOVERABLE_FAILURE,
            ),
            statuses,
        )


def _sublayer(
    name: str,
    status: ExtractionStatus,
    *,
    results: object = None,
) -> SubLayerReport:
    return SubLayerReport(
        name=name,
        total_duration_ms=1.0,
        results=results,
        _extraction_status=status,
    )


if __name__ == "__main__":
    unittest.main()
