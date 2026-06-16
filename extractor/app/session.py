from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from extractor.app.constants import MAX_COMPLETED_JOBS
from extractor.app.models import AppJob, OutputSettings, QueuedFile
from extractor.lib.input_records import InputRecord
from extractor.runtime.logging_config import configure_logging, get_logger
from extractor.runtime.paths import default_output_dir

SESSION_VERSION = 1
LOGGER_NAME = "extractor.app"


def app_state_dir() -> Path:
    return default_output_dir() / "_app_state"


def app_session_path() -> Path:
    return app_state_dir() / "session.json"


def app_log_path() -> Path:
    return app_state_dir() / "app.log"


def clear_app_session() -> Path:
    path = app_session_path()
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    return path


def configure_app_logging():
    configure_logging()
    return get_logger(LOGGER_NAME)


def save_app_session(
    *,
    pending_files: list[QueuedFile],
    running_jobs: list[AppJob],
    completed_jobs: list[AppJob],
    output_settings: OutputSettings,
    files_per_run: int,
    auto_run_queued_items: bool,
    auto_run_paused: bool,
) -> Path:
    path = app_session_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": SESSION_VERSION,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "pending_files": [_queued_file_to_dict(item) for item in pending_files],
        "interrupted_files": [
            _queued_file_to_dict(queued)
            for job in running_jobs
            for queued in job.files
        ],
        "completed_jobs": [
            _job_to_dict(job)
            for job in completed_jobs[:MAX_COMPLETED_JOBS]
        ],
        "settings": {
            "files_per_run": int(files_per_run),
            "auto_run_queued_items": bool(auto_run_queued_items),
            "auto_run_paused": bool(auto_run_paused),
            "output_settings": _output_settings_to_dict(output_settings),
        },
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def load_app_session(path: Path | None = None) -> dict[str, Any]:
    session_path = path or app_session_path()
    if not session_path.exists():
        return {}
    payload = json.loads(session_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("version") != SESSION_VERSION:
        return {}
    return payload


def queued_files_from_session(payload: dict[str, Any]) -> list[QueuedFile]:
    pending = payload.get("pending_files", [])
    interrupted = payload.get("interrupted_files", [])
    files: list[QueuedFile] = []
    for item in [*list(interrupted or []), *list(pending or [])]:
        queued = _queued_file_from_dict(item)
        if queued is not None:
            files.append(queued)
    return _dedupe_queued_files(files)


def completed_jobs_from_session(payload: dict[str, Any]) -> list[AppJob]:
    jobs: list[AppJob] = []
    for item in list(payload.get("completed_jobs", []) or []):
        job = _job_from_dict(item)
        if job is not None:
            jobs.append(job)
    return jobs[:MAX_COMPLETED_JOBS]


def settings_from_session(payload: dict[str, Any]) -> dict[str, Any]:
    settings = payload.get("settings", {})
    return dict(settings or {}) if isinstance(settings, dict) else {}


def output_settings_from_session(
    payload: dict[str, Any],
    default: OutputSettings,
) -> OutputSettings:
    settings = settings_from_session(payload)
    restored = _output_settings_from_dict(settings.get("output_settings"))
    return restored or default


def _queued_file_to_dict(queued: QueuedFile) -> dict[str, Any]:
    return {
        "path": str(queued.path) if queued.path is not None else None,
        "input_record": (
            _input_record_to_dict(queued.input_record)
            if queued.input_record is not None
            else None
        ),
        "source_list_path": (
            str(queued.source_list_path)
            if queued.source_list_path is not None
            else None
        ),
    }


def _queued_file_from_dict(data: Any) -> QueuedFile | None:
    if not isinstance(data, dict):
        return None
    input_record = _input_record_from_dict(data.get("input_record"))
    path_value = data.get("path")
    source_list_path = data.get("source_list_path")
    return QueuedFile(
        path=Path(path_value) if path_value else None,
        input_record=input_record,
        source_list_path=Path(source_list_path) if source_list_path else None,
    )


def _input_record_to_dict(record: InputRecord) -> dict[str, Any]:
    return asdict(record)


def _input_record_from_dict(data: Any) -> InputRecord | None:
    if not isinstance(data, dict):
        return None
    source_value = str(data.get("source_value") or "").strip()
    source_kind = str(data.get("source_kind") or "").strip()
    display_title = str(data.get("display_title") or "").strip()
    if not source_value or not source_kind or not display_title:
        return None
    return InputRecord(
        source_value=source_value,
        source_kind=source_kind,
        display_title=display_title,
        row_number=data.get("row_number"),
        source_file=data.get("source_file"),
        source_column=data.get("source_column"),
    )


def _job_to_dict(job: AppJob) -> dict[str, Any]:
    return {
        "job_id": job.job_id,
        "files": [_queued_file_to_dict(item) for item in job.files],
        "output_settings": _output_settings_to_dict(job.output_settings),
        "created_at": job.created_at.isoformat(timespec="seconds"),
        "completed_records": job.completed_records,
        "total_records": job.total_records,
        "successful_count": job.successful_count,
        "manual_review_count": job.manual_review_count,
        "output_dir": str(job.output_dir) if job.output_dir is not None else None,
        "status": job.status,
        "error": job.error,
        "finished_at": (
            job.finished_at.isoformat(timespec="seconds")
            if job.finished_at is not None
            else None
        ),
    }


def _job_from_dict(data: Any) -> AppJob | None:
    if not isinstance(data, dict):
        return None
    output_settings = _output_settings_from_dict(data.get("output_settings"))
    if output_settings is None:
        return None
    created_at = _datetime_from_text(data.get("created_at")) or datetime.now()
    return AppJob(
        job_id=str(data.get("job_id") or "restored"),
        files=[
            queued
            for item in list(data.get("files", []) or [])
            if (queued := _queued_file_from_dict(item)) is not None
        ],
        output_settings=output_settings,
        created_at=created_at,
        completed_records=int(data.get("completed_records") or 0),
        total_records=int(data.get("total_records") or 0),
        successful_count=int(data.get("successful_count") or 0),
        manual_review_count=int(data.get("manual_review_count") or 0),
        output_dir=Path(data["output_dir"]) if data.get("output_dir") else None,
        status=str(data.get("status") or "Completed"),
        error=str(data.get("error") or ""),
        finished_at=_datetime_from_text(data.get("finished_at")),
    )


def _output_settings_to_dict(settings: OutputSettings) -> dict[str, Any]:
    return {
        "data_output_types": list(settings.data_output_types),
        "visual_report": bool(settings.visual_report),
    }


def _output_settings_from_dict(data: Any) -> OutputSettings | None:
    if not isinstance(data, dict):
        return None
    return OutputSettings(
        data_output_types=tuple(
            str(item)
            for item in list(data.get("data_output_types", []) or [])
            if str(item).strip()
        ),
        visual_report=bool(data.get("visual_report", False)),
    )


def _datetime_from_text(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _dedupe_queued_files(files: list[QueuedFile]) -> list[QueuedFile]:
    deduped: list[QueuedFile] = []
    seen: set[str] = set()
    for queued in files:
        key = queued.identity_key
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(queued)
    return deduped
