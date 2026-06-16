from __future__ import annotations

from collections.abc import Callable

from extractor.lib.flow_manager import LayerName
from extractor.reports.visual.report_app.components import render_missing_visual_builder
from extractor.reports.visual.report_app.layer_visuals.entry.fetch_html import (
    build_fetch_html_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.core_extraction.extract_candidates import (
    build_extract_candidates_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.core_extraction.resolve_fields import (
    build_resolve_fields_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.core_extraction.resolve_security_bundles import (
    build_resolve_security_bundles_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.core_extraction.bundle_gap_search import (
    build_bundle_gap_search_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.core_extraction.result import (
    build_result_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.preprocess.canonicalize_html import (
    build_canonicalize_html_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.preprocess.parse_structure import (
    build_parse_structure_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.partial_search.excerpt import (
    build_excerpt_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.partial_search.prompt_generation import (
    build_prompt_generation_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.partial_search.model_response import (
    build_model_response_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.partial_search.results import (
    build_result_sublayer_report as build_partial_search_result_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.accuracy_check.excerpt import (
    build_excerpt_sublayer_report as build_accuracy_check_excerpt_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.accuracy_check.prompt_generation import (
    build_prompt_generation_sublayer_report as build_accuracy_check_prompt_generation_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.accuracy_check.model_response import (
    build_model_response_sublayer_report as build_accuracy_check_model_response_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.accuracy_check.results import (
    build_result_sublayer_report as build_accuracy_check_result_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.reference_mapping.calendar_mapping import (
    build_calendar_mapping_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.reference_mapping.governing_law_mapping import (
    build_governing_law_mapping_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.reference_mapping.results import (
    build_results_sublayer_report as build_reference_mapping_results_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.extraction_result.rule_check import (
    build_rule_check_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.extraction_result.final_security_bundles import (
    build_final_security_bundles_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.extraction_result.results import (
    build_results_sublayer_report,
)
from extractor.reports.visual.report_app.layer_visuals.timeout import (
    build_layer_timeout_sublayer_report,
    build_resource_limit_sublayer_report,
)

SubLayerVisualBuilder = Callable[[object], str]

SUBLAYER_VISUAL_BUILDERS: dict[tuple[LayerName, str], SubLayerVisualBuilder] = {
    (LayerName.ENTRY, "Fetch HTML"): build_fetch_html_sublayer_report,
    (LayerName.PREPROCESS_FILE, "Canonicalize HTML"): (
        build_canonicalize_html_sublayer_report
    ),
    (LayerName.PREPROCESS_FILE, "Parse Structure"): (
        build_parse_structure_sublayer_report
    ),
    (LayerName.CORE_EXTRACTION, "Extract Candidates"): (
        build_extract_candidates_sublayer_report
    ),
    (LayerName.CORE_EXTRACTION, "Resolve Fields"): (
        build_resolve_fields_sublayer_report
    ),
    (LayerName.CORE_EXTRACTION, "Resolve Security Bundles"): (
        build_resolve_security_bundles_sublayer_report
    ),
    (LayerName.CORE_EXTRACTION, "Bundle Gap Search"): (
        build_bundle_gap_search_sublayer_report
    ),
    (LayerName.CORE_EXTRACTION, "Result"): build_result_sublayer_report,
    (LayerName.PARTIAL_SEARCH, "Build Excerpt"): build_excerpt_sublayer_report,
    (LayerName.PARTIAL_SEARCH, "Prompt Generation"): (
        build_prompt_generation_sublayer_report
    ),
    (LayerName.PARTIAL_SEARCH, "Model Response"): (
        build_model_response_sublayer_report
    ),
    (LayerName.PARTIAL_SEARCH, "Results"): (
        build_partial_search_result_sublayer_report
    ),
    (LayerName.ACCURACY_CHECK, "Build Excerpt"): (
        build_accuracy_check_excerpt_sublayer_report
    ),
    (LayerName.ACCURACY_CHECK, "Prompt Generation"): (
        build_accuracy_check_prompt_generation_sublayer_report
    ),
    (LayerName.ACCURACY_CHECK, "Model Response"): (
        build_accuracy_check_model_response_sublayer_report
    ),
    (LayerName.ACCURACY_CHECK, "Results"): (
        build_accuracy_check_result_sublayer_report
    ),
    (LayerName.REFERENCE_MAPPING, "Calendar Mapping"): (
        build_calendar_mapping_sublayer_report
    ),
    (LayerName.REFERENCE_MAPPING, "Governing Law Mapping"): (
        build_governing_law_mapping_sublayer_report
    ),
    (LayerName.REFERENCE_MAPPING, "Results"): (
        build_reference_mapping_results_sublayer_report
    ),
    (LayerName.EXTRACTION_RESULT, "Rule Check"): build_rule_check_sublayer_report,
    (LayerName.EXTRACTION_RESULT, "Final Security Bundles"): (
        build_final_security_bundles_sublayer_report
    ),
    (LayerName.EXTRACTION_RESULT, "Results"): build_results_sublayer_report,
}

for _layer_name in LayerName:
    SUBLAYER_VISUAL_BUILDERS.setdefault(
        (_layer_name, "Layer Timeout"),
        build_layer_timeout_sublayer_report,
    )
    SUBLAYER_VISUAL_BUILDERS.setdefault(
        (_layer_name, "Resource Limit"),
        build_resource_limit_sublayer_report,
    )


def build_sublayer_visual(
    layer_name: LayerName,
    sublayer_name: str,
    results: object,
) -> str:
    builder = SUBLAYER_VISUAL_BUILDERS.get((layer_name, sublayer_name))
    if builder is None:
        return render_missing_visual_builder(
            layer_name=str(layer_name),
            sublayer_name=sublayer_name,
        )
    return builder(results)


def missing_visual_builders(
    layer_names_and_sublayers: list[tuple[LayerName, str]],
) -> list[tuple[LayerName, str]]:
    return [
        (layer_name, sublayer_name)
        for layer_name, sublayer_name in layer_names_and_sublayers
        if (layer_name, sublayer_name) not in SUBLAYER_VISUAL_BUILDERS
    ]
