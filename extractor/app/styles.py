import tkinter as tk
from tkinter import ttk

from extractor.app.constants import (
    APP_BG,
    ERROR,
    MUTED,
    PRIMARY,
    PRIMARY_DARK,
    SUCCESS,
    SURFACE,
    TEXT,
    WARN,
)


def configure_styles(root) -> None:
    root.configure(bg=APP_BG)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", font=("Segoe UI", 10), borderwidth=0)
    style.configure("Root.TFrame", background=APP_BG)
    style.configure("Header.TFrame", background=APP_BG)
    style.configure(
        "HeaderTitle.TLabel",
        background=APP_BG,
        foreground=TEXT,
        font=("Segoe UI Semibold", 17),
    )
    style.configure("HeaderMeta.TLabel", background=APP_BG, foreground=MUTED)
    style.configure("Panel.TFrame", background=SURFACE, relief="flat")
    style.configure(
        "WarningBanner.TFrame",
        background="#fff7ed",
        relief="solid",
        borderwidth=1,
    )
    style.configure(
        "WarningBanner.TLabel",
        background="#fff7ed",
        foreground="#9a3412",
        font=("Segoe UI Semibold", 10),
    )
    style.configure(
        "Toolbar.TFrame",
        background=SURFACE,
        relief="solid",
        borderwidth=1,
    )
    style.configure(
        "ToolbarInner.TFrame",
        background=SURFACE,
        relief="flat",
        borderwidth=0,
    )
    style.configure(
        "ToolbarMeta.TLabel",
        background=SURFACE,
        foreground=MUTED,
        font=("Segoe UI", 9),
    )
    style.configure(
        "Card.TFrame",
        background=SURFACE,
        relief="solid",
        borderwidth=1,
    )
    style.configure("ListCard.TFrame", background=SURFACE, relief="solid", borderwidth=1)
    style.configure("ListHeader.TFrame", background=SURFACE)
    style.configure("ListMeta.TFrame", background=SURFACE)
    style.configure(
        "ListName.TLabel",
        background=SURFACE,
        foreground=TEXT,
        font=("Segoe UI Semibold", 11),
    )
    style.configure(
        "Path.TLabel",
        background=SURFACE,
        foreground="#52667a",
        font=("Segoe UI", 9),
    )
    style.configure("Muted.TLabel", background=SURFACE, foreground=MUTED)
    style.configure(
        "PreviewPanel.TFrame",
        background="#f8fafc",
        relief="solid",
        borderwidth=1,
    )
    style.configure("PreviewRow.TFrame", background="#f8fafc")
    style.configure(
        "PreviewTitle.TLabel",
        background="#f8fafc",
        foreground=TEXT,
        font=("Segoe UI Semibold", 10),
    )
    style.configure(
        "PreviewMeta.TLabel",
        background="#f8fafc",
        foreground=MUTED,
        font=("Segoe UI", 9),
    )
    style.configure(
        "PreviewSource.TLabel",
        background="#f8fafc",
        foreground="#334155",
        font=("Segoe UI", 9),
    )
    style.configure(
        "Page.TLabel",
        background=SURFACE,
        foreground=TEXT,
        font=("Segoe UI Semibold", 12),
    )
    style.configure("Status.TLabel", background=APP_BG, foreground=MUTED)
    style.configure(
        "CardTitle.TLabel",
        background=SURFACE,
        foreground=TEXT,
        font=("Segoe UI Semibold", 11),
    )
    style.configure(
        "EmptyTitle.TLabel",
        background=SURFACE,
        foreground=TEXT,
        font=("Segoe UI Semibold", 12),
    )
    style.configure(
        "Pill.TLabel",
        background="#eef4ff",
        foreground="#1d4ed8",
        font=("Segoe UI Semibold", 9),
    )
    style.configure(
        "SuccessPill.TLabel",
        background="#e8f7ef",
        foreground=SUCCESS,
        font=("Segoe UI Semibold", 9),
    )
    style.configure(
        "WarningPill.TLabel",
        background="#fff4d6",
        foreground=WARN,
        font=("Segoe UI Semibold", 9),
    )
    style.configure(
        "ErrorPill.TLabel",
        background="#fee4e2",
        foreground=ERROR,
        font=("Segoe UI Semibold", 9),
    )
    style.configure(
        "Primary.TButton",
        background=PRIMARY,
        foreground="#ffffff",
        padding=(14, 8),
        font=("Segoe UI Semibold", 10),
        borderwidth=0,
    )
    style.map(
        "Primary.TButton",
        background=[
            ("disabled", "#a9b8d8"),
            ("pressed", PRIMARY_DARK),
            ("active", PRIMARY_DARK),
        ],
        foreground=[("disabled", "#f8fafc")],
    )
    style.configure(
        "Secondary.TButton",
        background="#e6edf7",
        foreground=TEXT,
        padding=(12, 7),
        font=("Segoe UI Semibold", 10),
        borderwidth=1,
        relief="solid",
    )
    style.map(
        "Secondary.TButton",
        background=[("pressed", "#d4dfef"), ("active", "#dde7f4")],
    )
    style.configure(
        "Quiet.TButton",
        background="#f1f5f9",
        foreground=TEXT,
        padding=(10, 7),
        font=("Segoe UI Semibold", 10),
        borderwidth=1,
        relief="solid",
    )
    style.map(
        "Quiet.TButton",
        background=[("pressed", "#dde7f2"), ("active", "#e7eef7")],
        foreground=[("active", TEXT)],
    )
    style.configure(
        "FilterSelected.TButton",
        background="#dbeafe",
        foreground=PRIMARY_DARK,
        padding=(10, 7),
        font=("Segoe UI Semibold", 10),
        borderwidth=1,
        relief="solid",
    )
    style.map(
        "FilterSelected.TButton",
        background=[("pressed", "#bfdbfe"), ("active", "#cfe0ff")],
        foreground=[("active", PRIMARY_DARK)],
    )
    style.configure(
        "Open.TButton",
        background="#e8f7ef",
        foreground=SUCCESS,
        padding=(13, 7),
        font=("Segoe UI Semibold", 10),
        borderwidth=1,
        relief="solid",
    )
    style.map(
        "Open.TButton",
        background=[("pressed", "#cfeedd"), ("active", "#d9f2e5")],
    )
    style.configure(
        "Cancel.TButton",
        background="#fee4e2",
        foreground=ERROR,
        padding=(10, 7),
        font=("Segoe UI Semibold", 10),
        borderwidth=1,
        relief="solid",
    )
    style.map(
        "Cancel.TButton",
        background=[
            ("disabled", "#f3d5d2"),
            ("pressed", "#f8c8c4"),
            ("active", "#fbd3d0"),
        ],
        foreground=[("disabled", "#9f332a")],
    )
    style.configure("Tabless.TNotebook", background=APP_BG, borderwidth=0)
    style.layout("Tabless.TNotebook.Tab", [])
    style.configure(
        "List.Treeview",
        background=SURFACE,
        fieldbackground=SURFACE,
        foreground=TEXT,
        rowheight=34,
        borderwidth=0,
        font=("Segoe UI", 10),
    )
    style.configure(
        "List.Treeview.Heading",
        background="#e6edf7",
        foreground=TEXT,
        padding=(8, 8),
        font=("Segoe UI Semibold", 10),
    )
    style.map(
        "List.Treeview",
        background=[("selected", "#dbeafe")],
        foreground=[("selected", TEXT)],
    )
    style.configure("Segmented.TFrame", background="#dfe7f0")
    style.configure(
        "Segment.TButton",
        background="#e8edf3",
        foreground=MUTED,
        padding=(12, 9),
        font=("Segoe UI Semibold", 10),
        borderwidth=0,
    )
    style.configure(
        "SegmentSelected.TButton",
        background=SURFACE,
        foreground=TEXT,
        padding=(12, 9),
        font=("Segoe UI Semibold", 10),
        borderwidth=0,
    )
    style.map("Segment.TButton", background=[("active", "#eef3f8")])
    style.map("SegmentSelected.TButton", background=[("active", SURFACE)])
    style.configure(
        "TNotebook",
        background=APP_BG,
        borderwidth=0,
    )
    style.configure(
        "TNotebook.Tab",
        width=14,
        padding=(18, 8),
        font=("Segoe UI Semibold", 10),
    )
    style.map("TNotebook.Tab", background=[("selected", SURFACE)])
