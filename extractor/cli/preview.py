from __future__ import annotations

import logging

from extractor.runtime.logging_config import configure_logging
from extractor.lib.input_records import InputRecord

logger = logging.getLogger(__name__)


def _confirm_input_records(
    input_records: list[InputRecord],
    *,
    runtime_config,
    visual_enabled: bool,
) -> bool:
    configure_logging()
    logger.info(
        _input_confirmation_text(
            input_records,
            runtime_config=runtime_config,
            visual_enabled=visual_enabled,
        )
    )
    try:
        answer = input("Extract these files? [y/N]: ").strip().casefold()
    except EOFError:
        return False
    return answer in {"y", "yes"}


def _input_confirmation_text(
    input_records: list[InputRecord],
    *,
    runtime_config=None,
    visual_enabled: bool = False,
    max_preview_count: int = 5,
) -> str:
    divider = "-" * 64
    lines = [
        "",
        "Extraction Preview",
        divider,
        f"Files      : {len(input_records)}",
    ]
    lines.extend(_input_confirmation_settings(runtime_config, visual_enabled))
    column_label = _input_confirmation_column_label(input_records)
    if column_label:
        lines.append(f"Column     : {column_label}")
    lines.extend(["", "Inputs", divider])
    preview_records = input_records[:max_preview_count]
    for index, record in enumerate(preview_records, start=1):
        if index > 1:
            lines.append("")
        lines.append(
            f"{index:>2}. {record.display_title}"
            f"{_input_record_location_text(record, prefix='  ')}"
        )
        lines.append(f"    Source : {record.source_value}")
    remaining_count = len(input_records) - len(preview_records)
    if remaining_count > 0:
        lines.extend(["", f"    ... {remaining_count} more"])
    lines.append("")
    return "\n".join(lines)


def _input_confirmation_settings(runtime_config, visual_enabled: bool) -> list[str]:
    if runtime_config is None:
        return []
    profiles = runtime_config.typed_extraction_profiles_config.active_profiles
    output_types = list(runtime_config.typed_input_output_config.output_types)
    if visual_enabled and "visual_report" not in output_types:
        output_types.append("visual_report")
    llm_config = runtime_config.typed_llm_config
    llm_text = "disabled"
    if llm_config is not None:
        llm_text = f"enabled ({llm_config.provider} / {llm_config.model})"
    return [
        f"Profiles   : {_join_preview_values(profiles)}",
        f"Outputs    : {_join_preview_values(output_types)}",
        f"LLM        : {llm_text}",
    ]


def _join_preview_values(values) -> str:
    cleaned = [str(value).strip() for value in values if str(value).strip()]
    return ", ".join(cleaned) if cleaned else "none"


def _input_confirmation_column_label(input_records: list[InputRecord]) -> str:
    labels = [
        str(getattr(record, "source_column", "") or "").strip()
        for record in input_records
        if str(getattr(record, "source_column", "") or "").strip()
    ]
    unique_labels = []
    seen = set()
    for label in labels:
        key = label.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique_labels.append(label)
    if not unique_labels:
        return ""
    if len(unique_labels) == 1:
        return unique_labels[0]
    return ", ".join(unique_labels[:3]) + ("..." if len(unique_labels) > 3 else "")


def _input_record_location_text(record: InputRecord, *, prefix: str = "") -> str:
    details = []
    if getattr(record, "source_column", None):
        details.append(f"column {record.source_column}")
    if getattr(record, "row_number", None):
        details.append(f"row {record.row_number}")
    return f"\n{prefix}{', '.join(details)}" if details else ""
