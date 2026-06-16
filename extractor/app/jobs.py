from __future__ import annotations

from pathlib import Path

from extractor.app.constants import MAX_COMPLETED_JOBS
from extractor.app.models import AppJob, QueuedFile
from extractor.runtime.paths import available_run_id


def _updated_job(job: AppJob, **updates) -> AppJob:
    copy = _copy_job(job)
    for name, value in updates.items():
        setattr(copy, name, value)
    return copy


def _copy_job(job: AppJob) -> AppJob:
    return AppJob(
        job_id=job.job_id,
        files=list(job.files),
        output_settings=job.output_settings,
        created_at=job.created_at,
        completed_records=job.completed_records,
        total_records=job.total_records,
        successful_count=job.successful_count,
        manual_review_count=job.manual_review_count,
        output_dir=job.output_dir,
        status=job.status,
        error=job.error,
        finished_at=job.finished_at,
    )


def _job_status_line(job: AppJob) -> str:
    if job.status == "Cancelled":
        return f"Cancelled after {job.completed_records} of {job.total_records or '?'} records."
    if job.status == "Failed":
        return f"Failed after {job.completed_records} of {job.total_records or '?'} records."
    return (
        f"{job.successful_count} successful extraction, "
        f"{job.manual_review_count} manual review."
    )


def _job_outcome_label(job: AppJob) -> str:
    if job.status == "Cancelled":
        return "Cancelled"
    if job.status == "Failed":
        return "Failed"
    if job.manual_review_count:
        return "Manual review"
    return "Successful extraction"


def _job_pill_style(job: AppJob) -> str:
    if job.status == "Cancelled":
        return "WarningPill.TLabel"
    if job.status == "Failed":
        return "ErrorPill.TLabel"
    if job.manual_review_count:
        return "ErrorPill.TLabel"
    return "SuccessPill.TLabel"


def _running_job_state_label(job: AppJob) -> str:
    if job.status == "Cancelling":
        return "Cancelling"
    return "Waiting" if job.status == "Waiting" else "Running"


def _running_job_pill_style(job: AppJob) -> str:
    if job.status == "Cancelling":
        return "ErrorPill.TLabel"
    return "Pill.TLabel" if job.status == "Waiting" else "WarningPill.TLabel"


def _running_job_status_line(job: AppJob) -> str:
    item_count = len(job.files)
    item_text = f"{item_count} item{'s' if item_count != 1 else ''}"
    if job.status == "Cancelling":
        return f"Cancellation requested | {item_text}"
    if job.status == "Waiting":
        return f"Waiting for earlier runs | {item_text}"
    if job.total_records:
        return (
            f"{job.status} | {job.completed_records} of "
            f"{job.total_records} records | {item_text}"
        )
    return f"{job.status} | {item_text}"


def _replace_job_by_id(
    jobs: list[AppJob],
    updated_job: AppJob,
) -> list[AppJob]:
    return [
        updated_job if job.job_id == updated_job.job_id else job
        for job in jobs
    ]


def _without_job_by_id(jobs: list[AppJob], job_id: str) -> list[AppJob]:
    return [job for job in jobs if job.job_id != job_id]


def _next_waiting_job(jobs: list[AppJob]) -> AppJob | None:
    return next((job for job in jobs if job.status == "Waiting"), None)


def _limited_completed_jobs(
    jobs: list[AppJob],
    limit: int = MAX_COMPLETED_JOBS,
) -> list[AppJob]:
    return list(jobs[:max(0, limit)])


def _reserved_run_ids(
    running_jobs: list[AppJob],
    completed_jobs: list[AppJob],
) -> set[str]:
    return {job.job_id for job in (*running_jobs, *completed_jobs)}


def _available_run_id(
    output_dir: Path | str,
    base_run_id: str,
    reserved_run_ids: set[str] | None = None,
) -> str:
    return available_run_id(output_dir, base_run_id, reserved_run_ids)


def _take_next_run_files(
    pending_files: list[QueuedFile],
    files_per_run: int,
) -> tuple[list[QueuedFile], list[QueuedFile]]:
    count = max(1, int(files_per_run or 1))
    return list(pending_files[:count]), list(pending_files[count:])
