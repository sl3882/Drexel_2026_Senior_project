from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from extractor.cli.arguments import (
    _flatten_cli_profile_args,
    _selected_input_records,
    _validate_input_record_count,
)
from extractor.cli.preview import _input_confirmation_text
from extractor.lib.input_records import (
    InputRecord,
    input_records_from_file,
    input_records_from_sources,
)
from extractor.layers.sub_layers.entry.fetch_html import fetch_html


class InputRecordTests(unittest.TestCase):
    def test_cli_profile_args_accept_single_or_repeated_groups(self) -> None:
        self.assertEqual(
            ["payment_calendar", "governing_law", "issuer_only"],
            _flatten_cli_profile_args(
                [["payment_calendar", "governing_law"], [" issuer_only "]]
            ),
        )

    def test_direct_url_input_record(self) -> None:
        records = input_records_from_sources(
            direct_values=[
                "https://www.sec.gov/Archives/edgar/data/1/example.htm"
            ]
        )

        self.assertEqual(1, len(records))
        self.assertEqual("url", records[0].source_kind)
        self.assertEqual("example.htm", records[0].display_title)

    def test_sec_ix_doc_url_is_normalized_to_archives_url(self) -> None:
        records = input_records_from_sources(
            direct_values=[
                "https://www.sec.gov/ix?doc=/Archives/edgar/data/1/example.htm"
            ]
        )

        self.assertEqual(
            "https://www.sec.gov/Archives/edgar/data/1/example.htm",
            records[0].source_value,
        )

    def test_duplicate_normalized_source_values_are_removed(self) -> None:
        records = input_records_from_sources(
            direct_values=[
                "https://www.sec.gov/ix?doc=/Archives/edgar/data/1/example.htm",
                "https://www.sec.gov/Archives/edgar/data/1/example.htm",
                "https://www.sec.gov/Archives/edgar/data/2/example.htm",
            ]
        )

        self.assertEqual(
            [
                "https://www.sec.gov/Archives/edgar/data/1/example.htm",
                "https://www.sec.gov/Archives/edgar/data/2/example.htm",
            ],
            [record.source_value for record in records],
        )

    def test_direct_local_html_input_record(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            html_path = Path(directory) / "local.htm"
            html_path.write_text("<html>local</html>", encoding="utf-8")

            records = input_records_from_sources(direct_values=[str(html_path)])

        self.assertEqual(1, len(records))
        self.assertEqual("local_html", records[0].source_kind)
        self.assertEqual("local.htm", records[0].display_title)

    def test_csv_file_link_column_is_case_insensitive(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            html_path = root / "example.htm"
            html_path.write_text("<html></html>", encoding="utf-8")
            csv_path = root / "inputs.csv"
            csv_path.write_text(
                "File Link\nexample.htm\n",
                encoding="utf-8",
            )

            records = input_records_from_file(str(csv_path))

        self.assertEqual(1, len(records))
        self.assertEqual("local_html", records[0].source_kind)
        self.assertEqual("example.htm", records[0].display_title)
        self.assertEqual(2, records[0].row_number)
        self.assertTrue(records[0].source_value.endswith("example.htm"))

    def test_csv_infers_url_column_without_file_link_header(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "inputs.csv"
            csv_path.write_text("url\nhttps://example.com/file.htm\n", encoding="utf-8")

            records = input_records_from_file(str(csv_path))

        self.assertEqual(1, len(records))
        self.assertEqual("url", records[0].source_kind)
        self.assertEqual("url", records[0].source_column)
        self.assertEqual(2, records[0].row_number)

    def test_csv_without_header_infers_input_column_from_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "inputs.csv"
            csv_path.write_text(
                "https://example.com/first.htm,ignore\n"
                "https://example.com/second.htm,skip\n",
                encoding="utf-8",
            )

            records = input_records_from_file(str(csv_path))

        self.assertEqual(2, len(records))
        self.assertEqual("Column A", records[0].source_column)
        self.assertEqual(1, records[0].row_number)

    def test_csv_scan_row_limit_is_enforced_before_import(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "inputs.csv"
            csv_path.write_text(
                "url\n"
                "https://example.com/first.htm\n"
                "https://example.com/second.htm\n"
                "https://example.com/third.htm\n",
                encoding="utf-8",
            )

            with patch("extractor.lib.input_records.MAX_INPUT_LIST_SCAN_ROWS", 2):
                with self.assertRaisesRegex(ValueError, "more than 2 non-empty rows"):
                    input_records_from_file(str(csv_path))

    def test_input_file_size_limit_is_enforced_before_scan(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "inputs.csv"
            csv_path.write_text("url\nhttps://example.com/file.htm\n", encoding="utf-8")

            with patch("extractor.lib.input_records.MAX_INPUT_LIST_FILE_BYTES", 10):
                with self.assertRaisesRegex(ValueError, "too large to scan safely"):
                    input_records_from_file(str(csv_path))

    def test_csv_skips_empty_file_link_cells(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            html_path = root / "example.htm"
            html_path.write_text("<html></html>", encoding="utf-8")
            csv_path = root / "inputs.csv"
            csv_path.write_text(
                "File Link,Other\n,skip\nexample.htm,keep\n",
                encoding="utf-8",
            )

            records = input_records_from_file(str(csv_path))

        self.assertEqual(1, len(records))
        self.assertEqual(3, records[0].row_number)

    def test_csv_skips_repeated_file_link_header_rows(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            html_path = root / "example.htm"
            html_path.write_text("<html></html>", encoding="utf-8")
            csv_path = root / "inputs.csv"
            csv_path.write_text(
                "File Link\nexample.htm\nFile Link\n",
                encoding="utf-8",
            )

            records = input_records_from_file(str(csv_path))

        self.assertEqual(1, len(records))
        self.assertEqual("example.htm", records[0].display_title)

    def test_xlsx_file_link_column_is_supported(self) -> None:
        try:
            from openpyxl import Workbook
        except ImportError:
            self.skipTest("openpyxl is not installed")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            html_path = root / "example.html"
            html_path.write_text("<html></html>", encoding="utf-8")
            xlsx_path = root / "inputs.xlsx"
            workbook = Workbook()
            worksheet = workbook.active
            worksheet.append(["FILE LINK"])
            worksheet.append(["example.html"])
            worksheet.append(["File Link"])
            workbook.save(xlsx_path)

            records = input_records_from_file(str(xlsx_path))

        self.assertEqual(1, len(records))
        self.assertEqual("local_html", records[0].source_kind)
        self.assertTrue(records[0].source_value.endswith("example.html"))
        self.assertEqual("FILE LINK", records[0].source_column)

    def test_xlsx_infers_nonstandard_header_from_values(self) -> None:
        try:
            from openpyxl import Workbook
        except ImportError:
            self.skipTest("openpyxl is not installed")

        with tempfile.TemporaryDirectory() as directory:
            xlsx_path = Path(directory) / "inputs.xlsx"
            workbook = Workbook()
            worksheet = workbook.active
            worksheet.append(["Issuer", "Document Location"])
            worksheet.append(["Example", "https://example.com/filing.htm"])
            workbook.save(xlsx_path)

            records = input_records_from_file(str(xlsx_path))

        self.assertEqual(1, len(records))
        self.assertEqual("Document Location", records[0].source_column)
        self.assertEqual("https://example.com/filing.htm", records[0].source_value)

    def test_fetch_html_accepts_local_html_path_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            html_path = Path(directory) / "local.html"
            html_path.write_text("<html>ok</html>", encoding="utf-8")

            result = fetch_html(str(html_path))

        self.assertEqual("local_html", result.source_kind)
        self.assertIsNone(result.http_status)
        self.assertEqual("<html>ok</html>", result.raw_html)

    def test_start_end_indexes_are_one_based_and_inclusive(self) -> None:
        records = [
            InputRecord(f"https://example.com/{index}.htm", "url", f"{index}.htm")
            for index in range(1, 6)
        ]

        selected = _selected_input_records(records, start_index=2, end_index=4)

        self.assertEqual(
            [
                "https://example.com/2.htm",
                "https://example.com/3.htm",
                "https://example.com/4.htm",
            ],
            [record.source_value for record in selected],
        )

    def test_input_count_limit_is_enforced(self) -> None:
        records = [
            InputRecord(f"https://example.com/{index}.htm", "url", f"{index}.htm")
            for index in range(1, 4)
        ]

        with self.assertRaises(ValueError):
            _validate_input_record_count(records, max_input_records=2)

    def test_input_confirmation_preview_lists_all_small_batches(self) -> None:
        records = [
            InputRecord(f"https://example.com/{index}.htm", "url", f"{index}.htm")
            for index in range(1, 4)
        ]

        preview = _input_confirmation_text(records)

        self.assertIn("Files      : 3", preview)
        self.assertIn("1. 1.htm", preview)
        self.assertIn("3. 3.htm", preview)
        self.assertNotIn("... ", preview)

    def test_input_confirmation_preview_truncates_large_batches(self) -> None:
        records = [
            InputRecord(f"https://example.com/{index}.htm", "url", f"{index}.htm")
            for index in range(1, 8)
        ]

        preview = _input_confirmation_text(records)

        self.assertIn("Files      : 7", preview)
        self.assertIn("5. 5.htm", preview)
        self.assertNotIn("6. 6.htm", preview)
        self.assertIn("... 2 more", preview)

    def test_input_confirmation_preview_includes_run_settings(self) -> None:
        records = [InputRecord("https://example.com/1.htm", "url", "1.htm")]
        runtime_config = SimpleNamespace(
            typed_extraction_profiles_config=SimpleNamespace(
                active_profiles=("payment_calendar", "governing_law")
            ),
            typed_input_output_config=SimpleNamespace(
                output_types=("csv", "review_report")
            ),
            typed_llm_config=SimpleNamespace(
                provider="ollama_cloud",
                model="gpt-oss:20b",
            ),
        )

        preview = _input_confirmation_text(
            records,
            runtime_config=runtime_config,
            visual_enabled=True,
        )

        self.assertIn("Profiles   : payment_calendar, governing_law", preview)
        self.assertIn("Outputs    : csv, review_report, visual_report", preview)
        self.assertIn("LLM        : enabled (ollama_cloud / gpt-oss:20b)", preview)

    def test_input_confirmation_preview_includes_detected_column(self) -> None:
        records = [
            InputRecord(
                "https://example.com/1.htm",
                "url",
                "1.htm",
                row_number=2,
                source_file="inputs.csv",
                source_column="Document URL",
            )
        ]

        preview = _input_confirmation_text(records)

        self.assertIn("Column     : Document URL", preview)
        self.assertIn("1. 1.htm", preview)
        self.assertIn("  column Document URL, row 2", preview)
        self.assertIn("https://example.com/1.htm", preview)


if __name__ == "__main__":
    unittest.main()
