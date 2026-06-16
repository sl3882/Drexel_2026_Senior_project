from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum

from extractor.runtime.config import RuntimeConfig, get_runtime_config
from extractor.lib.flags import FlagStore
from extractor.lib.reports.layer_report import LayerReport
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport


class LayerName(StrEnum):
    ENTRY = "Entry"
    PREPROCESS_FILE = "Preprocess File"
    CORE_EXTRACTION = "Core Extraction"
    PARTIAL_SEARCH = "Partial Search"
    ACCURACY_CHECK = "Accuracy Check"
    REFERENCE_MAPPING = "Reference Mapping"
    EXTRACTION_RESULT = "Extraction Result"


LLM_LAYER_NAMES = frozenset(
    {
        LayerName.PARTIAL_SEARCH,
        LayerName.ACCURACY_CHECK,
        LayerName.REFERENCE_MAPPING,
    }
)


NEXT_LAYER_OUTCOMES: dict[LayerName, dict[ExtractionStatus, LayerName | None]] = {
    LayerName.ENTRY: {
        ExtractionStatus.SUCCESS: LayerName.PREPROCESS_FILE,
        ExtractionStatus.RECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
        ExtractionStatus.UNRECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
    },
    LayerName.PREPROCESS_FILE: {
        ExtractionStatus.SUCCESS: LayerName.CORE_EXTRACTION,
        ExtractionStatus.RECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
        ExtractionStatus.UNRECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
    },
    LayerName.CORE_EXTRACTION: {
        ExtractionStatus.SUCCESS: LayerName.ACCURACY_CHECK,
        ExtractionStatus.RECOVERABLE_FAILURE: LayerName.PARTIAL_SEARCH,
        ExtractionStatus.UNRECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
    },
    LayerName.PARTIAL_SEARCH: {
        ExtractionStatus.SUCCESS: LayerName.ACCURACY_CHECK,
        ExtractionStatus.RECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
        ExtractionStatus.UNRECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
    },
    LayerName.ACCURACY_CHECK: {
        ExtractionStatus.SUCCESS: LayerName.REFERENCE_MAPPING,
        ExtractionStatus.RECOVERABLE_FAILURE: LayerName.PARTIAL_SEARCH,
        ExtractionStatus.UNRECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
    },
    LayerName.REFERENCE_MAPPING: {
        ExtractionStatus.SUCCESS: LayerName.EXTRACTION_RESULT,
        ExtractionStatus.RECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
        ExtractionStatus.UNRECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
    },
    LayerName.EXTRACTION_RESULT: {
        ExtractionStatus.SUCCESS: None,
        ExtractionStatus.RECOVERABLE_FAILURE: None,
        ExtractionStatus.UNRECOVERABLE_FAILURE: None,
    },
}


ON_LAYER_DEACTIVATION: dict[LayerName, dict[ExtractionStatus, LayerName | None]] = {
    LayerName.PARTIAL_SEARCH: {
        ExtractionStatus.SUCCESS: LayerName.ACCURACY_CHECK,
        ExtractionStatus.RECOVERABLE_FAILURE: LayerName.ACCURACY_CHECK,
        ExtractionStatus.UNRECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
    },
    LayerName.ACCURACY_CHECK: {
        ExtractionStatus.SUCCESS: LayerName.REFERENCE_MAPPING,
        ExtractionStatus.RECOVERABLE_FAILURE: LayerName.REFERENCE_MAPPING,
        ExtractionStatus.UNRECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
    },
    LayerName.REFERENCE_MAPPING: {
        ExtractionStatus.SUCCESS: LayerName.EXTRACTION_RESULT,
        ExtractionStatus.RECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
        ExtractionStatus.UNRECOVERABLE_FAILURE: LayerName.EXTRACTION_RESULT,
    },
}


class Layer(ABC):
    def should_run(self, single_extraction_report: SingleExtractionReport) -> bool:
        return True

    @abstractmethod
    def run(self, single_extraction_report: SingleExtractionReport) -> LayerReport:
        raise NotImplementedError


class SubLayer(ABC):
    @abstractmethod
    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        raise NotImplementedError


class FlowManager:
    def __init__(
        self,
        single_extraction_report: SingleExtractionReport,
        runtime_config: RuntimeConfig | None = None,
    ) -> None:
        self._single_extraction_report: SingleExtractionReport = (
            single_extraction_report
        )
        self._runtime_config = runtime_config or get_runtime_config()

        self._layers: dict[LayerName, Layer] = {}
        from extractor.layers.accuracy_check import AccuracyCheckLayer
        from extractor.layers.core_extraction import CoreExtractionLayer
        from extractor.layers.entry import EntryLayer
        from extractor.layers.extraction_result import ExtractionResultLayer
        from extractor.layers.partial_search import PartialSearchLayer
        from extractor.layers.preprocess import PreprocessLayer
        from extractor.layers.reference_mapping import ReferenceMappingLayer

        self._layers[LayerName.ENTRY] = EntryLayer()
        self._layers[LayerName.PREPROCESS_FILE] = PreprocessLayer(self._runtime_config)
        self._layers[LayerName.CORE_EXTRACTION] = CoreExtractionLayer(self._runtime_config)
        self._layers[LayerName.PARTIAL_SEARCH] = PartialSearchLayer(self._runtime_config)
        self._layers[LayerName.ACCURACY_CHECK] = AccuracyCheckLayer(self._runtime_config)
        self._layers[LayerName.REFERENCE_MAPPING] = ReferenceMappingLayer(self._runtime_config)
        self._layers[LayerName.EXTRACTION_RESULT] = ExtractionResultLayer(self._runtime_config)
        self._next_layer: Layer | None = self._layers[LayerName.ENTRY]

    @property
    def layers(self) -> dict[LayerName, Layer]:
        return dict(self._layers)

    @property
    def next_layer(self) -> Layer | None:
        return self._next_layer

    @property
    def single_extraction_report(self) -> SingleExtractionReport:
        return self._single_extraction_report

    def next_layer_requires_llm(self) -> bool:
        layer_name = self._next_layer_name()
        return bool(layer_name in LLM_LAYER_NAMES)

    def deactivate_next_layer(
        self,
        previous_status: ExtractionStatus = ExtractionStatus.RECOVERABLE_FAILURE,
    ) -> None:
        layer_name = self._next_layer_name()
        if layer_name is None:
            return
        deactivation_outcomes = ON_LAYER_DEACTIVATION.get(layer_name)
        if deactivation_outcomes is None:
            self._next_layer = None
            return
        next_layer = self._active_next_layer(
            deactivation_outcomes[previous_status],
            previous_status,
        )
        self._next_layer = self._layers[next_layer] if next_layer else None

    def record_layer_report(self, layer_report: LayerReport) -> None:
        self._single_extraction_report.add_layer_report(layer_report)
        from extractor.state.extraction import (
            refresh_extraction_snapshot,
        )

        try:
            refresh_extraction_snapshot(self._single_extraction_report)
        except ValueError:
            if layer_report.extraction_status != ExtractionStatus.UNRECOVERABLE_FAILURE:
                raise
        layer = layer_report.layer_name
        extraction_status = layer_report.extraction_status
        if extraction_status is None:
            raise ValueError(f"Layer report has no extraction status: {layer}")
        next_layer = self._active_next_layer(
            NEXT_LAYER_OUTCOMES[layer][extraction_status],
            extraction_status,
        )
        self._next_layer = self._layers[next_layer] if next_layer else None

    def _active_next_layer(
        self,
        next_layer: LayerName | None,
        previous_status: ExtractionStatus,
    ) -> LayerName | None:
        seen: set[LayerName] = set()
        while next_layer is not None and not self._is_layer_runnable(next_layer):
            if next_layer in seen:
                raise ValueError(
                    f'Layer deactivation routing has a cycle at "{next_layer.value}".'
                )
            seen.add(next_layer)
            deactivation_outcomes = ON_LAYER_DEACTIVATION.get(next_layer)
            if deactivation_outcomes is None:
                raise ValueError(
                    f'Layer "{next_layer.value}" is deactivated but has no '
                    "deactivation routing."
                )
            next_layer = deactivation_outcomes[previous_status]
        return next_layer

    def _is_layer_runnable(self, layer_name: LayerName) -> bool:
        return self._is_layer_enabled(layer_name) and self._layers[
            layer_name
        ].should_run(self._single_extraction_report)

    def _is_layer_enabled(self, layer_name: LayerName) -> bool:
        layers_config = self._runtime_config.typed_layers_config
        if layer_name.value in set(layers_config.non_inactivatable_layers):
            return True
        activatable_layers = dict(layers_config.activatable_layers)
        if layer_name.value in activatable_layers:
            return bool(activatable_layers[layer_name.value])
        return True

    def _next_layer_name(self) -> LayerName | None:
        if self._next_layer is None:
            return None
        layer_name = getattr(self._next_layer, "layer_name", None)
        return layer_name if isinstance(layer_name, LayerName) else None
