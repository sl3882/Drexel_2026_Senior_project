from __future__ import annotations

from extractor.runtime.config import RuntimeConfig
from extractor.lib.flow_manager import Layer, LayerName
from extractor.text.normalization import typed_result
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import (
    SingleExtractionReport,
)
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.core_extraction.extract_candidates import (
    ExtractionBundle,
    ExtractCandidatesSubLayer,
)
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedExtractionResult,
    ResolveFieldsSubLayer,
)
from extractor.layers.sub_layers.core_extraction.resolve_security_bundles import (
    ResolveSecurityBundlesSubLayer,
    SecurityBundleResolutionResult,
)
from extractor.layers.sub_layers.core_extraction.bundle_gap_search import (
    BundleGapSearchResult,
    BundleGapSearchSubLayer,
)
from extractor.layers.sub_layers.core_extraction.result import (
    ResultSubLayer,
)


class CoreExtractionLayer(Layer):
    def __init__(self, runtime_config: RuntimeConfig) -> None:
        self.runtime_config = runtime_config
        self.layer_name = LayerName.CORE_EXTRACTION
        self.layer_info = LayerInfo(
            layer_input_description="Parsed document structure from Preprocess File.",
            layer_output_description=(
                "Candidate, resolved, and final core extraction bundles."
            ),
        )
        self.total_sublayer_count = 5

    def run(self, single_extraction_report: SingleExtractionReport) -> LayerReport:
        started_at = start_timer()
        layer_report = LayerReport(
            layer_name=self.layer_name,
            total_duration_ms=0.0,
            total_sublayer_count=self.total_sublayer_count,
            description=self.layer_info,
        )

        extract_report = ExtractCandidatesSubLayer(self.runtime_config).run(
            single_extraction_report, single_extraction_report.flag_store
        )
        layer_report.add_sublayer_report(extract_report)
        extraction_bundle = typed_result(extract_report.results, ExtractionBundle)

        resolve_report = ResolveFieldsSubLayer(
            extraction_bundle,
            self.runtime_config,
        ).run(
            single_extraction_report, single_extraction_report.flag_store
        )
        layer_report.add_sublayer_report(resolve_report)
        resolved_bundle = typed_result(resolve_report.results, ResolvedExtractionResult)

        bundle_report = ResolveSecurityBundlesSubLayer(
            extraction_bundle,
            resolved_bundle,
        ).run(single_extraction_report, single_extraction_report.flag_store)
        layer_report.add_sublayer_report(bundle_report)
        bundle_resolution = typed_result(
            bundle_report.results,
            SecurityBundleResolutionResult,
        )

        gap_search_report = BundleGapSearchSubLayer(
            bundle_resolution,
            resolved_bundle,
        ).run(single_extraction_report, single_extraction_report.flag_store)
        layer_report.add_sublayer_report(gap_search_report)
        enhanced_resolved_bundle = typed_result(
            gap_search_report.results,
            BundleGapSearchResult,
        ).resolved_bundle

        result_report = ResultSubLayer(enhanced_resolved_bundle).run(
            single_extraction_report, single_extraction_report.flag_store
        )
        layer_report.add_sublayer_report(result_report)

        layer_report.total_duration_ms = elapsed_ms(started_at)
        layer_report.set_extraction_status_from_latest_sublayer()
        return layer_report
