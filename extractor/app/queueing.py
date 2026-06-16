from __future__ import annotations

from pathlib import Path
from queue import Queue

from extractor.app.constants import DEFAULT_MAX_FILE_LIMIT, SUPPORTED_FILE_SUFFIXES
from extractor.app.models import AddQueuedInputsResult, AppJob, InputListPreview, QueuedFile
from extractor.lib.input_records import (
    SUPPORTED_INPUT_FILE_SUFFIXES,
    SUPPORTED_LOCAL_HTML_SUFFIXES,
    InputRecord,
    input_records_from_file,
    input_records_from_sources,
)


def _load_queued_inputs_worker(
    path_values: tuple[str, ...],
    existing_keys: set[str],
    remaining_capacity: int,
    event_queue: Queue[tuple[str, object]],
) -> None:
    result = _queued_inputs_from_paths(
        path_values,
        existing_keys=existing_keys,
        remaining_capacity=remaining_capacity,
    )
    event_queue.put(("input_load_done", result))


def _load_input_list_preview_worker(
    path_value: str,
    event_queue: Queue[tuple[str, object]],
) -> None:
    event_queue.put(("input_list_preview_done", _input_list_preview_from_path(path_value)))


def _is_input_list_path(path_value: str) -> bool:
    return Path(str(path_value)).suffix.lower() in SUPPORTED_INPUT_FILE_SUFFIXES


def _input_list_preview_from_path(path_value: str) -> InputListPreview:
    path = Path(str(path_value)).expanduser()
    try:
        path = path.resolve()
    except OSError:
        return InputListPreview(
            path=path,
            errors=[f"Could not read path: {path_value}"],
        )
    if not path.exists() or path.suffix.lower() not in SUPPORTED_INPUT_FILE_SUFFIXES:
        return InputListPreview(
            path=path,
            errors=[f"Unsupported input list: {path.name}"],
        )
    try:
        records = input_records_from_file(str(path))
    except (OSError, ValueError, RuntimeError) as exc:
        return InputListPreview(path=path, errors=[f"{path.name}: {exc}"])
    return InputListPreview(path=path, records=_dedupe_input_records(records))


def _queued_inputs_from_paths(
    path_values: tuple[str, ...],
    *,
    existing_keys: set[str] | None = None,
    remaining_capacity: int = DEFAULT_MAX_FILE_LIMIT,
) -> AddQueuedInputsResult:
    existing = set(existing_keys or set())
    queued_files: list[QueuedFile] = []
    errors: list[str] = []
    skipped_count = 0
    capacity = max(0, remaining_capacity)
    queue_limit = len(existing) + capacity
    for value in path_values:
        path = Path(str(value)).expanduser()
        try:
            path = path.resolve()
        except OSError:
            errors.append(f"Could not read path: {value}")
            continue
        if not path.exists() or path.suffix.lower() not in SUPPORTED_FILE_SUFFIXES:
            errors.append(f"Unsupported file: {path.name}")
            continue
        if len(queued_files) >= capacity:
            errors.append(
                f"Active input limit reached: {queue_limit} not-yet-completed items."
            )
            break
        if path.suffix.lower() in SUPPORTED_LOCAL_HTML_SUFFIXES:
            queued = QueuedFile(path=path)
            if queued.identity_key in existing:
                skipped_count += 1
                continue
            queued_files.append(queued)
            existing.add(queued.identity_key)
            continue
        try:
            records = input_records_from_file(str(path))
        except (OSError, ValueError, RuntimeError) as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        if not records:
            errors.append(f"{path.name}: no usable URLs or local HTML paths found.")
            continue
        result = _queued_inputs_from_records(
            records,
            source_list_path=path,
            existing_keys=existing,
            remaining_capacity=capacity - len(queued_files),
        )
        queued_files.extend(result.queued_files)
        errors.extend(result.errors)
        skipped_count += result.skipped_count
        existing.update(queued.identity_key for queued in result.queued_files)
    return AddQueuedInputsResult(
        queued_files=queued_files,
        errors=errors,
        skipped_count=skipped_count,
    )


def _queued_inputs_from_urls(
    url_values: tuple[str, ...],
    *,
    existing_keys: set[str] | None = None,
    remaining_capacity: int = DEFAULT_MAX_FILE_LIMIT,
) -> AddQueuedInputsResult:
    existing = set(existing_keys or set())
    queued_files: list[QueuedFile] = []
    errors: list[str] = []
    skipped_count = 0
    capacity = max(0, remaining_capacity)
    queue_limit = len(existing) + capacity
    for value in url_values:
        clean_value = str(value or "").strip()
        if not clean_value:
            continue
        if len(queued_files) >= capacity:
            errors.append(
                f"Active input limit reached: {queue_limit} not-yet-completed items."
            )
            break
        try:
            records = input_records_from_sources(direct_values=[clean_value])
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
            continue
        for record in records:
            queued = QueuedFile(input_record=record)
            if queued.identity_key in existing:
                skipped_count += 1
                continue
            queued_files.append(queued)
            existing.add(queued.identity_key)
    return AddQueuedInputsResult(
        queued_files=queued_files,
        errors=errors,
        skipped_count=skipped_count,
    )


def _queued_inputs_from_records(
    records: list[InputRecord],
    *,
    source_list_path: Path,
    existing_keys: set[str] | None = None,
    remaining_capacity: int = DEFAULT_MAX_FILE_LIMIT,
    start_index: int | None = None,
    end_index: int | None = None,
) -> AddQueuedInputsResult:
    existing = set(existing_keys or set())
    queued_files: list[QueuedFile] = []
    errors: list[str] = []
    skipped_count = 0
    selected_records = _selected_records(
        records,
        start_index=start_index,
        end_index=end_index,
    )
    capacity = max(0, remaining_capacity)
    queue_limit = len(existing) + capacity
    for record in selected_records:
        if len(queued_files) >= capacity:
            errors.append(
                f"Active input limit reached: {queue_limit} not-yet-completed items."
            )
            break
        queued = QueuedFile(
            input_record=record,
            source_list_path=source_list_path,
        )
        if queued.identity_key in existing:
            skipped_count += 1
            continue
        queued_files.append(queued)
        existing.add(queued.identity_key)
    return AddQueuedInputsResult(
        queued_files=queued_files,
        errors=errors,
        skipped_count=skipped_count,
    )


def _input_records_for_files(files: list[QueuedFile]) -> list[InputRecord]:
    records: list[InputRecord] = []
    for queued in files:
        if queued.input_record is not None:
            records.append(queued.input_record)
            continue
        if queued.path is not None:
            records.extend(input_records_from_sources(direct_values=[str(queued.path)]))
    return _dedupe_input_records(records)


def _active_input_files(
    pending_files: list[QueuedFile],
    running_jobs: list[AppJob],
) -> list[QueuedFile]:
    return [
        *pending_files,
        *[queued for job in running_jobs for queued in job.files],
    ]


def _active_input_count(
    pending_files: list[QueuedFile],
    running_jobs: list[AppJob],
) -> int:
    return len(_active_input_files(pending_files, running_jobs))


def _active_input_identity_keys(
    pending_files: list[QueuedFile],
    running_jobs: list[AppJob],
) -> set[str]:
    return {
        queued.identity_key
        for queued in _active_input_files(pending_files, running_jobs)
    }


def _dedupe_input_records(records: list[InputRecord]) -> list[InputRecord]:
    deduped: list[InputRecord] = []
    seen: set[str] = set()
    for record in records:
        key = record.source_value.casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped


def _selected_records(
    records: list[InputRecord],
    *,
    start_index: int | None,
    end_index: int | None,
) -> list[InputRecord]:
    if not records:
        return []
    start = max(1, int(start_index or 1))
    end = min(len(records), int(end_index or len(records)))
    if start > end:
        return []
    return records[start - 1:end]
