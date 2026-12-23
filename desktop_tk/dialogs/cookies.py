from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog

import customtkinter as ctk

from .. import theme


class CookiesDialog(ctk.CTkToplevel):
    """Set or clear a Netscape cookies.txt file for signed-in content."""

    def __init__(self, parent, settings, on_save=None):
        super().__init__(parent)
        self.title("Cookies")
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)
        self.configure(fg_color=theme.BG)
        self.settings = settings
        self.on_save = on_save

        body = ctk.CTkFrame(self, fg_color=theme.CARD, corner_radius=14)
        body.pack(fill="both", expand=True, padx=12, pady=12)

        ctk.CTkLabel(
            body,
            text="Authentication cookies",
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=16, weight="bold"),
            text_color=theme.TEXT,
        ).pack(anchor="w", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            body,
            text=(
                "To download private or age-restricted videos, export a cookies.txt file "
                "(Netscape format) from a browser where you are signed in to YouTube.\n\n"
                "This app does not use an embedded browser login in v1."
            ),
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            text_color=theme.MUTED,
            wraplength=440,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 10))

        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", padx=16)
        self.path_var = tk.StringVar(value=settings.cookies_file or "")
        ctk.CTkEntry(
            row,
            textvariable=self.path_var,
            height=32,
            corner_radius=8,
            border_color=theme.BORDER,
            fg_color=theme.FIELD,
            text_color=theme.TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
        ).pack(side="left", fill="x", expand=True)
        for text, command in (("Browse...", self._browse), ("Clear", lambda: self.path_var.set(""))):
            ctk.CTkButton(
                row,
                text=text,
                command=command,
                width=76,
                height=32,
                corner_radius=8,
                fg_color=theme.BTN_DARK,
                hover_color=theme.BTN_DARK_HOVER,
                text_color=theme.BTN_DARK_TEXT,
                font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            ).pack(side="left", padx=(6, 0))

        self.status_var = tk.StringVar()
        ctk.CTkLabel(
            body,
            textvariable=self.status_var,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=11),
            text_color=theme.MUTED,
        ).pack(anchor="w", padx=16, pady=(10, 0))
        self._update_status()

        ctk.CTkButton(
            body,
            text="CLOSE",
            command=self._apply,
            width=110,
            height=36,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=13, weight="bold"),
        ).pack(anchor="e", padx=16, pady=(14, 14))

        self.protocol("WM_DELETE_WINDOW", self._apply)
        self.bind("<Escape>", lambda _e: self._apply())

    def _browse(self) -> None:
        path = filedialog.askopenfilename(
            parent=self, title="Select cookies.txt", filetypes=[("Cookies file", "*.txt"), ("All files", "*.*")]
        )
        if path:
            self.path_var.set(path)
            self._update_status()

    def _update_status(self) -> None:
        path = self.path_var.get().strip()
        if path and os.path.isfile(path):
            self.status_var.set(f"Cookies loaded: {path}")
        elif path:
            self.status_var.set("File not found.")
        else:
            self.status_var.set("Not signed in (no cookies file).")

    def _apply(self) -> None:
        path = self.path_var.get().strip()
        self.settings.cookies_file = path if path and os.path.isfile(path) else None
        if self.on_save:
            self.on_save()
        self.destroy()
