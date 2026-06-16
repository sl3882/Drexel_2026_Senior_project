from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from extractor.lib.flow_manager import LayerName
from extractor.lib.reports.single_extraction_report import (
    SingleExtractionReport,
)

if TYPE_CHECKING:
    from extractor.layers.partial_search import CoreExtractionView
    from extractor.layers.sub_layers.accuracy_check.results import (
        AccuracyCheckLayerResult,
    )
    from extractor.layers.sub_layers.partial_search.results import (
        PartialSearchResult,
    )


@dataclass(frozen=True)
class ExtractionSnapshot:
    core_extraction: CoreExtractionView
    partial_search: PartialSearchResult | None = None
    accuracy_check: AccuracyCheckLayerResult | None = None


def refresh_extraction_snapshot(
    single_extraction_report: SingleExtractionReport,
) -> ExtractionSnapshot | None:
    if single_extraction_report.get_layer_report(LayerName.CORE_EXTRACTION) is None:
        return None
    snapshot = ExtractionSnapshot(
        core_extraction=_layer_core_extraction_view(single_extraction_report),
        partial_search=_layer_partial_search_result(single_extraction_report),
        accuracy_check=_layer_accuracy_check_result(single_extraction_report),
    )
    single_extraction_report.set_current_extraction_snapshot(snapshot)
    return snapshot


def latest_core_extraction_view(
    single_extraction_report: SingleExtractionReport,
) -> CoreExtractionView:
    snapshot = _snapshot(single_extraction_report)
    if snapshot is not None:
        return snapshot.core_extraction

    return _layer_core_extraction_view(single_extraction_report)


def latest_partial_search_result(
    single_extraction_report: SingleExtractionReport,
) -> PartialSearchResult | None:
    snapshot = _snapshot(single_extraction_report)
    if snapshot is not None:
        return snapshot.partial_search
    return _layer_partial_search_result(single_extraction_report)


def latest_accuracy_check_result(
    single_extraction_report: SingleExtractionReport,
) -> AccuracyCheckLayerResult | None:
    snapshot = _snapshot(single_extraction_report)
    if snapshot is not None:
        return snapshot.accuracy_check
    return _layer_accuracy_check_result(single_extraction_report)


def _snapshot(
    single_extraction_report: SingleExtractionReport,
) -> ExtractionSnapshot | None:
    return single_extraction_report.current_extraction_snapshot


def _layer_core_extraction_view(
    single_extraction_report: SingleExtractionReport,
) -> CoreExtractionView:
    from extractor.layers.partial_search import _core_extraction_view
    from extractor.layers.sub_layers.accuracy_check.results import (
        AccuracyCheckLayerResult,
    )
    from extractor.layers.sub_layers.partial_search.results import (
        PartialSearchResult,
    )

    for layer_report in reversed(single_extraction_report.layers):
        if layer_report.layer_name not in {
            LayerName.PARTIAL_SEARCH,
            LayerName.ACCURACY_CHECK,
        }:
            continue
        results_report = layer_report.get_sublayer_report("Results")
        if results_report is None:
            continue
        result = getattr(results_report, "results", None)
        if isinstance(result, PartialSearchResult):
            return result.core_extraction
        if isinstance(result, AccuracyCheckLayerResult):
            return result.core_extraction

    return _core_extraction_view(single_extraction_report)


def _layer_partial_search_result(
    single_extraction_report: SingleExtractionReport,
) -> PartialSearchResult | None:
    from extractor.layers.sub_layers.partial_search.results import (
        PartialSearchResult,
    )

    partial_search_report = single_extraction_report.get_layer_report(
        LayerName.PARTIAL_SEARCH
    )
    if partial_search_report is None:
        return None

    results_report = partial_search_report.get_sublayer_report("Results")
    if results_report is None:
        return None

    result = getattr(results_report, "results", None)
    return result if isinstance(result, PartialSearchResult) else None


def _layer_accuracy_check_result(
    single_extraction_report: SingleExtractionReport,
) -> AccuracyCheckLayerResult | None:
    from extractor.layers.sub_layers.accuracy_check.results import (
        AccuracyCheckLayerResult,
    )

    accuracy_check_report = single_extraction_report.get_layer_report(
        LayerName.ACCURACY_CHECK
    )
    if accuracy_check_report is None:
        return None

    results_report = accuracy_check_report.get_sublayer_report("Results")
    if results_report is None:
        return None

    result = getattr(results_report, "results", None)
    return result if isinstance(result, AccuracyCheckLayerResult) else None
