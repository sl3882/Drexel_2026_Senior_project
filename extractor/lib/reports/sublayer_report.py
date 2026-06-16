from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from extractor.lib.reports.single_extraction_report import ExtractionStatus


@dataclass
class SubLayerReport:
    name: str
    total_duration_ms: float
    results: Any = None
    _extraction_status: ExtractionStatus | None = None

    def set_extraction_status(self, extraction_status: ExtractionStatus) -> None:
        self._extraction_status = extraction_status

    @property
    def extraction_status(self) -> ExtractionStatus | None:
        return self._extraction_status
