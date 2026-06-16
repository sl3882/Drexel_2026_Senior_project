from __future__ import annotations

import unittest

from extractor.state.extraction import latest_core_extraction_view
from extractor.lib.flow_manager import LayerName
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.layers.sub_layers.core_extraction.extract_candidates import (
    ExtractionBundle,
)
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedExtractionResult,
)
from extractor.layers.sub_layers.core_extraction.result import ResultBundle
from extractor.layers.sub_layers.preprocess.parse_structure import (
    ParseStructureResult,
    ParseStructureStats,
)


def layer_report(layer_name: LayerName) -> LayerReport:
    report = LayerReport(
        layer_name=layer_name,
        total_duration_ms=1.0,
        total_sublayer_count=1,
        description=LayerInfo("", ""),
    )
    report.set_extraction_status(ExtractionStatus.SUCCESS)
    return report


class ExtractionStateTests(unittest.TestCase):
    def test_latest_core_extraction_view_builds_from_layer_reports_without_snapshot(
        self,
    ) -> None:
        single_report = SingleExtractionReport(input_link="fixture.htm")
        preprocess = layer_report(LayerName.PREPROCESS_FILE)
        parse_result = ParseStructureResult(
            blocks=(),
            tables=(),
            stats=ParseStructureStats(
                block_count=0,
                table_count=0,
                heading_count=0,
                title_line_count=0,
                paragraph_count=0,
                list_item_count=0,
                table_ref_count=0,
                avg_block_text_length=0.0,
                max_block_text_length=0,
            ),
        )
        preprocess.add_sublayer_report(
            SubLayerReport("Parse Structure", 1.0, results=parse_result)
        )
        core = layer_report(LayerName.CORE_EXTRACTION)
        extraction_bundle = ExtractionBundle(exhibits=[], stats={})
        resolved_bundle = ResolvedExtractionResult(records=[], stats={})
        result_bundle = ResultBundle(
            successful_records=[],
            manual_review_records=[],
            stats={},
        )
        core.add_sublayer_report(
            SubLayerReport("Extract Candidates", 1.0, results=extraction_bundle)
        )
        core.add_sublayer_report(
            SubLayerReport("Resolve Fields", 1.0, results=resolved_bundle)
        )
        core.add_sublayer_report(SubLayerReport("Result", 1.0, results=result_bundle))
        single_report.add_layer_report(preprocess)
        single_report.add_layer_report(core)

        view = latest_core_extraction_view(single_report)

        self.assertIs(extraction_bundle, view.extraction_bundle)
        self.assertIs(resolved_bundle, view.resolved_bundle)
        self.assertIs(result_bundle, view.result_bundle)
        self.assertIs(parse_result, view.structured_doc)


if __name__ == "__main__":
    unittest.main()
