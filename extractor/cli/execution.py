from __future__ import annotations

import logging
import os

from extractor.cli.arguments import (
    _cli_usage,
    _flatten_cli_profile_args,
    _selected_input_records,
    _validate_input_record_count,
    input_records_from_args,
    parse_args,
)
from extractor.cli.preview import _confirm_input_records
from extractor.cli.printing import (
    print_execution_outputs,
    print_interrupted_output,
)
from extractor.execution import run_id, single_extraction_report_for
from extractor.runtime.config import (
    load_runtime_config,
    with_active_extraction_profiles,
)
from extractor.runtime.logging_config import configure_logging
from extractor.lib.input_records import InputRecord
from extractor.lib.reports.execution_report import ExecutionReport
from extractor.reports.output import create_output_config, create_outputs

logger = logging.getLogger(__name__)


LLM_CONFIG_WARNING = """\
WARNING: LLM configuration is incomplete.

LLM-backed checks are enabled, but the required configuration is missing or empty.
Provide the missing LLM configuration, or run with LLM disabled.
"""


def main(argv: list[str] | None = None) -> None:
    configure_logging()
    args = parse_args(argv)
    run_cli(args)


def run_cli(args) -> None:
    runtime_config = _load_runtime_config_with_llm_prompt()
    if args.app:
        from extractor.app import launch_app

        launch_app(runtime_config=runtime_config)
        return

    run_identifier = run_id()
    if args.profile:
        runtime_config = with_active_extraction_profiles(
            runtime_config,
            _flatten_cli_profile_args(args.profile),
        )
    try:
        input_records = _load_selected_input_records(args, runtime_config)
    except (FileNotFoundError, ValueError) as exc:
        logger.error(_cli_usage(str(exc)))
        raise SystemExit(2) from exc
    if not _confirm_input_records(
        input_records,
        runtime_config=runtime_config,
        visual_enabled=args.visual,
    ):
        logger.info("Extraction cancelled.")
        return

    execution_report = ExecutionReport()
    output_config = create_output_config(
        runtime_config,
        run_id=run_identifier,
        visual_enabled=args.visual,
    )

    try:
        output_artifacts = _run_input_records(
            input_records=input_records,
            runtime_config=runtime_config,
            execution_report=execution_report,
            output_config=output_config,
        )
    except KeyboardInterrupt:
        output_artifacts = create_outputs(execution_report, output_config)
        print_interrupted_output(output_artifacts)
        return

    print_execution_outputs(execution_report, output_artifacts)


def _load_runtime_config_with_llm_prompt():
    try:
        runtime_config = load_runtime_config()
    except ValueError as exc:
        if not _is_llm_config_error(exc):
            raise
        return _confirm_and_reload_without_llm(str(exc))
    reason = _missing_llm_credentials_reason(runtime_config)
    if reason:
        return _confirm_and_reload_without_llm(reason)
    return runtime_config


def _is_llm_config_error(exc: ValueError) -> bool:
    return str(exc).startswith("LLM config ")


def _missing_llm_credentials_reason(runtime_config) -> str:
    llm_config = dict(getattr(runtime_config, "llm_config", {}) or {})
    if not llm_config:
        return ""
    api_key = str(llm_config.get("api_key") or "").strip()
    api_key_env = str(llm_config.get("api_key_env") or "").strip()
    if api_key:
        return ""
    if api_key_env:
        if os.environ.get(api_key_env):
            return ""
        return f'Missing API key environment variable "{api_key_env}".'
    if "api_key" in llm_config or "api_key_env" in llm_config:
        return "Missing API key for the active LLM provider."
    return ""


def _confirm_and_reload_without_llm(reason: str):
    configure_logging()
    logger.warning(LLM_CONFIG_WARNING.rstrip())
    if reason:
        logger.warning("Details: %s", reason)
    if not _ask_continue_without_llm():
        logger.warning("Cancelled. Configure LLM or set EXTRACTOR_LLM_ENABLED=0.")
        raise SystemExit(2)
    os.environ["EXTRACTOR_LLM_ENABLED"] = "0"
    return load_runtime_config()


def _ask_continue_without_llm() -> bool:
    try:
        answer = input("Continue without LLM? [y/N]: ")
    except EOFError:
        return False
    return answer.strip().casefold() in {"y", "yes"}


def _load_selected_input_records(args, runtime_config) -> list[InputRecord]:
    input_records = input_records_from_args(args)
    input_records = _selected_input_records(
        input_records,
        start_index=args.start_index,
        end_index=args.end_index,
    )
    _validate_input_record_count(
        input_records,
        max_input_records=runtime_config.typed_input_output_config.max_input_records,
    )
    return input_records


def _run_input_records(
    *,
    input_records: list[InputRecord],
    runtime_config,
    execution_report: ExecutionReport,
    output_config,
):
    from extractor.runner import run_single_extraction

    for input_record in input_records:
        single_extraction_report = single_extraction_report_for(input_record)
        completed_report = run_single_extraction(
            single_extraction_report,
            runtime_config,
        )
        execution_report.add_single_extraction_report(completed_report)

    return create_outputs(
        execution_report,
        output_config,
        create_data_outputs=True,
    )

