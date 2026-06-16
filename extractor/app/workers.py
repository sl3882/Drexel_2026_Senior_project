from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from queue import Queue
from threading import Event

from extractor.app.jobs import _copy_job, _updated_job
from extractor.app.models import AppJob
from extractor.app.queueing import _input_records_for_files
from extractor.execution import single_extraction_report_for
from extractor.runtime.config import load_runtime_config
from extractor.lib.input_records import InputRecord
from extractor.lib.reports.execution_report import ExecutionReport
from extractor.reports.output import OutputArtifacts, create_output_config, create_outputs


class JobCancelled(Exception):
    pass


def _run_job_worker(
    job: AppJob,
    event_queue: Queue[tuple[str, object]],
    cancel_event: Event,
) -> None:
    try:
        _raise_if_cancelled(cancel_event)
        event_queue.put(("progress", _updated_job(job, status="Loading files")))
        runtime_config = load_runtime_config()
        input_records = _input_records_for_files(job.files)
        _raise_if_cancelled(cancel_event)
        if not input_records:
            raise ValueError("No input records were found in the queued files.")
        max_records = runtime_config.typed_input_output_config.max_input_records
        if len(input_records) > max_records:
            raise ValueError(
                f"Input record count {len(input_records)} exceeds configured limit {max_records}."
            )
        job.total_records = len(input_records)
        execution_report = ExecutionReport()
        output_config = create_output_config(
            runtime_config,
            run_id=job.job_id,
            visual_enabled=job.output_settings.visual_report,
        )
        output_config = replace(
            output_config,
            output_types=job.output_settings.data_output_types,
        )
        for index, input_record in enumerate(input_records, start=1):
            _raise_if_cancelled(cancel_event)
            job.status = f"Extracting {input_record.display_title}"
            job.completed_records = index - 1
            event_queue.put(("progress", _copy_job(job)))
            _run_one_record(input_record, runtime_config, execution_report)
            _raise_if_cancelled(cancel_event)
            job.completed_records = index
            event_queue.put(("progress", _copy_job(job)))

        _raise_if_cancelled(cancel_event)
        artifacts = create_outputs(
            execution_report,
            output_config,
            create_data_outputs=True,
        )
        stats = execution_report.execution_stats
        job.successful_count = stats.successful_extraction_count
        job.manual_review_count = stats.manual_review_count
        job.output_dir = _output_dir_from_artifacts(artifacts)
        job.status = "Completed"
        job.finished_at = datetime.now()
        event_queue.put(("done", _copy_job(job)))
    except JobCancelled:
        job.status = "Cancelled"
        job.error = "Cancelled by user."
        event_queue.put(("cancelled", _copy_job(job)))
    except Exception as exc:
        if cancel_event.is_set():
            job.status = "Cancelled"
            job.error = "Cancelled by user."
            event_queue.put(("cancelled", _copy_job(job)))
            return
        job.status = "Failed"
        job.error = str(exc)
        job.finished_at = datetime.now()
        event_queue.put(("done", _copy_job(job)))


def _run_one_record(
    input_record: InputRecord,
    runtime_config,
    execution_report: ExecutionReport,
) -> None:
    from extractor.runner import run_single_extraction

    single_report = single_extraction_report_for(input_record)
    execution_report.add_single_extraction_report(
        run_single_extraction(single_report, runtime_config)
    )


def _output_dir_from_artifacts(artifacts: OutputArtifacts) -> Path | None:
    paths = [
        artifacts.csv_output_path,
        artifacts.xlsx_output_path,
        artifacts.txt_output_path,
        artifacts.review_report_path,
        *artifacts.highlighted_html_paths,
        *artifacts.visual_report_paths,
    ]
    path = next((item for item in paths if item is not None), None)
    if path is None:
        return None
    if path.parent.name in {"highlighted_html", "visual_report"}:
        return path.parent.parent
    return path.parent


def _raise_if_cancelled(cancel_event: Event) -> None:
    if cancel_event.is_set():
        raise JobCancelled()
