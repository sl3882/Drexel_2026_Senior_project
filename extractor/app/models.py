from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from extractor.app.constants import (
    DEFAULT_AUTO_RUN_QUEUED_ITEMS,
    DEFAULT_FILES_PER_RUN,
    DEFAULT_MAX_FILES_PER_RUN,
    DEFAULT_MAX_FILE_LIMIT,
    OUTPUT_LABELS,
)
from extractor.lib.input_records import SUPPORTED_LOCAL_HTML_SUFFIXES, InputRecord


@dataclass(frozen=True)
class QueuedFile:
    path: Path | None = None
    input_record: InputRecord | None = None
    source_list_path: Path | None = None

    @property
    def display_name(self) -> str:
        if self.input_record is not None:
            return self.input_record.display_title
        return self.path.name if self.path is not None else "Input"

    @property
    def kind(self) -> str:
        if self.input_record is not None:
            if self.input_record.source_kind == "url":
                return "URL"
            return "HTML"
        if self.path is None:
            return "Input"
        suffix = self.path.suffix.lower()
        if suffix in SUPPORTED_LOCAL_HTML_SUFFIXES:
            return "HTML"
        if suffix == ".csv":
            return "CSV"
        if suffix == ".xlsx":
            return "XLSX"
        return "File"

    @property
    def source_value(self) -> str:
        if self.input_record is not None:
            return self.input_record.source_value
        return str(self.path) if self.path is not None else ""

    @property
    def identity_key(self) -> str:
        return self.source_value.casefold()

    @property
    def source_label(self) -> str:
        if self.input_record is None or not self.input_record.source_file:
            return "Direct input"
        source_name = Path(self.input_record.source_file).name
        if self.input_record.row_number is not None:
            return f"From {source_name} row {self.input_record.row_number}"
        return f"From {source_name}"


@dataclass(frozen=True)
class AddQueuedInputsResult:
    queued_files: list[QueuedFile] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    skipped_count: int = 0


@dataclass(frozen=True)
class InputListPreview:
    path: Path
    records: list[InputRecord] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def total_count(self) -> int:
        return len(self.records)


@dataclass
class AppJob:
    job_id: str
    files: list[QueuedFile]
    output_settings: "OutputSettings"
    created_at: datetime = field(default_factory=datetime.now)
    completed_records: int = 0
    total_records: int = 0
    successful_count: int = 0
    manual_review_count: int = 0
    output_dir: Path | None = None
    status: str = "Queued"
    error: str = ""
    finished_at: datetime | None = None

    @property
    def cancellation_requested(self) -> bool:
        return self.status == "Cancelling"


@dataclass(frozen=True)
class OutputSettings:
    data_output_types: tuple[str, ...]
    visual_report: bool

    @property
    def enabled_labels(self) -> tuple[str, ...]:
        labels = [OUTPUT_LABELS[name] for name in self.data_output_types]
        if self.visual_report:
            labels.append(OUTPUT_LABELS["visual_report"])
        return tuple(labels)


@dataclass(frozen=True)
class AppLimits:
    max_file_limit: int = DEFAULT_MAX_FILE_LIMIT
    files_per_run: int = DEFAULT_FILES_PER_RUN
    max_files_per_run: int = DEFAULT_MAX_FILES_PER_RUN
    auto_run_queued_items: bool = DEFAULT_AUTO_RUN_QUEUED_ITEMS


@dataclass(frozen=True)
class RunPreview:
    files: list[QueuedFile]
    files_per_run: int
    browse_remaining_count: int
    output_settings: OutputSettings
    auto_run_queued_items: bool
    auto_run_paused: bool = False
