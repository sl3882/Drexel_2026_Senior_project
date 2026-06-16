from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from extractor.runtime.config import RuntimeConfig
from extractor.llm.parallel import run_llm_tasks_ordered
from extractor.lib.flags import FlagStore
from extractor.lib.flow_manager import Layer, LayerName
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import SingleExtractionReport
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.reference_mapping.calendar_mapping import (
    CalendarMappingResult,
    CalendarMappingSubLayer,
)
from extractor.layers.sub_layers.reference_mapping.governing_law_mapping import (
    GoverningLawMappingResult,
    GoverningLawMappingSubLayer,
)
from extractor.layers.sub_layers.reference_mapping.results import (
    ReferenceMappingResultsSubLayer,
)


@dataclass(frozen=True)
class _ReferenceMappingTask:
    mapping_name: str
    run: Callable[[FlagStore], SubLayerReport]


@dataclass(frozen=True)
class _ReferenceMappingTaskResult:
    mapping_name: str
    report: SubLayerReport
    flag_store: FlagStore


class ReferenceMappingLayer(Layer):
    def __init__(self, runtime_config: RuntimeConfig) -> None:
        self.runtime_config = runtime_config
        self.layer_name = LayerName.REFERENCE_MAPPING
        self.layer_info = LayerInfo(
            layer_input_description="Latest resolved extraction state after automated recovery and verification.",
            layer_output_description="Reference-code mappings for extracted domain values.",
        )
        self.calendar_mapping_sublayer = CalendarMappingSubLayer(runtime_config)
        self.governing_law_mapping_sublayer = GoverningLawMappingSubLayer(runtime_config)
        self.required_mappings = tuple(
            runtime_config.typed_extraction_profiles_config.merged_profile.required_reference_mappings
        )
        self.total_sublayer_count = len(self.required_mappings) + 1

    def run(self, single_extraction_report: SingleExtractionReport) -> LayerReport:
        started_at = start_timer()
        layer_report = LayerReport(
            layer_name=self.layer_name,
            total_duration_ms=0.0,
            total_sublayer_count=self.total_sublayer_count,
            description=self.layer_info,
        )

        calendar_mapping = CalendarMappingResult()
        governing_law_mapping = GoverningLawMappingResult()

        for task_result in run_llm_tasks_ordered(
            _mapping_tasks(self, single_extraction_report),
            _run_mapping_task,
            self.runtime_config.llm_config,
        ):
            _merge_flags(single_extraction_report.flag_store, task_result.flag_store)
            layer_report.add_sublayer_report(task_result.report)
            if (
                task_result.mapping_name == "calendar_mapping"
                and isinstance(task_result.report.results, CalendarMappingResult)
            ):
                calendar_mapping = task_result.report.results
            if (
                task_result.mapping_name == "governing_law_mapping"
                and isinstance(task_result.report.results, GoverningLawMappingResult)
            ):
                governing_law_mapping = task_result.report.results

        results_report = ReferenceMappingResultsSubLayer(
            calendar_mapping,
            governing_law_mapping,
            self.required_mappings,
        ).run(
            single_extraction_report,
            single_extraction_report.flag_store,
        )
        layer_report.add_sublayer_report(results_report)

        layer_report.total_duration_ms = elapsed_ms(started_at)
        layer_report.set_extraction_status_from_latest_sublayer()
        return layer_report


def _mapping_tasks(
    layer: ReferenceMappingLayer,
    single_extraction_report: SingleExtractionReport,
) -> list[_ReferenceMappingTask]:
    tasks: list[_ReferenceMappingTask] = []
    if "calendar_mapping" in layer.required_mappings:
        tasks.append(
            _ReferenceMappingTask(
                mapping_name="calendar_mapping",
                run=lambda flag_store: layer.calendar_mapping_sublayer.run(
                    single_extraction_report,
                    flag_store,
                ),
            )
        )
    if "governing_law_mapping" in layer.required_mappings:
        tasks.append(
            _ReferenceMappingTask(
                mapping_name="governing_law_mapping",
                run=lambda flag_store: layer.governing_law_mapping_sublayer.run(
                    single_extraction_report,
                    flag_store,
                ),
            )
        )
    return tasks


def _run_mapping_task(task: _ReferenceMappingTask) -> _ReferenceMappingTaskResult:
    flag_store = FlagStore()
    return _ReferenceMappingTaskResult(
        mapping_name=task.mapping_name,
        report=task.run(flag_store),
        flag_store=flag_store,
    )


def _merge_flags(target: FlagStore, source: FlagStore) -> None:
    for record in source.records:
        if record.field_name is None:
            target.append_general(record.flag)
            continue
        target.append(record.field_name, record.flag)
