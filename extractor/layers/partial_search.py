from __future__ import annotations

import copy
from dataclasses import dataclass

from extractor.runtime.config import RuntimeConfig
from extractor.state.extraction import (
    latest_accuracy_check_result,
    latest_core_extraction_view,
)
from extractor.lib.flow_manager import Layer, LayerName
from extractor.text.normalization import typed_result
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import (
    SingleExtractionReport,
)
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.core_extraction.extract_candidates import (
    ExtractionBundle,
    FIELD_CANDIDATE_ATTR,
)
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedExtractionResult,
)
from extractor.layers.sub_layers.core_extraction.bundle_gap_search import (
    BundleGapSearchResult,
)
from extractor.layers.sub_layers.core_extraction.result import (
    ResultBundle,
)
from extractor.layers.sub_layers.partial_search.excerpt import (
    BuildExcerptResult,
    BuildExcerptSubLayer,
)
from extractor.layers.sub_layers.partial_search.model_response import (
    ModelResponseBundle,
    ModelResponseSubLayer,
)
from extractor.layers.sub_layers.partial_search.prompt_generation import (
    PromptGenerationBundle,
    PromptGenerationSubLayer,
)
from extractor.layers.sub_layers.partial_search.results import (
    PartialSearchResultsSubLayer,
)
from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckDecision,
)
from extractor.layers.sub_layers.preprocess.parse_structure import (
    ParseStructureResult,
)


@dataclass
class CoreExtractionView:
    extraction_bundle: ExtractionBundle
    resolved_bundle: ResolvedExtractionResult
    result_bundle: ResultBundle
    structured_doc: ParseStructureResult

    @property
    def successful_extraction(self) -> bool:
        return bool(self.result_bundle.successful_records) and not bool(
            self.result_bundle.manual_review_records
        )


class PartialSearchLayer(Layer):
    def __init__(self, runtime_config: RuntimeConfig) -> None:
        self.runtime_config = runtime_config
        self.layer_name = LayerName.PARTIAL_SEARCH
        self.layer_info = LayerInfo(
            layer_input_description="Recoverable Core Extraction results and parsed document structure.",
            layer_output_description="Model-assisted field recovery results for unresolved required fields.",
        )
        self.total_sublayer_count = 4

    def should_run(self, single_extraction_report: SingleExtractionReport) -> bool:
        core_extraction = latest_core_extraction_view(single_extraction_report)
        return bool(
            fields_for_partial_search(
                core_extraction,
                self.runtime_config.field_definition_map,
                self._required_fields(),
                self._output_fields(),
                self.runtime_config.partial_search_configs,
                self.runtime_config.field_rules_config.get("fields", {}),
                self._recoverable_accuracy_fields(single_extraction_report),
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
        fields = fields_for_partial_search(
            core_extraction,
            self.runtime_config.field_definition_map,
            self._required_fields(),
            self._output_fields(),
            self.runtime_config.partial_search_configs,
            self.runtime_config.field_rules_config.get("fields", {}),
            self._recoverable_accuracy_fields(single_extraction_report),
        )
        llm_config = self.runtime_config.llm_config

        excerpt_report = BuildExcerptSubLayer(
            core_extraction,
            fields,
            self.runtime_config.partial_search_configs,
        ).run(
            single_extraction_report, single_extraction_report.flag_store
        )
        layer_report.add_sublayer_report(excerpt_report)
        contexts = typed_result(excerpt_report.results, BuildExcerptResult).excerpts

        prompt_report = PromptGenerationSubLayer(contexts, llm_config).run(
            single_extraction_report, single_extraction_report.flag_store
        )
        layer_report.add_sublayer_report(prompt_report)
        prompts = typed_result(prompt_report.results, PromptGenerationBundle).prompts

        model_response_report = ModelResponseSubLayer(prompts).run(
            single_extraction_report, single_extraction_report.flag_store
        )
        layer_report.add_sublayer_report(model_response_report)
        model_results = typed_result(
            model_response_report.results, ModelResponseBundle
        ).responses

        results_report = PartialSearchResultsSubLayer(
            original_core_extraction,
            core_extraction,
            contexts,
            prompts,
            model_results,
        ).run(
            single_extraction_report, single_extraction_report.flag_store
        )
        layer_report.add_sublayer_report(results_report)

        layer_report.total_duration_ms = elapsed_ms(started_at)
        layer_report.set_extraction_status_from_latest_sublayer()
        return layer_report

    def _required_fields(self) -> tuple[str, ...]:
        profile = self.runtime_config.typed_extraction_profiles_config.merged_profile
        return profile.required_fields

    def _output_fields(self) -> tuple[str, ...]:
        profile = self.runtime_config.typed_extraction_profiles_config.merged_profile
        return profile.output_fields

    def _recoverable_accuracy_fields(
        self, single_extraction_report: SingleExtractionReport
    ) -> tuple[str, ...]:
        return recoverable_accuracy_fields_for_partial_search(
            single_extraction_report,
            self.runtime_config.partial_search_configs,
        )


def fields_for_partial_search(
    core_extraction: CoreExtractionView,
    field_definitions: dict[str, dict],
    required_fields: tuple[str, ...],
    output_fields: tuple[str, ...],
    partial_search_configs: dict[str, dict],
    field_rules: dict[str, dict],
    recoverable_fields: tuple[str, ...] = (),
) -> list[str]:
    selected: list[str] = []
    for field_name in _missing_required_fields(
        core_extraction,
        field_definitions,
        required_fields,
    ):
        _append_once(selected, field_name)
    for field_name in recoverable_fields:
        if field_name in field_definitions:
            _append_once(selected, field_name)
    for field_name in _low_score_fields_for_partial_search(
        core_extraction,
        field_definitions,
        output_fields,
        partial_search_configs,
        field_rules,
    ):
        _append_once(selected, field_name)
    return selected


def recoverable_accuracy_fields_for_partial_search(
    single_extraction_report: SingleExtractionReport,
    partial_search_configs: dict[str, dict],
) -> tuple[str, ...]:
    accuracy_result = latest_accuracy_check_result(single_extraction_report)
    if accuracy_result is None:
        return ()
    fields: list[str] = []
    for result in getattr(accuracy_result, "accuracy_check_results", []) or []:
        field_name = getattr(result, "field_name", "")
        if not field_name or field_name not in partial_search_configs:
            continue
        if getattr(result, "decision", None) == AccuracyCheckDecision.INVALID:
            _append_once(fields, field_name)
    return tuple(fields)


def _core_extraction_view(
    single_extraction_report: SingleExtractionReport,
) -> CoreExtractionView:
    core_report = single_extraction_report.get_layer_report(LayerName.CORE_EXTRACTION)
    if core_report is None:
        raise ValueError("Partial Search requires a Core Extraction layer report.")

    preprocess_report = single_extraction_report.get_layer_report(
        LayerName.PREPROCESS_FILE
    )
    if preprocess_report is None:
        raise ValueError("Partial Search requires a Preprocess File layer report.")

    return CoreExtractionView(
        extraction_bundle=typed_result(
            _sublayer_result(core_report, "Extract Candidates"),
            ExtractionBundle,
        ),
        resolved_bundle=_latest_core_resolved_bundle(core_report),
        result_bundle=typed_result(
            _sublayer_result(core_report, "Result"),
            ResultBundle,
        ),
        structured_doc=typed_result(
            _sublayer_result(preprocess_report, "Parse Structure"),
            ParseStructureResult,
        ),
    )


def _sublayer_result(layer_report: LayerReport, sublayer_name: str) -> object:
    sublayer_report = layer_report.get_sublayer_report(sublayer_name)
    if sublayer_report is None:
        raise ValueError(
            f"Partial Search requires {sublayer_name} from {layer_report.layer_name}."
        )
    return sublayer_report.results


def _latest_core_resolved_bundle(core_report: LayerReport) -> ResolvedExtractionResult:
    gap_search_report = core_report.get_sublayer_report("Bundle Gap Search")
    if gap_search_report is not None and isinstance(
        gap_search_report.results, BundleGapSearchResult
    ):
        return gap_search_report.results.resolved_bundle
    return typed_result(
        _sublayer_result(core_report, "Resolve Fields"),
        ResolvedExtractionResult,
    )


def _append_once(values: list[str], value: str) -> None:
    if value and value not in values:
        values.append(value)


def _missing_required_fields(
    core_extraction: CoreExtractionView,
    field_definitions: dict[str, dict],
    required_fields: tuple[str, ...],
) -> list[str]:
    result_records = getattr(
        core_extraction.result_bundle, "successful_records", []
    ) + getattr(core_extraction.result_bundle, "manual_review_records", [])
    if not result_records:
        return [
            field_name for field_name in required_fields if field_name in field_definitions
        ]
    missing: list[str] = []
    for row in getattr(result_records[0], "field_status", []) or []:
        field_name = getattr(row, "field", "")
        if not field_name:
            continue
        if field_name in required_fields and not row.found:
            missing.append(field_name)
    return missing


def _low_score_fields_for_partial_search(
    core_extraction: CoreExtractionView,
    field_definitions: dict[str, dict],
    output_fields: tuple[str, ...],
    partial_search_configs: dict[str, dict],
    field_rules: dict[str, dict],
) -> list[str]:
    found_fields = _found_fields(core_extraction)
    selected: list[str] = []
    for field_name in output_fields:
        if field_name in found_fields:
            continue
        if (
            field_name not in field_definitions
            or field_name not in partial_search_configs
        ):
            continue
        threshold = _partial_search_below_score(field_rules.get(field_name, {}))
        if threshold is None:
            continue
        best_score = _best_candidate_score(
            core_extraction.extraction_bundle, field_name
        )
        if best_score is not None and 0.0 < best_score < threshold:
            selected.append(field_name)
    return selected


def _partial_search_below_score(field_rules: dict) -> float | None:
    partial_search = field_rules.get("partial_search", {}) or {}
    if not isinstance(partial_search, dict) or not partial_search.get("enabled", False):
        return None
    threshold = partial_search.get("below_score")
    if threshold is None:
        return None
    return float(threshold)


def _best_candidate_score(
    extraction_bundle: ExtractionBundle, field_name: str
) -> float | None:
    attr_name = FIELD_CANDIDATE_ATTR.get(field_name)
    if not attr_name:
        return None
    scores = [
        float(getattr(candidate, "score", 0.0) or 0.0)
        for exhibit in getattr(extraction_bundle, "exhibits", []) or []
        for candidate in getattr(exhibit, attr_name, []) or []
    ]
    return max(scores) if scores else None


def _found_fields(core_extraction: CoreExtractionView) -> set[str]:
    result_records = getattr(
        core_extraction.result_bundle, "successful_records", []
    ) + getattr(core_extraction.result_bundle, "manual_review_records", [])
    found: set[str] = set()
    for record in result_records:
        for row in getattr(record, "field_status", []) or []:
            if getattr(row, "found", False):
                found.add(str(getattr(row, "field", "")))
    return found

