from __future__ import annotations

from dataclasses import dataclass

from extractor.lib.flags import FlagStore
from extractor.lib.flow_manager import SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.reference_mapping.calendar_mapping import (
    CalendarMappingResult,
)
from extractor.layers.sub_layers.reference_mapping.governing_law_mapping import (
    GoverningLawMappingResult,
)


@dataclass
class ReferenceMappingResult:
    calendar_mapping: CalendarMappingResult
    governing_law_mapping: GoverningLawMappingResult
    required_mappings: tuple[str, ...] = ()

    @property
    def mapped(self) -> bool:
        return all(
            _mapping_successful(mapping_name, self)
            for mapping_name in self.required_mappings
        )

    def mapping_unverified(self, mapping_name: str) -> bool:
        if mapping_name == "calendar_mapping":
            return self.calendar_mapping.unverified
        if mapping_name == "governing_law_mapping":
            return self.governing_law_mapping.unverified
        return False


class ReferenceMappingResultsSubLayer(SubLayer):
    name = "Results"

    def __init__(
        self,
        calendar_mapping: CalendarMappingResult,
        governing_law_mapping: GoverningLawMappingResult,
        required_mappings: tuple[str, ...],
    ) -> None:
        self.calendar_mapping = calendar_mapping
        self.governing_law_mapping = governing_law_mapping
        self.required_mappings = tuple(required_mappings)

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        result = ReferenceMappingResult(
            calendar_mapping=self.calendar_mapping,
            governing_law_mapping=self.governing_law_mapping,
            required_mappings=self.required_mappings,
        )
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=result,
            _extraction_status=(
                ExtractionStatus.SUCCESS
                if result.mapped
                else ExtractionStatus.UNRECOVERABLE_FAILURE
            ),
        )


def _mapping_successful(
    mapping_name: str,
    result: ReferenceMappingResult,
) -> bool:
    if mapping_name == "calendar_mapping":
        return result.calendar_mapping.mapped
    if mapping_name == "governing_law_mapping":
        return result.governing_law_mapping.mapped
    return False
