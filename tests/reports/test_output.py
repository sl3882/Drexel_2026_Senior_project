from __future__ import annotations

import csv
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from extractor.layers.sub_layers.entry.fetch_html import FetchHtmlResult
from extractor.layers.sub_layers.extraction_result.results import (
    ExtractionResultFieldRow,
    ExtractionResultLayerResult,
)
from extractor.lib.flow_manager import LayerName
from extractor.lib.reports.execution_report import ExecutionReport
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import (
    ExtractionResult,
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.reports.output import OutputConfig, create_output_config, create_outputs


class OutputTests(unittest.TestCase):
    def test_create_output_config_uses_unique_run_folder(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            (output_dir / "2026_06_05_12_30_45").mkdir()

            output_config = create_output_config(
                _runtime_config(),
                run_id="2026_06_05_12_30_45",
                visual_enabled=True,
                output_dir=output_dir,
            )

        self.assertEqual("2026_06_05_12_30_45_2", output_config.run_id)
        self.assertEqual(
            output_dir / "2026_06_05_12_30_45_2" / "visual_report.html",
            output_config.visual_report_path,
        )

    def test_create_outputs_writes_run_folder_outputs(self) -> None:
        report = ExecutionReport()

        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            run_dir = output_dir / "2026_05_15_12_30_45"
            output_config = OutputConfig(
                output_dir=output_dir,
                run_id="2026_05_15_12_30_45",
                visual_enabled=True,
                visual_report_record_limit=10,
                output_types=("csv", "xlsx", "txt", "review_report"),
                visual_report_path=run_dir / "visual_report.html",
            )

            artifacts = create_outputs(report, output_config, create_data_outputs=True)
            self.assertTrue(artifacts.review_report_path)
            self.assertIn(
                "# Extraction Review Report",
                artifacts.review_report_path.read_text(encoding="utf-8"),
            )

        self.assertEqual(
            "results.csv",
            artifacts.csv_output_path.name if artifacts.csv_output_path else None,
        )
        self.assertEqual(
            run_dir / "results.csv",
            artifacts.csv_output_path,
        )
        self.assertEqual(
            run_dir / "results.xlsx",
            artifacts.xlsx_output_path,
        )
        self.assertEqual(
            run_dir / "results.txt",
            artifacts.txt_output_path,
        )
        self.assertEqual(
            run_dir / "review_report.md",
            artifacts.review_report_path,
        )
        self.assertEqual(
            ("visual_report.html",),
            tuple(path.name for path in artifacts.visual_report_paths),
        )
        self.assertEqual(run_dir, artifacts.visual_report_paths[0].parent)

    def test_output_artifact_shape_golden_contract(self) -> None:
        report = _golden_execution_report()

        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            run_dir = output_dir / "golden_run"
            output_config = OutputConfig(
                output_dir=output_dir,
                run_id="golden_run",
                visual_enabled=True,
                visual_report_record_limit=10,
                output_types=("csv", "xlsx", "txt", "review_report", "highlighted_html"),
                active_profiles=("payment_calendar", "governing_law"),
                visual_report_path=run_dir / "visual_report.html",
            )

            artifacts = create_outputs(report, output_config, create_data_outputs=True)

            csv_rows = _read_csv(artifacts.csv_output_path)
            self.assertEqual(
                [
                    "File Link",
                    "CUSIP(s)",
                    "ISIN",
                    "Issuer",
                    "Security Description(s)",
                    "Coupon Rate(s)",
                    "Maturity Date(s)",
                    "Issue Size(s)",
                    "Payment Calendar Phrase(s)",
                    "Governing Law Phrase(s)",
                    "Manual Review?",
                ],
                list(csv_rows[0]),
            )
            self.assertEqual("fixture-golden.htm", csv_rows[0]["File Link"])
            self.assertEqual("123456789", csv_rows[0]["CUSIP(s)"])
            self.assertEqual("US1234567890", csv_rows[0]["ISIN"])
            self.assertEqual("Example Corp.", csv_rows[0]["Issuer"])
            self.assertEqual(
                "5.250% Senior Notes due 2030",
                csv_rows[0]["Security Description(s)"],
            )
            self.assertEqual("5.250%", csv_rows[0]["Coupon Rate(s)"])
            self.assertEqual("June 1, 2030", csv_rows[0]["Maturity Date(s)"])
            self.assertEqual("$500,000,000", csv_rows[0]["Issue Size(s)"])
            self.assertEqual("No", csv_rows[0]["Manual Review?"])

            self._assert_xlsx_shape(artifacts.xlsx_output_path)
            self._assert_txt_summary(artifacts.txt_output_path)

            assert artifacts.review_report_path is not None
            review = artifacts.review_report_path.read_text(encoding="utf-8-sig")
            self.assertIn("# Extraction Review Report", review)
            self.assertIn("- Run ID: `golden_run`", review)
            self.assertIn("- Active profiles: payment_calendar, governing_law", review)
            self.assertIn("## 1. golden-fixture", review)
            self.assertIn("### Layer Timeline", review)
            self.assertIn("### Final Field Values", review)
            self.assertIn("| Issuer | no | Example Corp. |", review)
            self.assertIn(
                "| Security Description(s) | no | 5.250% Senior Notes due 2030 |",
                review,
            )

            self.assertEqual(1, len(artifacts.highlighted_html_paths))
            self.assertEqual(run_dir, artifacts.highlighted_html_paths[0].parent)
            highlighted_html = artifacts.highlighted_html_paths[0].read_text(
                encoding="utf-8"
            )
            self.assertIn("Extraction Highlights", highlighted_html)
            self.assertIn('<meta charset="utf-8">', highlighted_html)
            self.assertIn('"field": "issuer_name"', highlighted_html)
            self.assertIn('"value": "Example Corp."', highlighted_html)
            self.assertIn("function applyMatches(entries, matches)", highlighted_html)
            self.assertIn("5.250% Senior Notes due 2030", highlighted_html)

            self.assertEqual(1, len(artifacts.visual_report_paths))
            self.assertEqual(run_dir, artifacts.visual_report_paths[0].parent)
            visual_html = artifacts.visual_report_paths[0].read_text(encoding="utf-8")
            self.assertIn("<title>Extractor Visual Report</title>", visual_html)
            self.assertIn('<main id="app">', visual_html)
            self.assertIn('data-page-id="execution-summary"', visual_html)
            self.assertIn('data-page-id="single-extraction-0"', visual_html)
            self.assertIn("Execution Summary", visual_html)
            self.assertIn("golden-fixture", visual_html)
            self.assertIn("Successful Extraction", visual_html)

    def _assert_xlsx_shape(self, path: Path | None) -> None:
        from openpyxl import load_workbook

        self.assertIsNotNone(path)
        workbook = load_workbook(path)
        worksheet = workbook["Results"]
        self.assertEqual("A2", worksheet.freeze_panes)
        self.assertEqual("File Link", worksheet["A1"].value)
        self.assertEqual("Manual Review?", worksheet["K1"].value)
        self.assertTrue(worksheet["A1"].font.bold)
        self.assertEqual("fixture-golden.htm", worksheet["A2"].value)
        self.assertEqual("Example Corp.", worksheet["D2"].value)
        self.assertEqual("5.250% Senior Notes due 2030", worksheet["E2"].value)
        self.assertEqual("No", worksheet["K2"].value)
        self.assertGreaterEqual(worksheet.column_dimensions["A"].width, 50)

    def _assert_txt_summary(self, path: Path | None) -> None:
        self.assertIsNotNone(path)
        assert path is not None
        text = path.read_text(encoding="utf-8")
        self.assertIn("Extraction Results", text)
        self.assertIn("Run: golden_run", text)
        self.assertIn("1. fixture-golden.htm", text)
        self.assertIn("Issuer: Example Corp.", text)
        self.assertIn("CUSIP(s): 123456789", text)
        self.assertIn("Manual Review: No", text)


def _golden_execution_report() -> ExecutionReport:
    execution_report = ExecutionReport()
    single_report = SingleExtractionReport(input_link="fixture-golden.htm")
    single_report.set_title("golden-fixture")
    single_report.set_source_metadata(source_kind="local_html")
    single_report.set_extraction_result(ExtractionResult.SUCCESSFUL_EXTRACTION)
    single_report.set_total_duration_ms(12.5)
    single_report.set_total_layers(2)

    single_report.add_layer_report(_entry_layer_report())
    single_report.add_layer_report(_result_layer_report())

    execution_report.add_single_extraction_report(single_report)
    return execution_report


def _entry_layer_report() -> LayerReport:
    raw_html = (
        "<html><body>"
        "<p>Example Corp. issued 5.250% Senior Notes due 2030.</p>"
        "<p>The Notes will mature on June 1, 2030.</p>"
        "<p>Business Day means any day banks in New York are open.</p>"
        "<p>This Note shall be governed by the laws of the State of New York.</p>"
        "</body></html>"
    )
    layer = LayerReport(
        layer_name=LayerName.ENTRY,
        total_duration_ms=1.0,
        total_sublayer_count=1,
        description=LayerInfo("Input", "Fetched HTML"),
    )
    layer.add_sublayer_report(
        SubLayerReport(
            name="Fetch HTML",
            total_duration_ms=1.0,
            results=FetchHtmlResult(
                source_url="fixture-golden.htm",
                final_url="fixture-golden.htm",
                source_kind="local_html",
                http_status=None,
                html_character_encoding="utf-8",
                raw_html=raw_html,
                raw_html_length=len(raw_html),
            ),
            _extraction_status=ExtractionStatus.SUCCESS,
        )
    )
    layer.set_extraction_status(ExtractionStatus.SUCCESS)
    return layer


def _result_layer_report() -> LayerReport:
    layer = LayerReport(
        layer_name=LayerName.EXTRACTION_RESULT,
        total_duration_ms=2.0,
        total_sublayer_count=1,
        description=LayerInfo("Resolved fields", "Output rows"),
    )
    layer.add_sublayer_report(
        SubLayerReport(
            name="Results",
            total_duration_ms=2.0,
            results=ExtractionResultLayerResult(
                core_extraction=None,
                rule_checks=[],
                result_rows=[
                    ExtractionResultFieldRow(field="cusip", values=["123456789"]),
                    ExtractionResultFieldRow(field="isin", values=["US1234567890"]),
                    ExtractionResultFieldRow(
                        field="issuer_name",
                        values=["Example Corp."],
                    ),
                    ExtractionResultFieldRow(
                        field="security_description",
                        values=["5.250% Senior Notes due 2030"],
                    ),
                    ExtractionResultFieldRow(field="coupon_rate", values=["5.250%"]),
                    ExtractionResultFieldRow(
                        field="maturity_date",
                        values=["June 1, 2030"],
                    ),
                    ExtractionResultFieldRow(
                        field="issue_size",
                        values=["$500,000,000"],
                    ),
                    ExtractionResultFieldRow(
                        field="business_day_text",
                        values=["Business Day means any day banks in New York are open."],
                    ),
                    ExtractionResultFieldRow(
                        field="governing_law",
                        values=[
                            "This Note shall be governed by the laws of the State of New York."
                        ],
                    ),
                ],
            ),
            _extraction_status=ExtractionStatus.SUCCESS,
        )
    )
    layer.set_extraction_status(ExtractionStatus.SUCCESS)
    return layer


def _read_csv(path: Path | None) -> list[dict[str, str]]:
    assert path is not None
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _runtime_config() -> SimpleNamespace:
    return SimpleNamespace(
        typed_input_output_config=SimpleNamespace(
            output_types=("csv", "xlsx", "txt", "review_report", "highlighted_html"),
            visual_report_record_limit=10,
        ),
        typed_extraction_profiles_config=SimpleNamespace(
            active_profiles=("payment_calendar",),
        ),
    )


if __name__ == "__main__":
    unittest.main()
