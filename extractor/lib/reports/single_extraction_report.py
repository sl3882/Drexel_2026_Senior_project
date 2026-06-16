from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Mapping

from extractor.lib.flags import FlagStore

if TYPE_CHECKING:
    from extractor.lib.flow_manager import LayerName
    from extractor.state.extraction import ExtractionSnapshot
    from extractor.lib.reports.layer_report import LayerReport


class ExtractionStatus(StrEnum):
    SUCCESS = "success"
    RECOVERABLE_FAILURE = "recoverable_failure"
    UNRECOVERABLE_FAILURE = "unrecoverable_failure"


class ExtractionResult(StrEnum):
    SUCCESSFUL_EXTRACTION = "successful_extraction"
    MANUAL_REVIEW = "manual_review"


@dataclass
class SingleExtractionReport:
    input_link: str
    _title: str = ""
    _source_kind: str = ""
    _source_file: str | None = None
    _source_row_number: int | None = None
    _layer_reports: list[LayerReport] = field(default_factory=list)
    _latest_layer_reports: dict[LayerName, LayerReport] = field(default_factory=dict)
    _flag_store: FlagStore = field(default_factory=FlagStore)
    _extraction_result: ExtractionResult | None = None
    _total_layers: int = 0
    _total_duration_ms: float = 0.0
    _current_extraction_snapshot: ExtractionSnapshot | None = None

    def add_layer_report(self, layer_report: LayerReport) -> None:
        self._layer_reports.append(layer_report)
        self._latest_layer_reports[layer_report.layer_name] = layer_report

    def get_layer_report(self, name: LayerName) -> LayerReport | None:
        return self._latest_layer_reports.get(name)

    @property
    def flag_store(self) -> FlagStore:
        return self._flag_store

    def set_extraction_result(self, extraction_result: ExtractionResult) -> None:
        self._extraction_result = extraction_result

    def set_title(self, title: str) -> None:
        self._title = title

    def set_source_metadata(
        self,
        *,
        source_kind: str,
        source_file: str | None = None,
        source_row_number: int | None = None,
    ) -> None:
        self._source_kind = source_kind
        self._source_file = source_file
        self._source_row_number = source_row_number

    def set_total_layers(self, total_layers: int) -> None:
        self._total_layers = total_layers

    def set_total_duration_ms(self, total_duration_ms: float) -> None:
        self._total_duration_ms = total_duration_ms

    def set_current_extraction_snapshot(
        self,
        current_extraction_snapshot: ExtractionSnapshot,
    ) -> None:
        self._current_extraction_snapshot = current_extraction_snapshot

    @property
    def layers(self) -> tuple[LayerReport, ...]:
        return tuple(self._layer_reports)

    @property
    def layer_reports(self) -> Mapping[LayerName, LayerReport]:
        return MappingProxyType(self._latest_layer_reports)

    @property
    def extraction_result(self) -> ExtractionResult | None:
        return self._extraction_result

    @property
    def title(self) -> str:
        return self._title

    @property
    def source_kind(self) -> str:
        return self._source_kind

    @property
    def source_file(self) -> str | None:
        return self._source_file

    @property
    def source_row_number(self) -> int | None:
        return self._source_row_number

    @property
    def total_layers(self) -> int:
        return self._total_layers

    @property
    def total_duration_ms(self) -> float:
        return self._total_duration_ms

    @property
    def current_extraction_snapshot(self) -> ExtractionSnapshot | None:
        return self._current_extraction_snapshot
