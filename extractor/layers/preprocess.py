from __future__ import annotations

from extractor.runtime.config import RuntimeConfig
from extractor.lib.flow_manager import Layer, LayerName
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import (
    SingleExtractionReport,
)
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.preprocess.canonicalize_html import (
    CanonicalizeHtmlResult,
    CanonicalizeHtmlSubLayer,
)
from extractor.layers.sub_layers.preprocess.parse_structure import (
    ParseStructureSubLayer,
)


class PreprocessLayer(Layer):
    def __init__(self, runtime_config: RuntimeConfig) -> None:
        self.runtime_config = runtime_config
        self.layer_name = LayerName.PREPROCESS_FILE
        self.layer_info = LayerInfo(
            layer_input_description="Raw HTML document from Entry.",
            layer_output_description="Canonical HTML plus ordered document blocks and tables for extraction.",
        )
        self.ingest_sublayer = CanonicalizeHtmlSubLayer()

    def run(self, single_extraction_report: SingleExtractionReport) -> LayerReport:
        started_at = start_timer()
        layer_report = LayerReport(
            layer_name=self.layer_name,
            total_duration_ms=0.0,
            total_sublayer_count=2,
            description=self.layer_info,
        )
        ingest_report = self.ingest_sublayer.run(
            single_extraction_report,
            single_extraction_report.flag_store,
        )
        layer_report.add_sublayer_report(ingest_report)
        if not isinstance(ingest_report.results, CanonicalizeHtmlResult):
            raise TypeError(
                "Preprocess expected IngestAndCanonicalizeHtmlResult from "
                f"{self.ingest_sublayer.name}."
            )

        parse_sublayer = ParseStructureSubLayer(ingest_report.results)
        layer_report.add_sublayer_report(
            parse_sublayer.run(
                single_extraction_report,
                single_extraction_report.flag_store,
            )
        )

        layer_report.total_duration_ms = elapsed_ms(started_at)
        layer_report.set_extraction_status_from_latest_sublayer()
        return layer_report
