from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from extractor.lib.reports.single_extraction_report import (
    ExtractionResult,
    SingleExtractionReport,
)


@dataclass
class ExecutionStats:
    total_extracted_report_count: int
    successful_extraction_count: int
    manual_review_count: int


@dataclass
class ExecutionReport:
    _single_extraction_reports: list[SingleExtractionReport] = field(
        default_factory=list
    )
    _workbook_path: Path | None = None
    _execution_stats: ExecutionStats | None = None

    def add_single_extraction_report(
        self,
        single_extraction_report: SingleExtractionReport,
    ) -> None:
        self._single_extraction_reports.append(single_extraction_report)
        self._execution_stats = None

    def set_workbook_path(self, workbook_path: Path | None) -> None:
        self._workbook_path = workbook_path

    def _build_execution_stats(self) -> ExecutionStats:
        successful_extraction_count = 0
        manual_review_count = 0
        for single_extraction_report in self._single_extraction_reports:
            if (
                single_extraction_report.extraction_result
                == ExtractionResult.SUCCESSFUL_EXTRACTION
            ):
                successful_extraction_count += 1
            elif (
                single_extraction_report.extraction_result
                == ExtractionResult.MANUAL_REVIEW
            ):
                manual_review_count += 1

        return ExecutionStats(
            total_extracted_report_count=len(self._single_extraction_reports),
            successful_extraction_count=successful_extraction_count,
            manual_review_count=manual_review_count,
        )

    @property
    def single_extractions(self) -> tuple[SingleExtractionReport, ...]:
        return tuple(self._single_extraction_reports)

    @property
    def workbook_path(self) -> Path | None:
        return self._workbook_path

    @property
    def execution_stats(self) -> ExecutionStats:
        if self._execution_stats is None:
            self._execution_stats = self._build_execution_stats()
        return self._execution_stats
