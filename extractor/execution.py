from __future__ import annotations

from datetime import datetime

from extractor.lib.input_records import InputRecord
from extractor.lib.reports.single_extraction_report import SingleExtractionReport


def run_id() -> str:
    return datetime.now().strftime("%Y_%m_%d_%H_%M_%S")


def single_extraction_report_for(input_record: InputRecord) -> SingleExtractionReport:
    single_extraction_report = SingleExtractionReport(input_link=input_record.source_value)
    single_extraction_report.set_title(input_record.display_title)
    single_extraction_report.set_source_metadata(
        source_kind=input_record.source_kind,
        source_file=input_record.source_file,
        source_row_number=input_record.row_number,
    )
    return single_extraction_report
