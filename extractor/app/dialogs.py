from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from extractor.app.constants import DATA_OUTPUT_TYPES, OUTPUT_LABELS
from extractor.app.models import InputListPreview, OutputSettings, RunPreview
from extractor.app.queueing import _queued_inputs_from_records
from extractor.lib.input_records import InputRecord


class AppOutputSettingsMixin:
    def _open_run_confirmation(self, preview: RunPreview) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Confirm Run")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, style="Panel.TFrame", padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Confirm Run", style="CardTitle.TLabel").pack(anchor="w")

        summary = ttk.Frame(frame, style="PreviewPanel.TFrame", padding=12)
        summary.pack(fill="x", pady=(12, 12))
        summary_rows = [
            ("Files in this run", str(len(preview.files))),
            ("Files per run", str(preview.files_per_run)),
            ("Left in Browse", str(preview.browse_remaining_count)),
            ("Auto run", _run_preview_auto_run_state(preview)),
            ("Outputs", _run_preview_outputs(preview.output_settings)),
        ]
        for row_index, (label, value) in enumerate(summary_rows):
            ttk.Label(
                summary,
                text=label,
                style="PreviewMeta.TLabel",
            ).grid(row=row_index, column=0, sticky="w", pady=(0 if row_index == 0 else 4, 0))
            ttk.Label(
                summary,
                text=value,
                style="PreviewTitle.TLabel",
            ).grid(
                row=row_index,
                column=1,
                sticky="w",
                padx=(18, 0),
                pady=(0 if row_index == 0 else 4, 0),
            )

        if preview.files:
            ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=(0, 12))
            preview_frame = ttk.Frame(frame, style="PreviewPanel.TFrame", padding=12)
            preview_frame.pack(fill="x", pady=(0, 14))
            ttk.Label(
                preview_frame,
                text="First items",
                style="PreviewTitle.TLabel",
            ).pack(anchor="w", pady=(0, 8))
            for index, queued in enumerate(preview.files[:5], start=1):
                _pack_queued_preview_row(preview_frame, index, queued)
            remaining_count = len(preview.files) - 5
            if remaining_count > 0:
                ttk.Separator(preview_frame, orient="horizontal").pack(
                    fill="x",
                    pady=(8, 6),
                )
                ttk.Label(
                    preview_frame,
                    text=f"{remaining_count} more in this run",
                    style="PreviewMeta.TLabel",
                ).pack(anchor="w")

        buttons = ttk.Frame(frame, style="Panel.TFrame")
        buttons.pack(fill="x")
        ttk.Button(
            buttons,
            text="Cancel",
            style="Quiet.TButton",
            command=dialog.destroy,
        ).pack(side="right")
        ttk.Button(
            buttons,
            text="Start run",
            style="Primary.TButton",
            command=lambda: self._confirm_start_extraction(dialog),
        ).pack(side="right", padx=(0, 8))
        self._center_dialog(dialog)

    def _open_input_list_import_dialog(self, preview: InputListPreview) -> None:
        existing_keys = self._active_input_identity_keys()
        importable_records = _importable_records(preview.records, existing_keys)
        remaining_capacity = self._remaining_active_input_capacity()
        importable_count = len(importable_records)
        max_importable = min(importable_count, remaining_capacity)
        dialog = tk.Toplevel(self.root)
        dialog.title("Import Input List")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, style="Panel.TFrame", padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=preview.path.name, style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(
            frame,
            text=(
                f"{importable_count} importable items found. "
                f"Max importable now: {max_importable}."
            ),
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(3, 12))
        column_label = _input_list_column_label(importable_records or preview.records)
        if column_label:
            ttk.Label(
                frame,
                text=f"Detected column: {column_label}",
                style="Muted.TLabel",
            ).pack(anchor="w", pady=(0, 10))
        if importable_records:
            ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=(0, 12))
            preview_frame = ttk.Frame(frame, style="PreviewPanel.TFrame", padding=12)
            preview_frame.pack(fill="x", pady=(0, 14))
            ttk.Label(
                preview_frame,
                text="Preview",
                style="PreviewTitle.TLabel",
            ).pack(anchor="w", pady=(0, 8))
            for index, record in enumerate(importable_records[:5], start=1):
                _pack_input_preview_row(preview_frame, index, record)
            remaining_count = len(importable_records) - 5
            if remaining_count > 0:
                ttk.Separator(preview_frame, orient="horizontal").pack(
                    fill="x",
                    pady=(8, 6),
                )
                ttk.Label(
                    preview_frame,
                    text=f"{remaining_count} more not shown",
                    style="PreviewMeta.TLabel",
                ).pack(anchor="w")
            ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=(0, 12))

        range_frame = ttk.Frame(frame, style="Panel.TFrame")
        range_frame.pack(fill="x")
        start_value = tk.StringVar(value="1")
        end_value = tk.StringVar(value=str(max_importable or importable_count))
        ttk.Label(range_frame, text="Start", style="Muted.TLabel").grid(
            row=0,
            column=0,
            sticky="w",
        )
        ttk.Entry(range_frame, textvariable=start_value, width=10).grid(
            row=1,
            column=0,
            sticky="w",
            pady=(3, 0),
        )
        ttk.Label(range_frame, text="End", style="Muted.TLabel").grid(
            row=0,
            column=1,
            sticky="w",
            padx=(12, 0),
        )
        ttk.Entry(range_frame, textvariable=end_value, width=10).grid(
            row=1,
            column=1,
            sticky="w",
            padx=(12, 0),
            pady=(3, 0),
        )

        buttons = ttk.Frame(frame, style="Panel.TFrame")
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(
            buttons,
            text="Cancel",
            style="Quiet.TButton",
            command=dialog.destroy,
        ).pack(side="right")
        ttk.Button(
            buttons,
            text="Import",
            style="Primary.TButton",
            command=lambda: self._apply_input_list_import_dialog(
                dialog,
                preview,
                importable_records,
                start_value,
                end_value,
            ),
        ).pack(side="right", padx=(0, 8))

        if max_importable <= 0:
            messagebox.showwarning(
                "Active input limit reached",
                "Wait for runs to finish or cancel queued runs before importing more inputs.",
                parent=dialog,
            )
        self._center_dialog(dialog)

    def _apply_input_list_import_dialog(
        self,
        dialog,
        preview: InputListPreview,
        importable_records: list[InputRecord],
        start_value: tk.StringVar,
        end_value: tk.StringVar,
    ) -> None:
        try:
            start_index = int(start_value.get())
            end_index = int(end_value.get())
        except ValueError:
            messagebox.showwarning(
                "Invalid range",
                "Start and end must be whole numbers.",
                parent=dialog,
            )
            return
        importable_count = len(importable_records)
        if start_index < 1 or end_index < start_index or end_index > importable_count:
            messagebox.showwarning(
                "Invalid range",
                f"Use a range from 1 to {importable_count}.",
                parent=dialog,
            )
            return
        remaining_capacity = self._remaining_active_input_capacity()
        requested_count = end_index - start_index + 1
        if requested_count > remaining_capacity:
            messagebox.showwarning(
                "Range exceeds active input limit",
                f"You can import up to {remaining_capacity} more item"
                f"{'s' if remaining_capacity != 1 else ''} before reaching the "
                "not-yet-completed input limit.",
                parent=dialog,
            )
            return
        result = _queued_inputs_from_records(
            importable_records,
            source_list_path=preview.path,
            existing_keys=self._active_input_identity_keys(),
            remaining_capacity=remaining_capacity,
            start_index=start_index,
            end_index=end_index,
        )
        dialog.destroy()
        self._finish_add_paths(result)

    def _open_url_dialog(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Add URL")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, style="Panel.TFrame", padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Add URL", style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(
            frame,
            text="Paste one SEC filing URL.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(3, 10))

        url_value = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=url_value, width=64)
        entry.pack(fill="x")

        buttons = ttk.Frame(frame, style="Panel.TFrame")
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(
            buttons,
            text="Cancel",
            style="Quiet.TButton",
            command=dialog.destroy,
        ).pack(side="right")
        ttk.Button(
            buttons,
            text="Add",
            style="Primary.TButton",
            command=lambda: self._apply_url_dialog(dialog, url_value),
        ).pack(side="right", padx=(0, 8))

        entry.bind("<Return>", lambda _event: self._apply_url_dialog(dialog, url_value))
        entry.focus_set()
        self._center_dialog(dialog)

    def _apply_url_dialog(self, dialog, url_value: tk.StringVar) -> None:
        url = url_value.get().strip()
        if not url:
            messagebox.showwarning(
                "URL required",
                "Enter a URL before adding it to the queue.",
                parent=dialog,
            )
            return
        dialog.destroy()
        self._add_url(url)

    def _open_run_settings(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Run Settings")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, style="Panel.TFrame", padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Run Settings", style="CardTitle.TLabel").pack(anchor="w")

        files_per_run_value = tk.StringVar(value=str(self.files_per_run))
        auto_run_value = tk.BooleanVar(value=bool(self.auto_run_queued_items))

        fields = ttk.Frame(frame, style="Panel.TFrame")
        fields.pack(fill="x", pady=(12, 0))
        ttk.Label(fields, text="Files per run", style="Muted.TLabel").grid(
            row=0,
            column=0,
            sticky="w",
        )
        ttk.Spinbox(
            fields,
            from_=1,
            to=self.app_limits.max_files_per_run,
            textvariable=files_per_run_value,
            width=10,
        ).grid(row=1, column=0, sticky="w", pady=(3, 0))
        ttk.Label(
            fields,
            text=f"Max {self.app_limits.max_files_per_run}",
            style="Muted.TLabel",
        ).grid(row=1, column=1, sticky="w", padx=(10, 0))

        ttk.Checkbutton(
            frame,
            text="Auto run queued items",
            variable=auto_run_value,
        ).pack(anchor="w", pady=(14, 0))

        buttons = ttk.Frame(frame, style="Panel.TFrame")
        buttons.pack(fill="x", pady=(16, 0))
        ttk.Button(
            buttons,
            text="Cancel",
            style="Quiet.TButton",
            command=dialog.destroy,
        ).pack(side="right")
        ttk.Button(
            buttons,
            text="Apply",
            style="Primary.TButton",
            command=lambda: self._apply_run_settings(
                dialog,
                files_per_run_value,
                auto_run_value,
            ),
        ).pack(side="right", padx=(0, 8))

        self._center_dialog(dialog)

    def _apply_run_settings(
        self,
        dialog,
        files_per_run_value: tk.StringVar,
        auto_run_value: tk.BooleanVar,
    ) -> None:
        try:
            files_per_run = int(files_per_run_value.get())
        except ValueError:
            messagebox.showwarning(
                "Invalid run size",
                "Files per run must be a whole number.",
                parent=dialog,
            )
            return
        if files_per_run < 1 or files_per_run > self.app_limits.max_files_per_run:
            messagebox.showwarning(
                "Invalid run size",
                f"Use a value from 1 to {self.app_limits.max_files_per_run}.",
                parent=dialog,
            )
            return
        was_auto_run_enabled = self.auto_run_queued_items
        self.files_per_run = files_per_run
        self.auto_run_queued_items = bool(auto_run_value.get())
        if not self.auto_run_queued_items or not was_auto_run_enabled:
            self.auto_run_paused = False
        dialog.destroy()
        self.status_text.set("Run settings updated.")
        self._save_session("run settings")
        self._mark_tab_dirty("browse")

    def _open_output_settings(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Output Settings")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, style="Panel.TFrame", padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Output Settings", style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(
            frame,
            text="Next run only.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(3, 12))

        variables = {
            output_type: tk.BooleanVar(
                value=output_type in self.output_settings.data_output_types
            )
            for output_type in DATA_OUTPUT_TYPES
        }
        visual_var = tk.BooleanVar(value=self.output_settings.visual_report)
        for output_type in DATA_OUTPUT_TYPES:
            ttk.Checkbutton(
                frame,
                text=OUTPUT_LABELS[output_type],
                variable=variables[output_type],
            ).pack(anchor="w", pady=2)
        ttk.Checkbutton(
            frame,
            text=OUTPUT_LABELS["visual_report"],
            variable=visual_var,
        ).pack(anchor="w", pady=(2, 10))

        buttons = ttk.Frame(frame, style="Panel.TFrame")
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(
            buttons,
            text="Cancel",
            style="Quiet.TButton",
            command=dialog.destroy,
        ).pack(side="right")
        ttk.Button(
            buttons,
            text="Apply",
            style="Primary.TButton",
            command=lambda: self._apply_output_settings(dialog, variables, visual_var),
        ).pack(side="right", padx=(0, 8))

        self._center_dialog(dialog)

    def _apply_output_settings(
        self,
        dialog,
        variables: dict[str, tk.BooleanVar],
        visual_var: tk.BooleanVar,
    ) -> None:
        data_output_types = tuple(
            output_type
            for output_type in DATA_OUTPUT_TYPES
            if variables[output_type].get()
        )
        if not data_output_types and not visual_var.get():
            messagebox.showwarning(
                "No outputs selected",
                "Select at least one output for this extraction block.",
                parent=dialog,
            )
            return
        self.output_settings = OutputSettings(
            data_output_types=data_output_types,
            visual_report=bool(visual_var.get()),
        )
        dialog.destroy()
        self.status_text.set("Output settings updated for the next extraction block.")
        self._save_session("output settings")
        self._mark_tab_dirty("browse")

    def _center_dialog(self, dialog) -> None:
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + max(
            (self.root.winfo_width() - dialog.winfo_width()) // 2,
            0,
        )
        y = self.root.winfo_rooty() + max(
            (self.root.winfo_height() - dialog.winfo_height()) // 2,
            0,
        )
        dialog.geometry(f"+{x}+{y}")


def _importable_records(
    records: list[InputRecord],
    existing_keys: set[str],
) -> list[InputRecord]:
    importable: list[InputRecord] = []
    seen = set(existing_keys)
    for record in records:
        key = record.source_value.casefold()
        if key in seen:
            continue
        importable.append(record)
        seen.add(key)
    return importable


def _input_list_column_label(records: list[InputRecord]) -> str:
    labels = [
        str(getattr(record, "source_column", "") or "").strip()
        for record in records
        if str(getattr(record, "source_column", "") or "").strip()
    ]
    unique_labels = []
    seen = set()
    for label in labels:
        key = label.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique_labels.append(label)
    if not unique_labels:
        return ""
    if len(unique_labels) == 1:
        return unique_labels[0]
    return ", ".join(unique_labels[:3]) + ("..." if len(unique_labels) > 3 else "")


def _pack_input_preview_row(parent, index: int, record: InputRecord) -> None:
    row = ttk.Frame(parent, style="PreviewRow.TFrame")
    row.pack(fill="x", pady=(0 if index == 1 else 8, 0))
    ttk.Label(
        row,
        text=f"{index}. {record.display_title}",
        style="PreviewTitle.TLabel",
    ).pack(anchor="w")
    meta = _input_preview_meta(record)
    if meta:
        ttk.Label(
            row,
            text=meta,
            style="PreviewMeta.TLabel",
        ).pack(anchor="w", pady=(1, 0))
    ttk.Label(
        row,
        text=record.source_value,
        style="PreviewSource.TLabel",
        wraplength=560,
    ).pack(anchor="w", pady=(2, 0))


def _pack_queued_preview_row(parent, index: int, queued) -> None:
    row = ttk.Frame(parent, style="PreviewRow.TFrame")
    row.pack(fill="x", pady=(0 if index == 1 else 8, 0))
    ttk.Label(
        row,
        text=f"{index}. {queued.display_name}",
        style="PreviewTitle.TLabel",
    ).pack(anchor="w")
    meta = queued.kind
    if queued.source_label != "Direct input":
        meta = f"{meta}  |  {queued.source_label}"
    ttk.Label(
        row,
        text=meta,
        style="PreviewMeta.TLabel",
    ).pack(anchor="w", pady=(1, 0))
    ttk.Label(
        row,
        text=queued.source_value,
        style="PreviewSource.TLabel",
        wraplength=560,
    ).pack(anchor="w", pady=(2, 0))


def _input_preview_meta(record: InputRecord) -> str:
    details = []
    if getattr(record, "source_column", None):
        details.append(f"Column: {record.source_column}")
    if getattr(record, "row_number", None):
        details.append(f"Row: {record.row_number}")
    return "  |  ".join(details)


def _run_preview_outputs(output_settings: OutputSettings) -> str:
    labels = output_settings.enabled_labels
    if not labels:
        return "None"
    if len(labels) <= 3:
        return ", ".join(labels)
    return f"{', '.join(labels[:3])} + {len(labels) - 3} more"


def _run_preview_auto_run_state(preview: RunPreview) -> str:
    if not preview.auto_run_queued_items:
        return "Off"
    if preview.auto_run_paused:
        return "Paused"
    return "On"
