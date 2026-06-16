from __future__ import annotations

import copy

from extractor.runtime.config import RuntimeConfig
from extractor.state.extraction import latest_core_extraction_view
from extractor.lib.flags import FlagName, FlagStore
from extractor.lib.flow_manager import Layer, LayerName
from extractor.text.normalization import typed_result
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import (
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.partial_search import CoreExtractionView
from extractor.layers.sub_layers.partial_search.results import (
    PartialSearchResult,
)
from extractor.layers.sub_layers.accuracy_check.excerpt import (
    AccuracyCheckExcerptBundle,
    AccuracyCheckExcerptResult,
    BuildAccuracyCheckExcerptSubLayer,
)
from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckModelResponseSubLayer,
    AccuracyCheckResponseBundle,
    AccuracyCheckResult,
)
from extractor.layers.sub_layers.accuracy_check.prompt_generation import (
    AccuracyCheckPrompt,
    AccuracyCheckPromptBundle,
    AccuracyCheckPromptGenerationSubLayer,
)
from extractor.layers.sub_layers.accuracy_check.results import (
    AccuracyCheckResultsSubLayer,
)
from extractor.layers.sub_layers.core_extraction.result import (
    field_score,
    is_field_found,
    resolved_field_object,
)


class AccuracyCheckLayer(Layer):
    def __init__(self, runtime_config: RuntimeConfig) -> None:
        self.runtime_config = runtime_config
        self.layer_name = LayerName.ACCURACY_CHECK
        self.layer_info = LayerInfo(
            layer_input_description="Resolved extraction values that may need model verification.",
            layer_output_description="Model verification results and updated extraction flags.",
        )
        self.total_sublayer_count = 4

    def should_run(self, single_extraction_report: SingleExtractionReport) -> bool:
        core_extraction = latest_core_extraction_view(single_extraction_report)
        return bool(
            _fields_to_check(
                core_extraction,
                _model_handled_fields(single_extraction_report),
                self.runtime_config.accuracy_check_configs,
            )
        )

    def run(self, single_extraction_report: SingleExtractionReport) -> LayerReport:
        started_at = start_timer()
        layer_report = LayerReport(
            layer_name=self.layer_name,
            total_duration_ms=0.0,
            total_sublayer_count=self.total_sublayer_count,
            description=self.layer_info,
        )
        core_extraction = copy.deepcopy(
            latest_core_extraction_view(single_extraction_report)
        )
        original_core_extraction = copy.deepcopy(core_extraction)
        checked_by_partial_search = _model_handled_fields(single_extraction_report)
        fields = _fields_to_check(
            core_extraction,
            checked_by_partial_search,
            self.runtime_config.accuracy_check_configs,
        )
        llm_config = self.runtime_config.llm_config

        excerpt_report = _build_excerpt_report(
            core_extraction,
            fields,
            single_extraction_report,
            single_extraction_report.flag_store,
        )
        layer_report.add_sublayer_report(excerpt_report)
        excerpts = typed_result(
            excerpt_report.results, AccuracyCheckExcerptBundle
        ).excerpts

        prompt_report = _build_prompt_report(
            excerpts,
            llm_config,
            single_extraction_report,
            single_extraction_report.flag_store,
        )
        layer_report.add_sublayer_report(prompt_report)
        prompts = typed_result(prompt_report.results, AccuracyCheckPromptBundle).prompts

        model_response_report = _build_model_response_report(
            prompts,
            single_extraction_report,
        )
        layer_report.add_sublayer_report(model_response_report)
        model_results = typed_result(
            model_response_report.results, AccuracyCheckResponseBundle
        ).responses

        results_report = _build_results_report(
            original_core_extraction,
            core_extraction,
            excerpts,
            prompts,
            model_results,
            single_extraction_report,
        )
        layer_report.add_sublayer_report(results_report)

        layer_report.total_duration_ms = elapsed_ms(started_at)
        layer_report.set_extraction_status_from_latest_sublayer()
        return layer_report


def _build_excerpt_report(
    core_extraction: CoreExtractionView,
    fields: list[tuple[str, dict]],
    single_extraction_report: SingleExtractionReport,
    flag_store: FlagStore,
) -> SubLayerReport:
    return BuildAccuracyCheckExcerptSubLayer(core_extraction, fields).run(
        single_extraction_report,
        flag_store,
    )


def _build_prompt_report(
    excerpts: list[AccuracyCheckExcerptResult],
    llm_config: dict,
    single_extraction_report: SingleExtractionReport,
    flag_store: FlagStore,
) -> SubLayerReport:
    return AccuracyCheckPromptGenerationSubLayer(excerpts, llm_config).run(
        single_extraction_report,
        flag_store,
    )


def _build_model_response_report(
    prompts: list[AccuracyCheckPrompt],
    single_extraction_report: SingleExtractionReport,
) -> SubLayerReport:
    return AccuracyCheckModelResponseSubLayer(prompts).run(
        single_extraction_report,
        single_extraction_report.flag_store,
    )


def _build_results_report(
    original_core_extraction: CoreExtractionView,
    core_extraction: CoreExtractionView,
    excerpts: list[AccuracyCheckExcerptResult],
    prompts: list[AccuracyCheckPrompt],
    model_results: list[AccuracyCheckResult],
    single_extraction_report: SingleExtractionReport,
) -> SubLayerReport:
    return AccuracyCheckResultsSubLayer(
        original_core_extraction,
        core_extraction,
        excerpts,
        prompts,
        model_results,
    ).run(
        single_extraction_report,
        single_extraction_report.flag_store,
    )


def _model_handled_fields(
    single_extraction_report: SingleExtractionReport,
) -> set[str]:
    return _partial_search_fields(single_extraction_report) | _accuracy_checked_fields(
        single_extraction_report
    )


def _partial_search_fields(
    single_extraction_report: SingleExtractionReport,
) -> set[str]:
    fields: set[str] = set()
    for layer_report in single_extraction_report.layers:
        if layer_report.layer_name != LayerName.PARTIAL_SEARCH:
            continue
        results_report = layer_report.get_sublayer_report("Results")
        partial_search_result = getattr(results_report, "results", None)
        if not isinstance(partial_search_result, PartialSearchResult):
            continue
        for result in list(partial_search_result.model_results):
            if (
                _decision_value(getattr(result, "decision", "")) == "data_exists"
                and getattr(result, "best_value", None)
            ):
                fields.add(str(getattr(result, "field_name", "")))
    return {field for field in fields if field}


def _accuracy_checked_fields(
    single_extraction_report: SingleExtractionReport,
) -> set[str]:
    fields: set[str] = set()
    for layer_report in single_extraction_report.layers:
        if layer_report.layer_name != LayerName.ACCURACY_CHECK:
            continue
        results_report = layer_report.get_sublayer_report("Results")
        layer_result = getattr(results_report, "results", None)
        model_results = list(getattr(layer_result, "accuracy_check_results", []) or [])
        for result in model_results:
            fields.add(str(getattr(result, "field_name", "")))
    return {field for field in fields if field}


def _decision_value(decision: object) -> str:
    return str(getattr(decision, "value", decision))


def _fields_to_check(
    core_extraction: CoreExtractionView,
    skipped_fields: set[str],
    accuracy_check_configs: dict[str, dict],
) -> list[tuple[str, dict]]:
    records = list(getattr(core_extraction.resolved_bundle, "records", []) or [])
    if not records:
        return []
    resolved = records[0]
    selected: list[tuple[str, dict]] = []
    for field_name, config in accuracy_check_configs.items():
        if (
            field_name in skipped_fields
            or _field_is_model_selected(resolved, field_name)
            or not is_field_found(resolved, field_name)
        ):
            continue
        score = field_score(resolved, field_name)
        required = bool(config.get("accuracy_check_required", False))
        minimum = config.get("minimum_score_without_check", None)
        score_gate_failed = (
            minimum is not None
            and (score is None or float(score or 0.0) < float(minimum))
        )
        if required:
            if minimum is None or score_gate_failed:
                selected.append((field_name, config))
            continue
        if score_gate_failed:
            selected.append((field_name, config))
    return selected


def _field_is_model_selected(resolved, field_name: str) -> bool:
    field_object = resolved_field_object(resolved, field_name)
    if field_object is None:
        return False
    if "partial_search_selected_value" in list(
        getattr(field_object, "resolution_reasons", []) or []
    ):
        return True
    return any(
        getattr(flag, "name", "") == FlagName.PARTIAL_SEARCH_SELECTED_VALUE.value
        for flag in list(getattr(field_object, "flags", []) or [])
    )

