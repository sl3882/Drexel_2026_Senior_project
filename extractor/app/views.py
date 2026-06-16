from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from extractor.app.constants import BROWSE_PAGE_SIZE, ERROR, SUCCESS
from extractor.app.jobs import (
    _job_outcome_label,
    _running_job_pill_style,
    _running_job_state_label,
    _running_job_status_line,
)
from extractor.app.models import AppJob, QueuedFile
from extractor.app.rows import (
    RunningRowWidgets,
)
from extractor.app.widgets import (
    _clear_children,
    _empty_state,
    _list_card,
    _loading_state,
    _open_path,
)

DIRTY_TAB_RENDER_DELAY_MS = 120
TAB_KEYS = ("browse", "running", "completed")
COMPLETED_FILTERS = (
    ("all", "All"),
    ("success", "Successful"),
    ("review", "Manual review"),
    ("failed", "Failed"),
)


def _set_string_var(variable: tk.StringVar, value: str) -> None:
    if variable.get() != value:
        variable.set(value)


def _completed_tree_values(index: int, job: AppJob) -> tuple[str, str, str, str, str]:
    result = _completed_result_text(job)
    output = "[Open]" if job.output_dir else ""
    return (str(index), job.job_id, result, _completed_duration_text(job), output)


def _completed_result_text(job: AppJob) -> str:
    if job.status == "Failed" and job.error:
        return job.error
    return (
        f"{job.successful_count} success, "
        f"{job.manual_review_count} review"
    )


def _completed_duration_text(job: AppJob) -> str:
    if job.finished_at is None:
        return ""
    duration = job.finished_at - job.created_at
    total_seconds = max(0, int(round(duration.total_seconds())))
    if total_seconds < 60:
        return f"{total_seconds}s"
    minutes, seconds = divmod(total_seconds, 60)
    if minutes < 60:
        return f"{minutes}m {seconds:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"


def _completed_tree_tag(job: AppJob) -> str:
    if job.status == "Failed":
        return "failed"
    if job.manual_review_count:
        return "review"
    return "success"


def _completed_filter_key(job: AppJob) -> str:
    if job.status == "Failed":
        return "failed"
    if job.manual_review_count:
        return "review"
    return "success"


def _filtered_completed_jobs(jobs: list[AppJob], filter_key: str) -> list[AppJob]:
    if filter_key == "all":
        return list(jobs)
    return [job for job in jobs if _completed_filter_key(job) == filter_key]


def _browse_tree_values(index: int, queued: QueuedFile) -> tuple[str, str, str, str, str]:
    source_label = "" if queued.source_label == "Direct input" else queued.source_label
    return (
        str(index),
        queued.display_name,
        queued.kind,
        source_label,
        "[Remove]",
    )


def _active_backlog_status_text(
    *,
    active_count: int,
    max_file_limit: int,
    browse_count: int,
    running_count: int,
    auto_run_state: str,
) -> str:
    return (
        f"Active inputs: {active_count} / {max_file_limit}    "
        f"Browse: {browse_count} | Running: {running_count}    "
        f"Auto-run: {auto_run_state}"
    )


def _auto_run_state_label(enabled: bool, paused: bool) -> str:
    if not enabled:
        return "Off"
    if paused:
        return "Paused"
    return "On"


def _page_count(item_count: int, page_size: int = BROWSE_PAGE_SIZE) -> int:
    if item_count <= 0:
        return 1
    return ((item_count - 1) // page_size) + 1


def _clamped_page_index(
    page_index: int,
    item_count: int,
    page_size: int = BROWSE_PAGE_SIZE,
) -> int:
    return max(0, min(page_index, _page_count(item_count, page_size) - 1))


def _page_bounds(
    page_index: int,
    item_count: int,
    page_size: int = BROWSE_PAGE_SIZE,
) -> tuple[int, int]:
    if item_count <= 0:
        return (0, 0)
    start = page_index * page_size
    end = min(start + page_size, item_count)
    return (start, end)


class AppViewMixin:
    def _mark_tab_dirty(self, *tab_keys: str, flush: bool = False) -> None:
        self.dirty_tabs.update(tab_keys)
        if flush:
            self._cancel_dirty_tab_flush()
            self._flush_dirty_tabs()
            return
        if self.dirty_tab_after_id is None:
            self.dirty_tab_after_id = self.root.after(
                DIRTY_TAB_RENDER_DELAY_MS,
                self._flush_dirty_tabs,
            )

    def _cancel_dirty_tab_flush(self) -> None:
        if self.dirty_tab_after_id is None:
            return
        try:
            self.root.after_cancel(self.dirty_tab_after_id)
        except tk.TclError:
            pass
        self.dirty_tab_after_id = None

    def _flush_dirty_tabs(self) -> None:
        self.dirty_tab_after_id = None
        selected_tab_key = self._selected_tab_key()
        if selected_tab_key is None:
            dirty_tabs = tuple(self.dirty_tabs)
        elif selected_tab_key in self.dirty_tabs:
            dirty_tabs = (selected_tab_key,)
        else:
            return
        for tab_key in dirty_tabs:
            self.dirty_tabs.discard(tab_key)
            self._refresh_tab(tab_key)

    def _refresh_selected_dirty_tab(self) -> None:
        selected_tab_key = self._selected_tab_key()
        if selected_tab_key is None or selected_tab_key not in self.dirty_tabs:
            return
        self.dirty_tabs.discard(selected_tab_key)
        self._refresh_tab(selected_tab_key)

    def _selected_tab_key(self) -> str | None:
        selected = self.notebook.select()
        for key, frame in self.tab_frames.items():
            if str(frame) == selected:
                return key
        return None

    def _refresh_tab(self, tab_key: str) -> None:
        if tab_key == "browse":
            self._refresh_browse()
        elif tab_key == "running":
            self._refresh_running()
        elif tab_key == "completed":
            self._refresh_completed()

    def _refresh_all(self) -> None:
        selected_tab_key = self._selected_tab_key() or "browse"
        self._refresh_tab(selected_tab_key)
        self.dirty_tabs.update(key for key in TAB_KEYS if key != selected_tab_key)

    def _refresh_browse(self) -> None:
        self._sync_active_backlog_status()
        run_count = min(
            self.files_per_run,
            len(self.pending_files),
        )
        self.extract_button.configure(text=f"Run {run_count or 'queue'}")
        self.extract_button.configure(
            state=("normal" if self.pending_files and not self.browse_loading else "disabled")
        )
        self.add_files_button.configure(state=("disabled" if self.browse_loading else "normal"))
        self.add_url_button.configure(state=("disabled" if self.browse_loading else "normal"))
        self.clear_button.configure(state=("disabled" if self.browse_loading else "normal"))
        self.output_settings_button.configure(
            state=("disabled" if self.browse_loading else "normal")
        )
        self.run_settings_button.configure(
            state=("disabled" if self.browse_loading else "normal")
        )
        self._sync_auto_run_pause_button()
        if self.browse_loading:
            self._show_browse_state(
                "loading",
                "Loading input files",
                "Parsing HTML files and expanding CSV/XLSX inputs.",
            )
            return
        if not self.pending_files:
            self._show_browse_state("empty", "No files queued", "")
            return
        self._ensure_browse_items_mode()
        tree = self.browse_tree
        if tree is None:
            return
        self.browse_page_index = _clamped_page_index(
            self.browse_page_index,
            len(self.pending_files),
        )
        page_start, page_end = _page_bounds(
            self.browse_page_index,
            len(self.pending_files),
        )
        visible_pending_files = self.pending_files[page_start:page_end]
        current_keys: list[str] = []
        existing_keys = set(tree.get_children(""))
        for index, queued in enumerate(visible_pending_files, start=page_start + 1):
            key = queued.identity_key
            values = _browse_tree_values(index, queued)
            if key in existing_keys:
                if tuple(tree.item(key, "values")) != values:
                    tree.item(key, values=values)
            else:
                tree.insert("", "end", iid=key, values=values)
            current_keys.append(key)
        active_keys = set(current_keys)
        for stale_key in existing_keys - active_keys:
            tree.delete(stale_key)
        current_order = tuple(current_keys)
        if current_order != self.pending_row_order:
            for index, key in enumerate(current_order):
                tree.move(key, "", index)
            self.pending_row_order = current_order
        self._sync_browse_pagination()

    def _sync_active_backlog_status(self) -> None:
        _set_string_var(
            self.active_backlog_text,
            _active_backlog_status_text(
                active_count=self._active_input_count(),
                max_file_limit=self.app_limits.max_file_limit,
                browse_count=len(self.pending_files),
                running_count=sum(len(job.files) for job in self.running_jobs),
                auto_run_state=_auto_run_state_label(
                    self.auto_run_queued_items,
                    self.auto_run_paused,
                ),
            ),
        )

    def _sync_auto_run_pause_button(self) -> None:
        if not self.auto_run_queued_items:
            self.auto_run_pause_button.pack_forget()
            return
        if not self.auto_run_pause_button.winfo_ismapped():
            self.auto_run_pause_button.pack(side="right", padx=(0, 8))
        if self.auto_run_paused:
            self.auto_run_pause_button.configure(text="Resume auto-run", state="normal")
            return
        self.auto_run_pause_button.configure(text="Pause auto-run", state="normal")

    def _show_browse_state(self, mode: str, title: str, detail: str) -> None:
        if self.browse_render_mode == mode:
            return
        self._destroy_pending_rows()
        _clear_children(self.pending_container)
        if mode == "loading":
            _loading_state(self.pending_container, title, detail)
        else:
            _empty_state(self.pending_container, title, detail)
        self.browse_render_mode = mode

    def _ensure_browse_items_mode(self) -> None:
        if self.browse_render_mode == "items" and self.browse_tree is not None:
            return
        _clear_children(self.pending_container)
        self.browse_tree = None
        self.browse_previous_button = None
        self.browse_next_button = None
        self.pending_row_order = ()
        panel = ttk.Frame(self.pending_container, style="Panel.TFrame", padding=10)
        panel.pack(fill="both", expand=True)

        toolbar = ttk.Frame(panel, style="Panel.TFrame")
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Label(
            toolbar,
            text="Queued Items",
            style="CardTitle.TLabel",
        ).pack(side="left")
        self.browse_next_button = ttk.Button(
            toolbar,
            text="Next",
            style="Quiet.TButton",
            command=self._next_browse_page,
        )
        self.browse_next_button.pack(side="right", padx=(6, 0))
        ttk.Label(
            toolbar,
            textvariable=self.browse_page_label,
            style="Page.TLabel",
        ).pack(side="right", padx=(8, 2))
        self.browse_previous_button = ttk.Button(
            toolbar,
            text="Prev",
            style="Quiet.TButton",
            command=self._previous_browse_page,
        )
        self.browse_previous_button.pack(side="right", padx=(0, 2))

        table_frame = ttk.Frame(panel, style="Panel.TFrame")
        table_frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(
            table_frame,
            columns=("index", "name", "type", "from", "action"),
            show="headings",
            selectmode="browse",
            style="List.Treeview",
        )
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.heading("index", text="#")
        tree.heading("name", text="Name")
        tree.heading("type", text="Type")
        tree.heading("from", text="From")
        tree.heading("action", text="")
        tree.column("index", width=44, minwidth=44, anchor="center", stretch=False)
        tree.column("name", width=320, minwidth=180, anchor="w", stretch=True)
        tree.column("type", width=80, minwidth=70, anchor="center", stretch=False)
        tree.column("from", width=300, minwidth=160, anchor="w", stretch=True)
        tree.column("action", width=90, minwidth=90, anchor="center", stretch=False)
        tree.bind("<ButtonRelease-1>", self._handle_browse_tree_click)
        tree.bind("<Motion>", self._sync_browse_tree_cursor)
        tree.bind("<Leave>", lambda _event: tree.configure(cursor=""))
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.browse_tree = tree
        self.browse_render_mode = "items"
        self._sync_browse_pagination()

    def _handle_browse_tree_click(self, event: tk.Event) -> None:
        tree = self.browse_tree
        if tree is None:
            return
        if tree.identify_region(event.x, event.y) != "cell":
            return
        if tree.identify_column(event.x) != "#5":
            return
        item_id = tree.identify_row(event.y)
        if item_id:
            self._remove_pending_file(item_id)

    def _sync_browse_tree_cursor(self, event: tk.Event) -> None:
        tree = self.browse_tree
        if tree is None:
            return
        is_action_cell = (
            tree.identify_region(event.x, event.y) == "cell"
            and tree.identify_column(event.x) == "#5"
            and bool(tree.identify_row(event.y))
        )
        tree.configure(cursor=("hand2" if is_action_cell else ""))

    def _previous_browse_page(self) -> None:
        if self.browse_page_index <= 0:
            return
        self.browse_page_index -= 1
        self._mark_tab_dirty("browse", flush=True)

    def _next_browse_page(self) -> None:
        last_page_index = _page_count(len(self.pending_files)) - 1
        if self.browse_page_index >= last_page_index:
            return
        self.browse_page_index += 1
        self._mark_tab_dirty("browse", flush=True)

    def _sync_browse_pagination(self) -> None:
        previous_button = self.browse_previous_button
        next_button = self.browse_next_button
        item_count = len(self.pending_files)
        self.browse_page_index = _clamped_page_index(
            self.browse_page_index,
            item_count,
        )
        if item_count:
            page_label = f"{self.browse_page_index + 1}/{_page_count(item_count)}"
        else:
            page_label = ""
        _set_string_var(self.browse_page_label, page_label)
        if previous_button is not None:
            previous_button.configure(
                state=("normal" if self.browse_page_index > 0 else "disabled")
            )
        if next_button is not None:
            next_button.configure(
                state=(
                    "normal"
                    if self.browse_page_index < _page_count(item_count) - 1
                    else "disabled"
                )
            )

    def _destroy_pending_rows(self) -> None:
        self.browse_tree = None
        self.browse_previous_button = None
        self.browse_next_button = None
        self.pending_row_order = ()

    def _refresh_running(self) -> None:
        if not self.running_jobs:
            self._show_running_state("empty", "Nothing running", "")
            return
        self._ensure_running_items_mode()
        if self.running_cancel_all_button is not None:
            self.running_cancel_all_button.configure(state="normal")
        current_keys: list[str] = []
        for index, job in enumerate(self.running_jobs, start=1):
            row = self.running_rows.get(job.job_id)
            if row is None:
                row = self._create_running_row(job)
                self.running_rows[job.job_id] = row
            self._update_running_row(row, job, index)
            current_keys.append(job.job_id)
        active_keys = set(current_keys)
        for stale_key in set(self.running_rows) - active_keys:
            row = self.running_rows.pop(stale_key)
            if row.progress_indeterminate:
                row.progress.stop()
            row.frame.destroy()
        current_order = tuple(current_keys)
        if current_order != self.running_row_order:
            for key in current_order:
                row = self.running_rows[key]
                row.frame.pack_forget()
                row.frame.pack(fill="x", pady=(0, 10))
            self.running_row_order = current_order

    def _show_running_state(self, mode: str, title: str, detail: str) -> None:
        if self.running_render_mode == mode:
            return
        self._destroy_running_rows()
        _clear_children(self.running_container)
        _empty_state(self.running_container, title, detail)
        self.running_render_mode = mode

    def _ensure_running_items_mode(self) -> None:
        if self.running_render_mode == "items":
            return
        _clear_children(self.running_container)
        self.running_rows.clear()
        self.running_row_order = ()
        toolbar = ttk.Frame(self.running_container, style="Panel.TFrame")
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Label(
            toolbar,
            text="Running Runs",
            style="CardTitle.TLabel",
        ).pack(side="left")
        self.running_cancel_all_button = ttk.Button(
            toolbar,
            text="Cancel all",
            style="Cancel.TButton",
            command=self._cancel_all_running_jobs,
        )
        self.running_cancel_all_button.pack(side="right")
        self.running_render_mode = "items"

    def _create_running_row(self, job: AppJob) -> RunningRowWidgets:
        title = tk.StringVar(value=f"Run {job.job_id}")
        state = tk.StringVar(value=_running_job_state_label(job))
        status = tk.StringVar(value=_running_job_status_line(job))
        card = _list_card(self.running_container)
        header = ttk.Frame(card, style="ListHeader.TFrame")
        header.pack(fill="x")
        ttk.Label(
            header,
            textvariable=title,
            style="ListName.TLabel",
        ).pack(side="left")
        state_label = ttk.Label(
            header,
            textvariable=state,
            style=_running_job_pill_style(job),
            padding=(8, 2),
        )
        state_label.pack(side="left", padx=(10, 0))
        cancel_button = ttk.Button(
            header,
            text="Cancel",
            style="Cancel.TButton",
            command=lambda job_id=job.job_id: self._cancel_running_job(job_id),
        )
        cancel_button.pack(side="right")
        ttk.Label(
            card,
            textvariable=status,
            style="Path.TLabel",
        ).pack(anchor="w", pady=(7, 8))
        progress = ttk.Progressbar(card)
        return RunningRowWidgets(
            frame=card,
            title=title,
            state=state,
            status=status,
            state_label=state_label,
            cancel_button=cancel_button,
            progress=progress,
        )

    def _update_running_row(
        self,
        row: RunningRowWidgets,
        job: AppJob,
        index: int,
    ) -> None:
        _set_string_var(row.title, f"{index}. Run {job.job_id}")
        _set_string_var(row.state, _running_job_state_label(job))
        _set_string_var(row.status, _running_job_status_line(job))
        row.state_label.configure(style=_running_job_pill_style(job))
        row.cancel_button.configure(
            text=("Cancelling" if job.cancellation_requested else "Cancel"),
            state=("disabled" if job.cancellation_requested else "normal"),
        )
        if job.status == "Waiting":
            if row.progress_indeterminate:
                row.progress.stop()
                row.progress_indeterminate = False
            if row.progress_visible:
                row.progress.pack_forget()
                row.progress_visible = False
            return
        row.progress.configure(
            maximum=max(job.total_records, 1),
            value=job.completed_records,
            mode=("determinate" if job.total_records else "indeterminate"),
        )
        if job.total_records and row.progress_indeterminate:
            row.progress.stop()
            row.progress_indeterminate = False
        elif not job.total_records and not row.progress_indeterminate:
            row.progress.start(12)
            row.progress_indeterminate = True
        if not row.progress_visible:
            row.progress.pack(fill="x")
            row.progress_visible = True

    def _destroy_running_rows(self) -> None:
        for row in self.running_rows.values():
            if row.progress_indeterminate:
                row.progress.stop()
            row.frame.destroy()
        self.running_rows.clear()
        self.running_row_order = ()
        self.running_cancel_all_button = None

    def _refresh_completed(self) -> None:
        if not self.completed_jobs:
            self._show_completed_state("empty", "No completed runs", "")
            return
        self._ensure_completed_items_mode()
        self._sync_completed_filter_buttons()
        tree = self.completed_tree
        if tree is None:
            return
        current_keys: list[str] = []
        existing_keys = set(tree.get_children(""))
        for index, job in enumerate(
            _filtered_completed_jobs(self.completed_jobs, self.completed_filter),
            start=1,
        ):
            values = _completed_tree_values(index, job)
            tags = (_completed_tree_tag(job),)
            if job.job_id in existing_keys:
                if tuple(tree.item(job.job_id, "values")) != values:
                    tree.item(job.job_id, values=values, tags=tags)
            else:
                tree.insert("", "end", iid=job.job_id, values=values, tags=tags)
            current_keys.append(job.job_id)
        active_keys = set(current_keys)
        for stale_key in existing_keys - active_keys:
            tree.delete(stale_key)
        current_order = tuple(current_keys)
        if current_order != self.completed_row_order:
            for index, key in enumerate(current_order):
                tree.move(key, "", index)
            self.completed_row_order = current_order

    def _show_completed_state(self, mode: str, title: str, detail: str) -> None:
        if self.completed_render_mode == mode:
            return
        self._destroy_completed_rows()
        _clear_children(self.completed_container)
        _empty_state(self.completed_container, title, detail)
        self.completed_render_mode = mode

    def _ensure_completed_items_mode(self) -> None:
        if self.completed_render_mode == "items" and self.completed_tree is not None:
            return
        _clear_children(self.completed_container)
        self.completed_tree = None
        self.completed_row_order = ()
        panel = ttk.Frame(self.completed_container, style="Panel.TFrame", padding=10)
        panel.pack(fill="both", expand=True)

        toolbar = ttk.Frame(panel, style="Panel.TFrame")
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Label(
            toolbar,
            text="Completed Runs",
            style="CardTitle.TLabel",
        ).pack(side="left")
        filter_bar = ttk.Frame(toolbar, style="Panel.TFrame")
        filter_bar.pack(side="right")
        self.completed_clear_button = ttk.Button(
            filter_bar,
            text="Clear",
            style="Cancel.TButton",
            command=self._clear_completed_jobs,
        )
        self.completed_clear_button.pack(side="left", padx=(0, 10))
        self.completed_filter_buttons = {}
        for filter_key, label in COMPLETED_FILTERS:
            button = ttk.Button(
                filter_bar,
                text=label,
                style="Quiet.TButton",
                command=lambda key=filter_key: self._set_completed_filter(key),
            )
            button.pack(side="left", padx=(6, 0))
            self.completed_filter_buttons[filter_key] = button

        table_frame = ttk.Frame(panel, style="Panel.TFrame")
        table_frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(
            table_frame,
            columns=("index", "run", "result", "time", "output"),
            show="headings",
            selectmode="browse",
            style="List.Treeview",
        )
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.heading("index", text="#", anchor="center")
        tree.heading("run", text="Run", anchor="w")
        tree.heading("result", text="Result", anchor="w")
        tree.heading("time", text="Time", anchor="center")
        tree.heading("output", text="Output", anchor="center")
        tree.column("index", width=44, minwidth=44, anchor="center", stretch=False)
        tree.column("run", width=260, minwidth=190, anchor="w", stretch=True)
        tree.column("result", width=190, minwidth=160, anchor="w", stretch=False)
        tree.column("time", width=95, minwidth=80, anchor="center", stretch=False)
        tree.column("output", width=90, minwidth=80, anchor="center", stretch=False)
        tree.tag_configure("success", foreground=SUCCESS)
        tree.tag_configure("review", foreground=ERROR)
        tree.tag_configure("failed", foreground=ERROR)
        tree.bind("<ButtonRelease-1>", self._handle_completed_tree_click)
        tree.bind("<Motion>", self._sync_completed_tree_cursor)
        tree.bind("<Leave>", lambda _event: tree.configure(cursor=""))
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.completed_tree = tree
        self.completed_render_mode = "items"
        self._sync_completed_filter_buttons()

    def _set_completed_filter(self, filter_key: str) -> None:
        if filter_key not in {key for key, _label in COMPLETED_FILTERS}:
            return
        if self.completed_filter == filter_key:
            return
        self.completed_filter = filter_key
        self.completed_row_order = ()
        self._mark_tab_dirty("completed", flush=True)

    def _sync_completed_filter_buttons(self) -> None:
        for filter_key, button in self.completed_filter_buttons.items():
            button.configure(
                style=(
                    "FilterSelected.TButton"
                    if filter_key == self.completed_filter
                    else "Quiet.TButton"
                )
            )

    def _completed_job_by_id(self, job_id: str) -> AppJob | None:
        return next(
            (job for job in self.completed_jobs if job.job_id == job_id),
            None,
        )

    def _handle_completed_tree_click(self, event: tk.Event) -> None:
        tree = self.completed_tree
        if tree is None:
            return
        if tree.identify_region(event.x, event.y) != "cell":
            return
        if tree.identify_column(event.x) != "#5":
            return
        item_id = tree.identify_row(event.y)
        if not item_id:
            return
        job = self._completed_job_by_id(item_id)
        if job is not None and job.output_dir is not None:
            _open_path(job.output_dir)

    def _sync_completed_tree_cursor(self, event: tk.Event) -> None:
        tree = self.completed_tree
        if tree is None:
            return
        is_action_cell = (
            tree.identify_region(event.x, event.y) == "cell"
            and tree.identify_column(event.x) == "#5"
            and bool(tree.identify_row(event.y))
        )
        tree.configure(cursor=("hand2" if is_action_cell else ""))

    def _destroy_completed_rows(self) -> None:
        self.completed_tree = None
        self.completed_row_order = ()
        self.completed_clear_button = None
        self.completed_filter_buttons = {}
