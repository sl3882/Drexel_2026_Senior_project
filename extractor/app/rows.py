from __future__ import annotations

from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk


@dataclass
class RunningRowWidgets:
    frame: ttk.Frame
    title: tk.StringVar
    state: tk.StringVar
    status: tk.StringVar
    state_label: ttk.Label
    cancel_button: ttk.Button
    progress: ttk.Progressbar
    progress_visible: bool = False
    progress_indeterminate: bool = False
