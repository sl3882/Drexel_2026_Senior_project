from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from extractor.lib.reports.execution_report import ExecutionReport
from extractor.lib.reports.single_extraction_report import (
    SingleExtractionReport,
)
from extractor.reports.visual.visual_report import VisualReport


class VisualReportBatchingTests(unittest.TestCase):
    def test_visual_report_splits_records_by_configured_limit(self) -> None:
        report = ExecutionReport()
        for index in range(1, 6):
            single_report = SingleExtractionReport(
                input_link=f"https://example.com/{index}.htm"
            )
            single_report.set_title(f"{index}.htm")
            report.add_single_extraction_report(single_report)

        with tempfile.TemporaryDirectory() as directory:
            paths = VisualReport(
                Path(directory),
                record_limit=2,
                run_id="2026_05_15_12_30_45",
            ).write_all(report)

        self.assertEqual(
            [
                "visual_report_part_1.html",
                "visual_report_part_2.html",
                "visual_report_part_3.html",
            ],
            [path.name for path in paths],
        )
        self.assertEqual(
            ["visual_report", "visual_report", "visual_report"],
            [path.parent.name for path in paths],
        )

    def test_visual_report_uses_single_default_file_when_under_limit(self) -> None:
        report = ExecutionReport()
        report.add_single_extraction_report(
            SingleExtractionReport(input_link="https://example.com/1.htm")
        )

        with tempfile.TemporaryDirectory() as directory:
            paths = VisualReport(
                Path(directory),
                record_limit=10,
                run_id="2026_05_15_12_30_45",
            ).write_all(report)

        self.assertEqual(
            ["visual_report.html"],
            [path.name for path in paths],
        )
        self.assertEqual(Path(directory), paths[0].parent)


if __name__ == "__main__":
    unittest.main()
