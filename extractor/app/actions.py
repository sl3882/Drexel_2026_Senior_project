from __future__ import annotations

import multiprocessing
from queue import Empty
import threading
from time import monotonic
from tkinter import filedialog, messagebox

from extractor.app.constants import MAX_COMPLETED_JOBS
from extractor.app.jobs import (
    _available_run_id,
    _copy_job,
    _job_status_line,
    _limited_completed_jobs,
    _next_waiting_job,
    _replace_job_by_id,
    _reserved_run_ids,
    _take_next_run_files,
    _without_job_by_id,
)
from extractor.app.models import AddQueuedInputsResult, AppJob, InputListPreview, RunPreview
from extractor.app.queueing import (
    _active_input_count,
    _active_input_identity_keys,
    _is_input_list_path,
    _load_input_list_preview_worker,
    _load_queued_inputs_worker,
    _queued_inputs_from_urls,
)
from extractor.app.session import clear_app_session
from extractor.app.workers import _run_job_worker
from extractor.execution import run_id
from extractor.runtime.paths import default_output_dir

PROGRESS_UI_RENDER_INTERVAL_SECONDS = 0.35
WORKER_CANCEL_TERMINATE_DELAY_MS = 1500


class AppActionsMixin:
    def _browse_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Choose extraction files",
            filetypes=[
                ("Supported files", "*.htm *.html *.csv *.xlsx"),
                ("HTML files", "*.htm *.html"),
                ("Input lists", "*.csv *.xlsx"),
                ("All files", "*.*"),
            ],
        )
        self._add_paths(paths)

    def _on_drop(self, paths: tuple[str, ...]) -> None:
        self._add_paths(paths)

    def _add_url(self, url: str) -> None:
        clean_url = str(url or "").strip()
        if not clean_url:
            return
        if self.browse_loading:
            messagebox.showinfo(
                "Still loading",
                "Wait for the current file list to finish loading.",
            )
            return
        remaining_capacity = self._remaining_active_input_capacity()
        if remaining_capacity <= 0:
            self._show_active_input_limit_message()
            return
        result = _queued_inputs_from_urls(
            (clean_url,),
            existing_keys=self._active_input_identity_keys(),
            remaining_capacity=remaining_capacity,
        )
        self._finish_add_paths(result)

    def _add_paths(self, paths) -> None:
        path_values = tuple(str(value) for value in paths if str(value).strip())
        if not path_values:
            return
        if self.browse_loading:
            messagebox.showinfo(
                "Still loading",
                "Wait for the current file list to finish loading.",
            )
            return
        input_list_values = tuple(value for value in path_values if _is_input_list_path(value))
        if len(input_list_values) == 1 and len(path_values) == 1:
            self._preview_input_list(path_values[0])
            return
        if input_list_values:
            messagebox.showinfo(
                "Add input lists one at a time",
                "Add one CSV or XLSX file at a time to choose an import range.",
                parent=self.root,
            )
            return
        remaining_capacity = self._remaining_active_input_capacity()
        if remaining_capacity <= 0:
            self._show_active_input_limit_message()
            return
        self.browse_loading = True
        self.status_text.set("Loading input files...")
        self._mark_tab_dirty("browse", flush=True)
        existing_keys = self._active_input_identity_keys()
        self.input_load_thread = threading.Thread(
            target=_load_queued_inputs_worker,
            args=(path_values, existing_keys, remaining_capacity, self.event_queue),
            daemon=True,
        )
        self.input_load_thread.start()

    def _preview_input_list(self, path_value: str) -> None:
        if self._remaining_active_input_capacity() <= 0:
            self._show_active_input_limit_message()
            return
        self.browse_loading = True
        self.status_text.set("Reading input list...")
        self._mark_tab_dirty("browse", flush=True)
        self.input_load_thread = threading.Thread(
            target=_load_input_list_preview_worker,
            args=(path_value, self.event_queue),
            daemon=True,
        )
        self.input_load_thread.start()

    def _finish_add_paths(
        self,
        result: AddQueuedInputsResult,
        *,
        refresh: bool = True,
    ) -> None:
        self.browse_loading = False
        if result.queued_files:
            if not self.pending_files:
                self.browse_page_index = 0
            self.pending_files.extend(result.queued_files)
            item_count = len(result.queued_files)
            self.status_text.set(
                f"Added {item_count} item{'s' if item_count != 1 else ''}."
            )
        elif result.skipped_count:
            self.status_text.set("No new items added.")
        else:
            self.status_text.set("No input items found.")
        if result.errors:
            messagebox.showwarning("Some inputs were not added", "\n".join(result.errors[:8]))
        self.input_load_thread = None
        self._save_session("input add")
        if refresh:
            self._mark_tab_dirty("browse")

    def _clear_pending_files(self) -> None:
        if self.browse_loading:
            return
        if not self.pending_files:
            return
        item_count = len(self.pending_files)
        if not messagebox.askyesno(
            "Clear queue?",
            f"Remove {item_count} queued item{'s' if item_count != 1 else ''}?",
            parent=self.root,
        ):
            return
        self.pending_files.clear()
        self.browse_page_index = 0
        self.status_text.set("Queue cleared.")
        self._save_session("browse clear")
        self._mark_tab_dirty("browse", flush=True)

    def _reset_app_data(self) -> None:
        if self.browse_loading:
            messagebox.showinfo(
                "Inputs still loading",
                "Wait for the current input import to finish before resetting app data.",
                parent=self.root,
            )
            return
        active_run_text = (
            "\n\nAny active extraction run will be stopped."
            if self.running_jobs or self._worker_is_running()
            else ""
        )
        if not messagebox.askyesno(
            "Reset app data?",
            "This clears the Browse queue, Running queue, Completed history, "
            "run settings, output selections, and the saved app session.\n\n"
            "Generated output folders will not be deleted."
            f"{active_run_text}",
            parent=self.root,
        ):
            return
        self._stop_worker_for_reset()
        self._drain_app_event_queue()
        self.pending_files.clear()
        self.running_jobs.clear()
        self.completed_jobs.clear()
        self.worker_cancel_events.clear()
        self.worker_job_id = None
        self.input_load_thread = None
        self.output_settings = self.default_output_settings
        self.files_per_run = self.app_limits.files_per_run
        self.auto_run_queued_items = self.app_limits.auto_run_queued_items
        self.auto_run_paused = False
        self.browse_page_index = 0
        self.completed_filter = "all"
        self.pending_row_order = ()
        self.running_row_order = ()
        self.completed_row_order = ()
        self.running_progress_render_signatures.clear()
        self.running_progress_render_times.clear()
        self.pending_progress_render_job_ids.clear()
        session_path = clear_app_session()
        self.status_text.set("App data reset.")
        self.logger.info("Reset app data and removed session file: %s.", session_path)
        self._mark_tab_dirty("browse", "running", "completed", flush=True)

    def _stop_worker_for_reset(self) -> None:
        for cancel_event in self.worker_cancel_events.values():
            cancel_event.set()
        process = self.worker_process
        if process is None:
            return
        if process.is_alive():
            process.terminate()
            process.join(timeout=1)
        if process.is_alive():
            process.kill()
            process.join(timeout=1)
        try:
            process.close()
        except ValueError:
            pass
        self.worker_process = None

    def _drain_app_event_queue(self) -> None:
        while True:
            try:
                self.event_queue.get_nowait()
            except Empty:
                return

    def _remove_pending_file(self, identity_key: str) -> None:
        self.pending_files = [
            queued for queued in self.pending_files if queued.identity_key != identity_key
        ]
        self._save_session("browse remove")
        self._mark_tab_dirty("browse", flush=True)

    def _start_extraction(self) -> None:
        if self.browse_loading:
            messagebox.showinfo(
                "Inputs still loading",
                "Wait for the input list to finish loading before starting a run.",
            )
            return
        if not self.pending_files:
            messagebox.showinfo("No files queued", "Add at least one file before extracting.")
            return
        self._open_run_confirmation(self._run_preview())

    def _confirm_start_extraction(self, dialog) -> None:
        dialog.destroy()
        was_idle = not self._worker_is_running()
        self._queue_next_browse_run(was_idle=was_idle)
        if was_idle:
            self._defer_start_next_waiting_job()

    def _run_preview(self) -> RunPreview:
        run_count = min(self.files_per_run, len(self.pending_files))
        return RunPreview(
            files=list(self.pending_files[:run_count]),
            files_per_run=self.files_per_run,
            browse_remaining_count=max(0, len(self.pending_files) - run_count),
            output_settings=self.output_settings,
            auto_run_queued_items=self.auto_run_queued_items,
            auto_run_paused=self.auto_run_paused,
        )

    def _queue_next_browse_run(self, *, was_idle: bool, automatic: bool = False) -> bool:
        if not self.pending_files:
            return False
        run_files, remaining_files = _take_next_run_files(
            self.pending_files,
            self.files_per_run,
        )
        job = AppJob(
            job_id=_available_run_id(
                default_output_dir(),
                run_id(),
                _reserved_run_ids(self.running_jobs, self.completed_jobs),
            ),
            files=run_files,
            output_settings=self.output_settings,
            status="Waiting",
        )
        self.pending_files = remaining_files
        self.browse_page_index = 0
        self.output_settings = self.default_output_settings
        self.running_jobs.append(job)
        action_label = "Auto-queued" if automatic else ("Started" if was_idle else "Queued")
        self.status_text.set(
            f"{action_label} run {job.job_id} with "
            f"{len(run_files)} item"
            f"{'s' if len(run_files) != 1 else ''}. "
            f"{len(self.pending_files)} left in Browse."
        )
        self._save_session("run queued")
        self._mark_tab_dirty("browse", "running", flush=True)
        return True

    def _defer_start_next_waiting_job(self, *, allow_auto_run: bool = True) -> None:
        self.root.after_idle(
            lambda: self._start_next_waiting_job(allow_auto_run=allow_auto_run)
        )

    def _start_next_waiting_job(self, *, allow_auto_run: bool = True) -> None:
        if self._worker_is_running():
            return
        job = _next_waiting_job(self.running_jobs)
        if (
            job is None
            and allow_auto_run
            and self.auto_run_queued_items
            and not self.auto_run_paused
            and self.pending_files
            and not self.browse_loading
        ):
            self._queue_next_browse_run(was_idle=True, automatic=True)
            job = _next_waiting_job(self.running_jobs)
        if job is None:
            return
        job.status = "Preparing"
        cancel_event = multiprocessing.Event()
        self.worker_job_id = job.job_id
        self.worker_cancel_events[job.job_id] = cancel_event
        self.worker_process = multiprocessing.Process(
            target=_run_job_worker,
            args=(_copy_job(job), self.event_queue, cancel_event),
            daemon=True,
        )
        self.worker_process.start()

    def _worker_is_running(self) -> bool:
        return self.worker_process is not None and self.worker_process.is_alive()

    def _toggle_auto_run_pause(self) -> None:
        if not self.auto_run_queued_items:
            return
        self.auto_run_paused = not self.auto_run_paused
        self.status_text.set(
            "Auto-run paused after the current run."
            if self.auto_run_paused
            else "Auto-run resumed."
        )
        self._save_session("auto-run pause toggle")
        self._mark_tab_dirty("browse", flush=True)
        if not self.auto_run_paused and not self._worker_is_running():
            self._defer_start_next_waiting_job()

    def _cancel_running_job(self, job_id: str) -> None:
        job = next((item for item in self.running_jobs if item.job_id == job_id), None)
        if job is None:
            return
        if job.status == "Waiting":
            self.running_jobs = _without_job_by_id(self.running_jobs, job_id)
            self._clear_progress_render_state(job_id)
            self.status_text.set(f"Cancelled run {job_id}.")
            self._mark_tab_dirty("browse", "running", flush=True)
            if not self._worker_is_running():
                self._defer_start_next_waiting_job(allow_auto_run=False)
            return
        cancel_event = self.worker_cancel_events.get(job_id)
        if cancel_event is None:
            return
        cancel_event.set()
        job.status = "Cancelling"
        self.status_text.set(f"Cancelling run {job_id}...")
        self._mark_tab_dirty("running", flush=True)
        self.root.after(
            WORKER_CANCEL_TERMINATE_DELAY_MS,
            lambda cancelled_job_id=job_id: (
                self._terminate_cancelled_worker_if_alive(cancelled_job_id)
            ),
        )

    def _cancel_all_running_jobs(self) -> None:
        if not self.running_jobs:
            return
        job_count = len(self.running_jobs)
        if not messagebox.askyesno(
            "Cancel all runs?",
            f"Cancel {job_count} running or waiting run"
            f"{'s' if job_count != 1 else ''}?",
            parent=self.root,
        ):
            return
        active_jobs = [
            job
            for job in self.running_jobs
            if job.status != "Waiting"
        ]
        removed_waiting_count = len(self.running_jobs) - len(active_jobs)
        self.running_jobs = active_jobs
        for job in active_jobs:
            job.status = "Cancelling"
            cancel_event = self.worker_cancel_events.get(job.job_id)
            if cancel_event is None:
                continue
            cancel_event.set()
            self.root.after(
                WORKER_CANCEL_TERMINATE_DELAY_MS,
                lambda cancelled_job_id=job.job_id: (
                    self._terminate_cancelled_worker_if_alive(cancelled_job_id)
                ),
            )
        if active_jobs:
            self.status_text.set(
                f"Cancelling {len(active_jobs)} active run"
                f"{'s' if len(active_jobs) != 1 else ''}."
            )
        else:
            self.status_text.set(
                f"Cancelled {removed_waiting_count} waiting run"
                f"{'s' if removed_waiting_count != 1 else ''}."
            )
        for job_id in [
            job_id
            for job_id in list(self.running_progress_render_signatures)
            if all(job.job_id != job_id for job in active_jobs)
        ]:
            self._clear_progress_render_state(job_id)
        self._save_session("cancel all runs")
        self._mark_tab_dirty("browse", "running", flush=True)

    def _clear_completed_jobs(self) -> None:
        if not self.completed_jobs:
            return
        job_count = len(self.completed_jobs)
        if not messagebox.askyesno(
            "Clear completed runs?",
            f"Clear {job_count} completed run{'s' if job_count != 1 else ''} "
            "from the app history?\n\nGenerated output folders will not be deleted.",
            parent=self.root,
        ):
            return
        self.completed_jobs.clear()
        self.completed_filter = "all"
        self.completed_row_order = ()
        self.status_text.set("Completed runs cleared.")
        self._save_session("completed clear")
        self._mark_tab_dirty("completed", flush=True)

    def _poll_worker_events(self) -> None:
        now = monotonic()
        refresh_browse = False
        refresh_running = False
        refresh_completed = False
        start_next_waiting_job = False
        allow_auto_run = False
        latest_progress_jobs: dict[str, AppJob] = {}
        while True:
            try:
                event_name, payload = self.event_queue.get_nowait()
            except Empty:
                break
            if event_name == "progress" and isinstance(payload, AppJob):
                cancel_event = self.worker_cancel_events.get(payload.job_id)
                if cancel_event is not None and cancel_event.is_set():
                    payload.status = "Cancelling"
                latest_progress_jobs[payload.job_id] = payload
            elif event_name == "done" and isinstance(payload, AppJob):
                latest_progress_jobs.pop(payload.job_id, None)
                self._clear_worker_state(payload.job_id)
                self._clear_progress_render_state(payload.job_id)
                self.running_jobs = _without_job_by_id(
                    self.running_jobs,
                    payload.job_id,
                )
                self.completed_jobs.insert(0, payload)
                self.completed_jobs = _limited_completed_jobs(
                    self.completed_jobs,
                    MAX_COMPLETED_JOBS,
                )
                self.status_text.set(_job_status_line(payload))
                self._save_session("run complete")
                start_next_waiting_job = True
                allow_auto_run = True
                refresh_browse = True
                refresh_running = True
                refresh_completed = True
            elif event_name == "cancelled" and isinstance(payload, AppJob):
                latest_progress_jobs.pop(payload.job_id, None)
                self._clear_worker_state(payload.job_id)
                self._clear_progress_render_state(payload.job_id)
                self.running_jobs = _without_job_by_id(
                    self.running_jobs,
                    payload.job_id,
                )
                self.status_text.set(_job_status_line(payload))
                self._save_session("run cancelled")
                start_next_waiting_job = True
                refresh_browse = True
                refresh_running = True
            elif event_name == "input_load_done" and isinstance(
                payload,
                AddQueuedInputsResult,
            ):
                self._finish_add_paths(payload, refresh=False)
                refresh_browse = True
            elif event_name == "input_list_preview_done" and isinstance(
                payload,
                InputListPreview,
            ):
                self._finish_input_list_preview(payload)
                refresh_browse = True
        for payload in latest_progress_jobs.values():
            self.running_jobs = _replace_job_by_id(self.running_jobs, payload)
            if self._should_render_progress_update(payload, now):
                refresh_running = True
        if self._should_render_pending_progress(now):
            refresh_running = True
        if not start_next_waiting_job:
            start_next_waiting_job = self._handle_stopped_worker_without_event()
            if start_next_waiting_job:
                refresh_browse = True
                refresh_running = True
                refresh_completed = True
        dirty_tabs = []
        if refresh_browse:
            dirty_tabs.append("browse")
        if refresh_running:
            dirty_tabs.append("running")
        if refresh_completed:
            dirty_tabs.append("completed")
        if dirty_tabs:
            self._mark_tab_dirty(
                *dirty_tabs,
                flush=start_next_waiting_job,
            )
        if start_next_waiting_job:
            self._defer_start_next_waiting_job(allow_auto_run=allow_auto_run)
        self.root.after(150, self._poll_worker_events)

    def _should_render_progress_update(self, job: AppJob, now: float) -> bool:
        signature = _progress_render_signature(job)
        if self.running_progress_render_signatures.get(job.job_id) == signature:
            self.pending_progress_render_job_ids.discard(job.job_id)
            return False
        self.pending_progress_render_job_ids.add(job.job_id)
        last_rendered_at = self.running_progress_render_times.get(job.job_id, 0.0)
        if now - last_rendered_at < PROGRESS_UI_RENDER_INTERVAL_SECONDS:
            return False
        self._mark_progress_rendered(job, now)
        return True

    def _should_render_pending_progress(self, now: float) -> bool:
        should_render = False
        for job in self.running_jobs:
            if job.job_id not in self.pending_progress_render_job_ids:
                continue
            last_rendered_at = self.running_progress_render_times.get(job.job_id, 0.0)
            if now - last_rendered_at < PROGRESS_UI_RENDER_INTERVAL_SECONDS:
                continue
            self._mark_progress_rendered(job, now)
            should_render = True
        return should_render

    def _mark_progress_rendered(self, job: AppJob, now: float) -> None:
        self.running_progress_render_signatures[job.job_id] = (
            _progress_render_signature(job)
        )
        self.running_progress_render_times[job.job_id] = now
        self.pending_progress_render_job_ids.discard(job.job_id)

    def _clear_progress_render_state(self, job_id: str) -> None:
        self.running_progress_render_signatures.pop(job_id, None)
        self.running_progress_render_times.pop(job_id, None)
        self.pending_progress_render_job_ids.discard(job_id)

    def _clear_worker_state(self, job_id: str) -> None:
        self.worker_cancel_events.pop(job_id, None)
        if self.worker_job_id == job_id:
            self.worker_job_id = None
        process = self.worker_process
        if process is not None:
            process.join(timeout=0)
            try:
                process.close()
            except ValueError:
                pass
            self.worker_process = None

    def _finish_input_list_preview(self, preview: InputListPreview) -> None:
        self.browse_loading = False
        self.input_load_thread = None
        if preview.errors:
            self.status_text.set("Input list could not be loaded.")
            messagebox.showwarning(
                "Input list not added",
                "\n".join(preview.errors[:8]),
                parent=self.root,
            )
            return
        if not preview.records:
            self.status_text.set("No input items found.")
            messagebox.showinfo(
                "No input items found",
                f"{preview.path.name} does not contain usable URLs or local HTML paths.",
                parent=self.root,
            )
            return
        self.status_text.set(f"Found {preview.total_count} input items.")
        self._open_input_list_import_dialog(preview)

    def _handle_stopped_worker_without_event(self) -> bool:
        process = self.worker_process
        job_id = self.worker_job_id
        if process is None or process.is_alive() or job_id is None:
            return False
        exitcode = process.exitcode
        job = next((item for item in self.running_jobs if item.job_id == job_id), None)
        self._clear_worker_state(job_id)
        self._clear_progress_render_state(job_id)
        if job is None:
            return True
        if job.cancellation_requested:
            self.running_jobs = _without_job_by_id(self.running_jobs, job_id)
            self.status_text.set(_job_status_line(_copy_job_with_status(job, "Cancelled")))
            self._save_session("worker cancelled")
            return True
        failed_job = _copy_job_with_status(
            job,
            "Failed",
            f"Extraction process exited unexpectedly with code {exitcode}.",
        )
        self.running_jobs = _without_job_by_id(self.running_jobs, job_id)
        self.completed_jobs.insert(0, failed_job)
        self.completed_jobs = _limited_completed_jobs(
            self.completed_jobs,
            MAX_COMPLETED_JOBS,
        )
        self.status_text.set(_job_status_line(failed_job))
        self._save_session("worker failed")
        return True

    def _terminate_cancelled_worker_if_alive(self, job_id: str) -> None:
        process = self.worker_process
        cancel_event = self.worker_cancel_events.get(job_id)
        if (
            process is None
            or self.worker_job_id != job_id
            or cancel_event is None
            or not cancel_event.is_set()
            or not process.is_alive()
        ):
            return
        process.terminate()

    def _active_input_count(self) -> int:
        return _active_input_count(self.pending_files, self.running_jobs)

    def _active_input_identity_keys(self) -> set[str]:
        return _active_input_identity_keys(self.pending_files, self.running_jobs)

    def _remaining_active_input_capacity(self) -> int:
        return max(0, self.app_limits.max_file_limit - self._active_input_count())

    def _show_active_input_limit_message(self) -> None:
        limit = self.app_limits.max_file_limit
        self.status_text.set("Active input limit reached.")
        messagebox.showinfo(
            "Active input limit reached",
            f"The app can hold up to {limit} not-yet-completed input"
            f"{'s' if limit != 1 else ''}. Wait for runs to finish or cancel queued "
            "runs before adding more.",
            parent=self.root,
        )


def _progress_render_signature(job: AppJob) -> tuple[object, ...]:
    return (
        job.status,
        job.completed_records,
        job.total_records,
        len(job.files),
    )


def _copy_job_with_status(job: AppJob, status: str, error: str = "") -> AppJob:
    updated_job = _copy_job(job)
    updated_job.status = status
    updated_job.error = error
    return updated_job
