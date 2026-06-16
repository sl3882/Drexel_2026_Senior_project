from __future__ import annotations

from collections.abc import Callable
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import webbrowser

from extractor.app.constants import APP_BG

DropCallback = Callable[[tuple[str, ...]], None]


def _card(parent: tk.Misc) -> ttk.Frame:
    return ttk.Frame(parent, style="Card.TFrame", padding=14)


def _list_card(parent: tk.Misc) -> ttk.Frame:
    return ttk.Frame(parent, style="ListCard.TFrame", padding=(14, 12))


def _scrollable_frame(parent: tk.Misc) -> ttk.Frame:
    outer = ttk.Frame(parent, style="Root.TFrame")
    outer.pack(fill="both", expand=True)

    canvas = tk.Canvas(
        outer,
        background=APP_BG,
        borderwidth=0,
        highlightthickness=0,
    )
    scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
    content = ttk.Frame(canvas, style="Root.TFrame")
    window_id = canvas.create_window((0, 0), window=content, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)

    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    def sync_scroll_region(_event: tk.Event | None = None) -> None:
        canvas.configure(scrollregion=canvas.bbox("all"))

    def sync_content_width(event: tk.Event) -> None:
        canvas.itemconfigure(window_id, width=event.width)

    def on_mousewheel(event: tk.Event) -> None:
        if canvas.bbox("all") is None:
            return
        delta = -1 * int(event.delta / 120) if event.delta else 0
        if delta:
            canvas.yview_scroll(delta, "units")

    def bind_mousewheel(_event: tk.Event) -> None:
        canvas.bind_all("<MouseWheel>", on_mousewheel)

    def unbind_mousewheel(_event: tk.Event) -> None:
        canvas.unbind_all("<MouseWheel>")

    content.bind("<Configure>", sync_scroll_region)
    canvas.bind("<Configure>", sync_content_width)
    canvas.bind("<Enter>", bind_mousewheel)
    canvas.bind("<Leave>", unbind_mousewheel)
    setattr(content, "_scroll_canvas", canvas)
    return content


def _empty_state(parent: tk.Misc, title: str, detail: str) -> None:
    frame = ttk.Frame(parent, style="Panel.TFrame", padding=26)
    frame.pack(fill="x")
    ttk.Label(frame, text=title, style="EmptyTitle.TLabel").pack(anchor="center")
    if detail:
        ttk.Label(frame, text=detail, style="Muted.TLabel").pack(anchor="center", pady=(4, 0))


def _loading_state(parent: tk.Misc, title: str, detail: str) -> None:
    frame = ttk.Frame(parent, style="Panel.TFrame", padding=26)
    frame.pack(fill="x")
    ttk.Label(frame, text=title, style="EmptyTitle.TLabel").pack(anchor="center")
    ttk.Label(frame, text=detail, style="Muted.TLabel").pack(anchor="center", pady=(4, 10))
    progress = ttk.Progressbar(frame, mode="indeterminate")
    progress.pack(fill="x", padx=80)
    progress.start(12)


def _clear_children(widget: tk.Misc) -> None:
    for child in widget.winfo_children():
        child.destroy()


def _open_path(path: Path) -> None:
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
        return
    webbrowser.open(path.resolve().as_uri())


def _create_root() -> tuple[tk.Tk, bool]:
    try:
        from tkinterdnd2 import TkinterDnD
    except ImportError:
        return tk.Tk(), False
    return TkinterDnD.Tk(), True


def _enable_drop_targets(callback: DropCallback, *widgets: tk.Misc | None) -> None:
    for widget in widgets:
        if widget is not None:
            _enable_drop(widget, callback)


def _enable_drop(widget: tk.Misc, callback: DropCallback) -> None:
    from tkinterdnd2 import DND_FILES

    try:
        widget.drop_target_register(DND_FILES)  # type: ignore[attr-defined]
        widget.dnd_bind(  # type: ignore[attr-defined]
            "<<Drop>>",
            lambda event: callback(tuple(widget.tk.splitlist(event.data))),
        )
    except tk.TclError:
        return
