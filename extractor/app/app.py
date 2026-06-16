from __future__ import annotations

import atexit
import multiprocessing
import threading
import tkinter as tk
import traceback
from tkinter import ttk

from extractor.app.config import (
    _app_limits_from_runtime_config,
    _output_settings_from_runtime_config,
)
from extractor.app.actions import AppActionsMixin
from extractor.app.constants import UI_REFRESH_INTERVAL_MS
from extractor.app.dialogs import AppOutputSettingsMixin
from extractor.app.layout import AppLayoutMixin
from extractor.app.models import AppJob, QueuedFile
from extractor.app.rows import (
    RunningRowWidgets,
)
from extractor.app.session import (
    completed_jobs_from_session,
    configure_app_logging,
    load_app_session,
    output_settings_from_session,
    queued_files_from_session,
    save_app_session,
    settings_from_session,
)
from extractor.app.views import AppViewMixin
from extractor.app.widgets import _create_root
from extractor.runtime.config import load_runtime_config

APP_SESSION_AUTOSAVE_INTERVAL_MS = 5000


def launch_app(runtime_config=None) -> None:
    multiprocessing.freeze_support()
    logger = configure_app_logging()
    app = None
    try:
        app = ExtractorApp(runtime_config=runtime_config)
        app.run()
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received; shutting down app.")
        if app is not None:
            app._shutdown_app("keyboard interrupt")
    except Exception:
        logger.exception("App crashed during startup or main loop.")
        if app is not None:
            app._save_session("crash")
        raise


class ExtractorApp(
    AppLayoutMixin,
    AppOutputSettingsMixin,
    AppActionsMixin,
    AppViewMixin,
):
    def __init__(self, runtime_config=None) -> None:
        self.logger = configure_app_logging()
        self._closed = False
        self._session_autosave_after_id: str | None = None
        self.root, self.drag_drop_available = _create_root()
        self.root.report_callback_exception = self._report_callback_exception
        self.root.title("Extractor Workbench")
        self.root.geometry("980x720")
        self.root.minsize(820, 600)

        self.pending_files: list[QueuedFile] = []
        self.running_jobs: list[AppJob] = []
        self.completed_jobs: list[AppJob] = []
        self.browse_loading = False
        self.event_queue = multiprocessing.Queue()
        self.worker_process: multiprocessing.Process | None = None
        self.worker_job_id: str | None = None
        self.worker_cancel_events = {}
        self.input_load_thread: threading.Thread | None = None
        self.running_rows: dict[str, RunningRowWidgets] = {}
        self.pending_row_order: tuple[str, ...] = ()
        self.running_row_order: tuple[str, ...] = ()
        self.completed_row_order: tuple[str, ...] = ()
        self.running_cancel_all_button: ttk.Button | None = None
        self.browse_page_index = 0
        self.browse_tree: ttk.Treeview | None = None
        self.browse_page_label = tk.StringVar(value="")
        self.browse_previous_button: ttk.Button | None = None
        self.browse_next_button: ttk.Button | None = None
        self.completed_tree: ttk.Treeview | None = None
        self.completed_clear_button: ttk.Button | None = None
        self.completed_filter = "all"
        self.completed_filter_buttons: dict[str, ttk.Button] = {}
        self.browse_render_mode = ""
        self.running_render_mode = ""
        self.completed_render_mode = ""
        self.dirty_tabs: set[str] = set()
        self.dirty_tab_after_id: str | None = None
        self.running_progress_render_signatures: dict[str, tuple[object, ...]] = {}
        self.running_progress_render_times: dict[str, float] = {}
        self.pending_progress_render_job_ids: set[str] = set()
        self.runtime_config = runtime_config or load_runtime_config()
        self.llm_warning_text = tk.StringVar(
            value=_llm_warning_text(self.runtime_config)
        )
        self.default_output_settings = _output_settings_from_runtime_config(
            self.runtime_config
        )
        self.output_settings = self.default_output_settings
        self.app_limits = _app_limits_from_runtime_config(self.runtime_config)
        self.files_per_run = self.app_limits.files_per_run
        self.auto_run_queued_items = self.app_limits.auto_run_queued_items
        self.auto_run_paused = False
        self.status_text = tk.StringVar(value="Ready")
        self.active_backlog_text = tk.StringVar(value="")
        self.drop_hint = tk.StringVar(
            value=(
                "Drop HTML, CSV, or XLSX files here"
                if self.drag_drop_available
                else "Browse for HTML, CSV, or XLSX files"
            )
        )
        self._restore_session()

        self._configure_style()
        self._build_layout()
        self._refresh_all()
        self._sync_tab_bar()
        self.root.protocol("WM_DELETE_WINDOW", self._close_app)
        self.root.after(UI_REFRESH_INTERVAL_MS, self._poll_worker_events)
        self._schedule_session_autosave()
        atexit.register(self._save_session_at_exit)
        self.logger.info("App started.")

    def run(self) -> None:
        self.root.mainloop()

    def _close_app(self) -> None:
        self._shutdown_app("window close")

    def _shutdown_app(self, reason: str) -> None:
        if self._closed:
            return
        self._closed = True
        self.logger.info("App shutdown requested: %s.", reason)
        self._save_session(reason)
        if self._session_autosave_after_id is not None:
            try:
                self.root.after_cancel(self._session_autosave_after_id)
            except tk.TclError:
                pass
            self._session_autosave_after_id = None
        for cancel_event in self.worker_cancel_events.values():
            cancel_event.set()
        process = self.worker_process
        if process is not None:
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
        self.worker_cancel_events.clear()
        self.worker_job_id = None
        try:
            self.event_queue.close()
            self.event_queue.join_thread()
        except (OSError, ValueError):
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass
        self.logger.info("App shutdown complete: %s.", reason)

    def _restore_session(self) -> None:
        try:
            payload = load_app_session()
        except Exception:
            self.logger.exception("Could not load saved app session.")
            return
        if not payload:
            return
        self.pending_files = queued_files_from_session(payload)[: self.app_limits.max_file_limit]
        self.completed_jobs = completed_jobs_from_session(payload)
        settings = settings_from_session(payload)
        self.files_per_run = _restored_int(
            settings.get("files_per_run"),
            default=self.files_per_run,
            minimum=1,
            maximum=self.app_limits.max_files_per_run,
        )
        if "auto_run_queued_items" in settings:
            self.auto_run_queued_items = bool(settings.get("auto_run_queued_items"))
        self.auto_run_paused = (
            bool(settings.get("auto_run_paused")) if self.auto_run_queued_items else False
        )
        self.output_settings = output_settings_from_session(
            payload,
            self.output_settings,
        )
        if self.pending_files or self.completed_jobs:
            self.status_text.set(
                f"Restored {len(self.pending_files)} queued item"
                f"{'s' if len(self.pending_files) != 1 else ''}."
            )
        self.logger.info(
            "Restored app session: pending=%s completed=%s.",
            len(self.pending_files),
            len(self.completed_jobs),
        )

    def _schedule_session_autosave(self) -> None:
        if self._closed:
            return
        self._session_autosave_after_id = self.root.after(
            APP_SESSION_AUTOSAVE_INTERVAL_MS,
            self._autosave_session,
        )

    def _autosave_session(self) -> None:
        self._session_autosave_after_id = None
        self._save_session("autosave")
        self._schedule_session_autosave()

    def _save_session(self, reason: str) -> None:
        try:
            path = save_app_session(
                pending_files=self.pending_files,
                running_jobs=self.running_jobs,
                completed_jobs=self.completed_jobs,
                output_settings=self.output_settings,
                files_per_run=self.files_per_run,
                auto_run_queued_items=self.auto_run_queued_items,
                auto_run_paused=self.auto_run_paused,
            )
        except Exception:
            self.logger.exception("Could not save app session during %s.", reason)
            return
        log = self.logger.debug if reason == "autosave" else self.logger.info
        log(
            "Saved app session during %s: %s pending=%s running_jobs=%s completed=%s.",
            reason,
            path,
            len(self.pending_files),
            len(self.running_jobs),
            len(self.completed_jobs),
        )

    def _save_session_at_exit(self) -> None:
        if self._closed:
            return
        self._save_session("process exit")

    def _report_callback_exception(self, exc_type, exc_value, exc_traceback) -> None:
        message = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        self.logger.error("Unhandled Tk callback exception:\n%s", message)
        self._save_session("callback exception")
        self.status_text.set("Unexpected app error. Session was saved.")


def _restored_int(
    value: object,
    *,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(parsed, maximum))


def _llm_warning_text(runtime_config) -> str:
    llm_config = getattr(runtime_config, "typed_llm_config", None)
    if llm_config is not None:
        return ""
    return (
        "LLM is disabled. LLM-backed checks will be skipped and affected files may "
        "require manual review."
    )
