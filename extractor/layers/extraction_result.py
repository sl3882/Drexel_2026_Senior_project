from __future__ import annotations

from extractor.runtime.config import RuntimeConfig
from extractor.lib.flow_manager import Layer, LayerName
from extractor.text.normalization import typed_result
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import SingleExtractionReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.extraction_result.results import (
    ExtractionResultResultsSubLayer,
)
from extractor.layers.sub_layers.extraction_result.final_security_bundles import (
    FinalSecurityBundlesSubLayer,
)
from extractor.layers.sub_layers.extraction_result.rule_check import (
    ExtractionResultRuleCheckSubLayer,
    RuleCheckResult,
)


class ExtractionResultLayer(Layer):
    def __init__(self, runtime_config: RuntimeConfig) -> None:
        self.runtime_config = runtime_config
        self.layer_name = LayerName.EXTRACTION_RESULT
        self.layer_info = LayerInfo(
            layer_input_description="Latest extraction state after all automated recovery and verification layers.",
            layer_output_description="Final extraction result for successful output or manual review.",
        )
        self.rule_check_sublayer = ExtractionResultRuleCheckSubLayer()
        self.final_security_bundles_sublayer = FinalSecurityBundlesSubLayer()
        self.total_sublayer_count = 3

    def run(self, single_extraction_report: SingleExtractionReport) -> LayerReport:
        started_at = start_timer()
        layer_report = LayerReport(
            layer_name=self.layer_name,
            total_duration_ms=0.0,
            total_sublayer_count=self.total_sublayer_count,
            description=self.layer_info,
        )
        rule_check_report = self.rule_check_sublayer.run(
            single_extraction_report,
            single_extraction_report.flag_store,
        )
        layer_report.add_sublayer_report(rule_check_report)

        final_bundles_report = self.final_security_bundles_sublayer.run(
            single_extraction_report,
            single_extraction_report.flag_store,
        )
        layer_report.add_sublayer_report(final_bundles_report)

        results_report = ExtractionResultResultsSubLayer(
            typed_result(rule_check_report.results, RuleCheckResult).rows,
            final_bundles_report.results,
        ).run(single_extraction_report, single_extraction_report.flag_store)
        layer_report.add_sublayer_report(results_report)

        layer_report.total_duration_ms = elapsed_ms(started_at)
        layer_report.set_extraction_status_from_latest_sublayer()
        return layer_report
