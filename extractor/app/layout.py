from __future__ import annotations

from tkinter import ttk

from extractor.app.styles import configure_styles
from extractor.app.widgets import (
    _enable_drop_targets,
    _scrollable_frame,
)


class AppLayoutMixin:
    def _configure_style(self) -> None:
        configure_styles(self.root)

    def _build_layout(self) -> None:
        shell = ttk.Frame(self.root, style="Root.TFrame", padding=(18, 14))
        shell.pack(fill="both", expand=True)

        header = ttk.Frame(shell, style="Header.TFrame")
        header.pack(fill="x")
        ttk.Label(
            header,
            text="Extractor Workbench",
            style="HeaderTitle.TLabel",
        ).pack(side="left", anchor="w")
        ttk.Button(
            header,
            text="Reset app data",
            style="Quiet.TButton",
            command=self._reset_app_data,
        ).pack(side="right", anchor="e")

        if self.llm_warning_text.get():
            warning = ttk.Frame(shell, style="WarningBanner.TFrame", padding=(12, 9))
            warning.pack(fill="x", pady=(12, 0))
            ttk.Label(
                warning,
                textvariable=self.llm_warning_text,
                style="WarningBanner.TLabel",
                wraplength=860,
            ).pack(anchor="w")

        self.notebook = ttk.Notebook(shell, style="Tabless.TNotebook")

        self.browse_tab = ttk.Frame(self.notebook, style="Root.TFrame", padding=12)
        self.running_tab = ttk.Frame(self.notebook, style="Root.TFrame", padding=12)
        self.completed_tab = ttk.Frame(self.notebook, style="Root.TFrame", padding=12)
        self.notebook.add(self.browse_tab, text="Browse")
        self.notebook.add(self.running_tab, text="Running")
        self.notebook.add(self.completed_tab, text="Completed")
        self.tab_frames = {
            "browse": self.browse_tab,
            "running": self.running_tab,
            "completed": self.completed_tab,
        }
        self.tab_buttons: dict[str, ttk.Button] = {}

        self.tab_bar = ttk.Frame(shell, style="Segmented.TFrame", padding=2)
        self.tab_bar.pack(fill="x", pady=(16, 0))
        for column, (key, label) in enumerate(
            (("browse", "Browse"), ("running", "Running"), ("completed", "Completed"))
        ):
            self.tab_bar.columnconfigure(column, weight=1, uniform="tabs")
            button = ttk.Button(
                self.tab_bar,
                text=label,
                style="Segment.TButton",
                command=lambda tab_key=key: self._select_tab(tab_key),
            )
            button.grid(
                row=0,
                column=column,
                sticky="ew",
                padx=(0 if column == 0 else 2, 0),
            )
            self.tab_buttons[key] = button
        self.notebook.bind("<<NotebookTabChanged>>", lambda _event: self._sync_tab_bar())
        self.notebook.pack(fill="both", expand=True, pady=(0, 10))

        self._build_browse_tab()
        self._build_running_tab()
        self._build_completed_tab()
        if self.drag_drop_available:
            _enable_drop_targets(
                self._on_drop,
                self.root,
                self.notebook,
                self.browse_tab,
                self.drop_zone,
                self.pending_container,
                getattr(self.pending_container, "_scroll_canvas", None),
            )

        footer = ttk.Frame(shell, style="Root.TFrame")
        footer.pack(fill="x")
        ttk.Label(footer, textvariable=self.status_text, style="Status.TLabel").pack(side="left")

    def _select_tab(self, tab_key: str) -> None:
        frame = self.tab_frames.get(tab_key)
        if frame is None:
            return
        self.notebook.select(frame)
        self._sync_tab_bar()

    def _sync_tab_bar(self) -> None:
        selected = self.notebook.select()
        for key, button in getattr(self, "tab_buttons", {}).items():
            style = (
                "SegmentSelected.TButton"
                if str(self.tab_frames.get(key)) == selected
                else "Segment.TButton"
            )
            button.configure(style=style)
        self._refresh_selected_dirty_tab()

    def _build_browse_tab(self) -> None:
        toolbar = ttk.Frame(self.browse_tab, style="Toolbar.TFrame", padding=10)
        toolbar.pack(fill="x", pady=(0, 12))
        action_row = ttk.Frame(toolbar, style="ToolbarInner.TFrame")
        action_row.pack(fill="x")
        self.add_files_button = ttk.Button(
            action_row,
            text="+ Add files",
            style="Secondary.TButton",
            command=self._browse_files,
        )
        self.add_files_button.pack(side="left")
        self.add_url_button = ttk.Button(
            action_row,
            text="+ Add URL",
            style="Secondary.TButton",
            command=self._open_url_dialog,
        )
        self.add_url_button.pack(side="left", padx=(8, 0))
        self.clear_button = ttk.Button(
            action_row,
            text="x Clear",
            style="Quiet.TButton",
            command=self._clear_pending_files,
        )
        self.clear_button.pack(
            side="left",
            padx=(8, 0),
        )
        self.output_settings_button = ttk.Button(
            action_row,
            text="[ ] Outputs",
            style="Quiet.TButton",
            command=self._open_output_settings,
        )
        self.output_settings_button.pack(side="left", padx=(8, 0))
        self.extract_button = ttk.Button(
            action_row,
            text="Run queue",
            style="Primary.TButton",
            command=self._start_extraction,
        )
        self.extract_button.pack(side="right")
        self.run_settings_button = ttk.Button(
            action_row,
            text="Run settings",
            style="Quiet.TButton",
            command=self._open_run_settings,
        )
        self.run_settings_button.pack(side="right", padx=(0, 8))
        self.auto_run_pause_button = ttk.Button(
            action_row,
            text="Pause auto-run",
            style="Quiet.TButton",
            command=self._toggle_auto_run_pause,
        )
        ttk.Label(
            toolbar,
            textvariable=self.active_backlog_text,
            style="ToolbarMeta.TLabel",
        ).pack(anchor="w", pady=(8, 0))

        self.drop_zone = ttk.Frame(self.browse_tab, style="Panel.TFrame", padding=20)
        self.drop_zone.pack(fill="x", pady=(14, 12))
        ttk.Label(
            self.drop_zone,
            textvariable=self.drop_hint,
            style="EmptyTitle.TLabel",
        ).pack(anchor="center")
        ttk.Label(
            self.drop_zone,
            text=f"Keep up to {self.app_limits.max_file_limit} active inputs.",
            style="Muted.TLabel",
        ).pack(anchor="center", pady=(4, 0))

        self.pending_container = ttk.Frame(self.browse_tab, style="Root.TFrame")
        self.pending_container.pack(fill="both", expand=True)

    def _build_running_tab(self) -> None:
        self.running_container = _scrollable_frame(self.running_tab)

    def _build_completed_tab(self) -> None:
        self.completed_container = ttk.Frame(self.completed_tab, style="Root.TFrame")
        self.completed_container.pack(fill="both", expand=True)
