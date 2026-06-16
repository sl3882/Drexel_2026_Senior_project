from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Mapping

from extractor.lib.reports.single_extraction_report import ExtractionStatus
from extractor.lib.reports.sublayer_report import SubLayerReport

if TYPE_CHECKING:
    from extractor.lib.flow_manager import LayerName


@dataclass
class LayerInfo:
    layer_input_description: str
    layer_output_description: str


@dataclass
class LayerReport:
    layer_name: LayerName
    total_duration_ms: float
    total_sublayer_count: int
    description: LayerInfo
    sublayer_reports: dict[str, SubLayerReport] = field(default_factory=dict)
    _extraction_status: ExtractionStatus | None = None

    def add_sublayer_report(self, sublayer_report: SubLayerReport) -> None:
        if sublayer_report.name in self.sublayer_reports:
            raise ValueError(
                f"Duplicate sublayer report name for layer "
                f"{self.layer_name}: {sublayer_report.name}"
            )
        self.sublayer_reports[sublayer_report.name] = sublayer_report

    def get_sublayer_report(self, name: str) -> SubLayerReport | None:
        return self.sublayer_reports.get(name)

    def set_extraction_status(self, extraction_status: ExtractionStatus) -> None:
        self._extraction_status = extraction_status

    def set_extraction_status_from_latest_sublayer(self) -> None:
        if not self.sublayer_reports:
            return
        latest_report = tuple(self.sublayer_reports.values())[-1]
        if latest_report.extraction_status is not None:
            self._extraction_status = latest_report.extraction_status

    @property
    def extraction_status(self) -> ExtractionStatus | None:
        return self._extraction_status

    @property
    def ordered_sublayer_reports(self) -> tuple[SubLayerReport, ...]:
        return tuple(self.sublayer_reports.values())

    @property
    def sublayer_report_mapping(self) -> Mapping[str, SubLayerReport]:
        return MappingProxyType(self.sublayer_reports)
