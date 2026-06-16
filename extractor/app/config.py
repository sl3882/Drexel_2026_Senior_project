from __future__ import annotations

from extractor.app.constants import (
    DATA_OUTPUT_TYPES,
    DEFAULT_AUTO_RUN_QUEUED_ITEMS,
    DEFAULT_FILES_PER_RUN,
    DEFAULT_MAX_FILES_PER_RUN,
    DEFAULT_MAX_FILE_LIMIT,
)
from extractor.app.models import AppLimits, OutputSettings
from extractor.runtime.config.schema import RuntimeConfig


def _app_limits_from_runtime_config(runtime_config: RuntimeConfig) -> AppLimits:
    app_config = dict(
        getattr(runtime_config, "run_config", {}).get("app", {}) or {}
    )
    max_file_limit = _positive_int_or_default(
        _app_max_file_limit_value(app_config),
        DEFAULT_MAX_FILE_LIMIT,
    )
    files_per_run = _positive_int_or_default(
        app_config.get("files_per_run"),
        DEFAULT_FILES_PER_RUN,
    )
    max_files_per_run = _positive_int_or_default(
        app_config.get("max_files_per_run"),
        DEFAULT_MAX_FILES_PER_RUN,
    )
    max_files_per_run = max(1, min(max_files_per_run, max_file_limit))
    files_per_run = max(1, min(files_per_run, max_files_per_run))
    return AppLimits(
        max_file_limit=max_file_limit,
        files_per_run=files_per_run,
        max_files_per_run=max_files_per_run,
        auto_run_queued_items=_bool_or_default(
            app_config.get("auto_run_queued_items"),
            DEFAULT_AUTO_RUN_QUEUED_ITEMS,
        ),
    )


def _output_settings_from_runtime_config(runtime_config: RuntimeConfig) -> OutputSettings:
    configured_output_types = tuple(
        runtime_config.typed_input_output_config.output_types
    )
    output_types = tuple(
        output_type
        for output_type in configured_output_types
        if output_type in DATA_OUTPUT_TYPES
    )
    return OutputSettings(
        data_output_types=output_types,
        visual_report="visual_report" in configured_output_types,
    )


def _output_settings_summary(settings: OutputSettings) -> str:
    labels = settings.enabled_labels
    if not labels:
        return "No outputs selected"
    if len(labels) <= 2:
        return ", ".join(labels)
    return f"{', '.join(labels[:2])} + {len(labels) - 2} more"


def _positive_int_or_default(value: object, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _bool_or_default(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    return default


def _app_max_file_limit_value(app_config: dict) -> object:
    return app_config.get("max_file_limit", app_config.get("max_queued_files"))
