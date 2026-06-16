from __future__ import annotations

import logging

from extractor.runtime.logging_config import configure_logging
from extractor.lib.reports.execution_report import ExecutionReport
from extractor.reports.output import OutputArtifacts

logger = logging.getLogger(__name__)


def print_interrupted_output(output_artifacts: OutputArtifacts) -> None:
    configure_logging()
    logger.info("Execution interrupted. Outputs include completed inputs only.")
    output_dir = _run_output_dir(output_artifacts)
    if output_dir is not None:
        logger.info("Output folder: %s", output_dir)


def print_execution_outputs(
    execution_report: ExecutionReport,
    output_artifacts: OutputArtifacts,
) -> None:
    configure_logging()
    stats = execution_report.execution_stats
    logger.info(
        "Completed execution: "
        f"{stats.successful_extraction_count} successful extraction, "
        f"{stats.manual_review_count} manual review."
    )
    output_dir = _run_output_dir(output_artifacts)
    if output_dir is not None:
        logger.info("Output folder: %s", output_dir)


def _run_output_dir(output_artifacts: OutputArtifacts):
    paths = [
        output_artifacts.csv_output_path,
        output_artifacts.xlsx_output_path,
        getattr(output_artifacts, "txt_output_path", None),
        output_artifacts.review_report_path,
        *output_artifacts.highlighted_html_paths,
        *output_artifacts.visual_report_paths,
    ]
    path = next((item for item in paths if item is not None), None)
    if path is None:
        return None
    if path.parent.name in {"highlighted_html", "visual_report"}:
        return path.parent.parent
    return path.parent
