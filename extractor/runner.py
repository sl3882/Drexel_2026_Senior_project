from __future__ import annotations

from extractor.runtime.config import RuntimeConfig, get_runtime_config, use_runtime_config
from extractor.lib.flags import FlagName, FlagType, make_flag
from extractor.lib.flow_manager import FlowManager
from extractor.lib.layer_timeout import (
    LayerTimeout,
    LayerTimeoutResult,
    layer_timeout,
)
from extractor.lib.resource_limits import (
    ResourceLimits,
    extraction_resource_scope,
    llm_request_budget_exhausted,
    resource_limit_context,
)
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import (
    ExtractionResult,
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer


def run_single_extraction(
    single_extraction_report: SingleExtractionReport,
    runtime_config: RuntimeConfig | None = None,
):
    started_at = start_timer()
    active_runtime_config = runtime_config or get_runtime_config()
    flow_manager = FlowManager(single_extraction_report, active_runtime_config)

    layers_run = 0
    with (
        use_runtime_config(active_runtime_config),
        resource_limit_context(_resource_limits(active_runtime_config)),
        extraction_resource_scope(),
    ):
        llm_budget_flagged = False
        while flow_manager.next_layer is not None:
            if _next_llm_layer_budget_exhausted(flow_manager):
                if not llm_budget_flagged:
                    flow_manager.single_extraction_report.flag_store.append_general(
                        _resource_limit_flag(
                            "LLM request budget exhausted",
                            "LLM request budget exhausted. Remaining model-backed layers were skipped.",
                        )
                    )
                    llm_budget_flagged = True
                flow_manager.deactivate_next_layer()
                continue
            if _layer_run_limit_exceeded(active_runtime_config, layers_run, flow_manager):
                layer_report = _layer_limit_report(
                    flow_manager.next_layer,
                    active_runtime_config,
                )
                flow_manager.single_extraction_report.flag_store.append_general(
                    _resource_limit_flag(
                        "Layer run limit",
                        "Layer run limit exceeded. Extraction was routed to manual review.",
                    )
                )
                flow_manager.record_layer_report(layer_report)
                continue
            layers_run += 1
            layer_report = _run_next_layer(flow_manager, active_runtime_config)
            flow_manager.record_layer_report(layer_report)

    completed_report = flow_manager.single_extraction_report
    completed_report.set_total_layers(len(completed_report.layers))
    completed_report.set_total_duration_ms(elapsed_ms(started_at))
    _set_final_extraction_result(completed_report)
    return completed_report


def _run_next_layer(
    flow_manager: FlowManager,
    runtime_config: RuntimeConfig,
) -> LayerReport:
    next_layer = flow_manager.next_layer
    layer_name = getattr(next_layer, "layer_name", None)
    timeout_seconds = _layer_timeout_seconds(
        runtime_config,
        str(getattr(layer_name, "value", layer_name or "")),
    )
    try:
        with layer_timeout(
            str(getattr(layer_name, "value", layer_name or "Layer")),
            timeout_seconds,
        ):
            layer_report = next_layer.run(flow_manager.single_extraction_report)
    except LayerTimeout as exc:
        layer_report = _timeout_layer_report(next_layer, exc)
        flow_manager.single_extraction_report.flag_store.append_general(
            make_flag(
                name=FlagName.LAYER_TIMEOUT,
                label="Layer timeout",
                message=str(exc),
                flag_type=FlagType.MANUAL_REVIEW,
                source_step="Layer Timeout",
                details={
                    "layer": exc.layer_name,
                    "timeout_seconds": exc.timeout_seconds,
                },
            )
        )
    return layer_report


def _set_final_extraction_result(
    single_extraction_report: SingleExtractionReport,
) -> None:
    layers = single_extraction_report.layers
    if not layers:
        return
    final_status = layers[-1].extraction_status
    if final_status == ExtractionStatus.SUCCESS:
        single_extraction_report.set_extraction_result(
            ExtractionResult.SUCCESSFUL_EXTRACTION
        )
    else:
        single_extraction_report.set_extraction_result(ExtractionResult.MANUAL_REVIEW)


def _layer_timeout_seconds(
    runtime_config: RuntimeConfig,
    layer_name: str,
) -> float | None:
    return runtime_config.typed_layers_config.layer_timeouts_seconds.get(layer_name)


def _timeout_layer_report(next_layer, exc: LayerTimeout) -> LayerReport:
    layer_name = getattr(next_layer, "layer_name", None)
    layer_info = getattr(
        next_layer,
        "layer_info",
        LayerInfo(
            layer_input_description="Layer execution input.",
            layer_output_description="Layer did not complete before its timeout.",
        ),
    )
    layer_report = LayerReport(
        layer_name=layer_name,
        total_duration_ms=float(exc.timeout_seconds) * 1000.0,
        total_sublayer_count=1,
        description=layer_info,
    )
    layer_report.add_sublayer_report(
        SubLayerReport(
            name="Layer Timeout",
            total_duration_ms=float(exc.timeout_seconds) * 1000.0,
            results=LayerTimeoutResult(
                layer_name=exc.layer_name,
                timeout_seconds=exc.timeout_seconds,
                message=str(exc),
            ),
            _extraction_status=ExtractionStatus.UNRECOVERABLE_FAILURE,
        )
    )
    layer_report.set_extraction_status(ExtractionStatus.UNRECOVERABLE_FAILURE)
    return layer_report


def _resource_limits(runtime_config: RuntimeConfig) -> ResourceLimits:
    llm_config = runtime_config.typed_llm_config
    if llm_config is None:
        return ResourceLimits()
    return ResourceLimits(
        max_llm_requests_per_extraction=llm_config.max_requests_per_extraction,
        max_llm_requests_per_run=llm_config.max_requests_per_run,
        max_llm_prompt_chars=llm_config.max_prompt_chars,
        max_llm_request_bytes=llm_config.max_request_bytes,
    )


def _layer_run_limit_exceeded(
    runtime_config: RuntimeConfig,
    layers_run: int,
    flow_manager: FlowManager,
) -> bool:
    next_layer = flow_manager.next_layer
    if next_layer is None:
        return False
    layer_name = getattr(next_layer, "layer_name", None)
    if str(getattr(layer_name, "value", layer_name or "")) == "Extraction Result":
        return False
    return layers_run >= runtime_config.typed_layers_config.max_layer_runs_per_extraction


def _next_llm_layer_budget_exhausted(flow_manager: FlowManager) -> bool:
    return flow_manager.next_layer_requires_llm() and llm_request_budget_exhausted()


def _layer_limit_report(next_layer, runtime_config: RuntimeConfig) -> LayerReport:
    layer_name = getattr(next_layer, "layer_name", None)
    layer_info = getattr(
        next_layer,
        "layer_info",
        LayerInfo(
            layer_input_description="Layer execution input.",
            layer_output_description="Layer did not run because the flow limit was reached.",
        ),
    )
    limit = runtime_config.typed_layers_config.max_layer_runs_per_extraction
    layer_report = LayerReport(
        layer_name=layer_name,
        total_duration_ms=0.0,
        total_sublayer_count=1,
        description=layer_info,
    )
    layer_report.add_sublayer_report(
        SubLayerReport(
            name="Resource Limit",
            total_duration_ms=0.0,
            results=f"Layer run limit exceeded: {limit}.",
            _extraction_status=ExtractionStatus.UNRECOVERABLE_FAILURE,
        )
    )
    layer_report.set_extraction_status(ExtractionStatus.UNRECOVERABLE_FAILURE)
    return layer_report


def _resource_limit_flag(label: str, message: str):
    return make_flag(
        name=FlagName.RESOURCE_LIMIT_EXCEEDED,
        label=label,
        message=message,
        flag_type=FlagType.MANUAL_REVIEW,
        source_step="Resource Limit",
    )

