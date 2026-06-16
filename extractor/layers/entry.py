from __future__ import annotations

from extractor.lib.flow_manager import Layer, LayerName
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import SingleExtractionReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.entry.fetch_html import FetchHtmlSubLayer


class EntryLayer(Layer):
    def __init__(self) -> None:
        self.layer_name = LayerName.ENTRY
        self.layer_info = LayerInfo(
            layer_input_description="Input SEC URL or local HTML file path.",
            layer_output_description="Raw HTML document details ready for preprocessing.",
        )
        self.sublayers = (FetchHtmlSubLayer(),)

    def run(self, single_extraction_report: SingleExtractionReport) -> LayerReport:
        started_at = start_timer()
        layer_report = LayerReport(
            layer_name=self.layer_name,
            total_duration_ms=0.0,
            total_sublayer_count=len(self.sublayers),
            description=self.layer_info,
        )
        for sublayer in self.sublayers:
            layer_report.add_sublayer_report(
                sublayer.run(
                    single_extraction_report,
                    single_extraction_report.flag_store,
                )
            )

        layer_report.total_duration_ms = elapsed_ms(started_at)
        layer_report.set_extraction_status_from_latest_sublayer()
        return layer_report
