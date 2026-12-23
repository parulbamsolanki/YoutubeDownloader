from __future__ import annotations

import os
from tkinter import filedialog, messagebox
from typing import Optional

import customtkinter as ctk

from core import naming
from core.models import (
    AUDIO_CONTAINERS,
    MULTI_CONTAINERS,
    QUALITY_DISPLAY,
    QUALITY_ORDER,
    QualityPreference,
    QueryKind,
    QueryResult,
)
from .. import theme
from ..strings import S


class MultipleDialog(ctk.CTkToplevel):
    """Dialog for playlists, channels, searches, and multiple queries."""

    def __init__(self, parent, result: QueryResult, settings):
        super().__init__(parent)
        self.title("Download multiple videos")
        self.transient(parent)
        self.grab_set()
        self.resizable(True, True)
        self.minsize(560, 600)
        self.configure(fg_color=theme.BG)
        self.result: Optional[list[dict]] = None
        self.query_result = result
        self.settings = settings
        self._checks: list[tuple] = []
        self._quality_options = QUALITY_ORDER

        body = ctk.CTkFrame(self, fg_color=theme.CARD, corner_radius=14)
        body.pack(fill="both", expand=True, padx=12, pady=12)

        ctk.CTkLabel(
            body,
            text=result.title,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=16, weight="bold"),
            text_color=theme.TEXT,
            wraplength=500,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(12, 6))

        # Scrollable checklist
        self.check_frame = ctk.CTkScrollableFrame(
            body,
            height=240,
            fg_color=theme.CARD_ALT,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER,
        )
        self.check_frame.pack(fill="both", expand=True, padx=16, pady=(4, 8))

        preselect = result.kind not in (QueryKind.SEARCH, QueryKind.AGGREGATE)
        for video in result.videos:
            var = ctk.BooleanVar(value=preselect)
            text = f"{video.title}  —  {video.author}" if video.author else video.title
            check = ctk.CTkCheckBox(
                self.check_frame,
                text=text,
                variable=var,
                command=self._update_count,
                checkbox_width=20,
                checkbox_height=20,
                corner_radius=5,
                border_width=2,
                fg_color=theme.ACCENT,
                hover_color=theme.ACCENT_HOVER,
                text_color=theme.TEXT,
                font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            )
            check.pack(anchor="w", fill="x", padx=6, pady=3)
            self._checks.append((video, var))

        # Select all / none
        select_row = ctk.CTkFrame(body, fg_color="transparent")
        select_row.pack(fill="x", padx=16)
        for text, command in (("Select all", self._select_all), ("Deselect all", self._deselect_all)):
            ctk.CTkButton(
                select_row,
                text=text,
                command=command,
                width=100,
                height=30,
                corner_radius=8,
                fg_color=theme.BTN_DARK,
                hover_color=theme.BTN_DARK_HOVER,
                text_color=theme.BTN_DARK_TEXT,
                font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            ).pack(side="left", padx=(0, 8))

        # Preferences
        pref_row = ctk.CTkFrame(body, fg_color="transparent")
        pref_row.pack(fill="x", padx=16, pady=(12, 0))
        pref_row.columnconfigure(0, weight=1)
        pref_row.columnconfigure(1, weight=1)

        left = ctk.CTkFrame(pref_row, fg_color="transparent")
        left.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkLabel(
            left,
            text="Container",
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            text_color=theme.MUTED,
        ).pack(anchor="w")
        self.container_var = ctk.StringVar(
            value=settings.last_container if settings.last_container in MULTI_CONTAINERS else "mp4"
        )
        self.container_combo = ctk.CTkComboBox(
            left,
            variable=self.container_var,
            values=MULTI_CONTAINERS,
            state="readonly",
            height=32,
            corner_radius=8,
            border_color=theme.BORDER,
            fg_color=theme.FIELD,
            button_color=theme.ACCENT,
            button_hover_color=theme.ACCENT_HOVER,
            text_color=theme.TEXT,
            dropdown_fg_color=theme.CARD,
            dropdown_hover_color=theme.DROPDOWN_HOVER,
            dropdown_text_color=theme.TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
        )
        self.container_combo.pack(fill="x", pady=(3, 0))
        self.container_combo.configure(command=self._on_container_change)

        right = ctk.CTkFrame(pref_row, fg_color="transparent")
        right.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        ctk.CTkLabel(
            right,
            text="Video quality",
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            text_color=theme.MUTED,
        ).pack(anchor="w")
        self.quality_combo = ctk.CTkComboBox(
            right,
            values=[QUALITY_DISPLAY[p] for p in self._quality_options],
            state="readonly",
            height=32,
            corner_radius=8,
            border_color=theme.BORDER,
            fg_color=theme.FIELD,
            button_color=theme.ACCENT,
            button_hover_color=theme.ACCENT_HOVER,
            text_color=theme.TEXT,
            dropdown_fg_color=theme.CARD,
            dropdown_hover_color=theme.DROPDOWN_HOVER,
            dropdown_text_color=theme.TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
        )
        self.quality_combo.pack(fill="x", pady=(3, 0))
        # Match the saved quality setting.
        for pref in self._quality_options:
            if pref.value == settings.last_quality:
                self.quality_combo.set(QUALITY_DISPLAY[pref])
                break

        # Folder
        folder_frame = ctk.CTkFrame(body, fg_color="transparent")
        folder_frame.pack(fill="x", padx=16, pady=(12, 0))
        ctk.CTkLabel(
            folder_frame,
            text="Save to folder",
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            text_color=theme.MUTED,
        ).pack(anchor="w")
        folder_row = ctk.CTkFrame(folder_frame, fg_color="transparent")
        folder_row.pack(fill="x", pady=(3, 0))
        self.folder_var = ctk.StringVar(value=settings.download_dir)
        ctk.CTkEntry(
            folder_row,
            textvariable=self.folder_var,
            height=32,
            corner_radius=8,
            border_color=theme.BORDER,
            fg_color=theme.FIELD,
            text_color=theme.TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
        ).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(
            folder_row,
            text="Browse...",
            command=self._browse_folder,
            width=90,
            height=32,
            corner_radius=8,
            fg_color=theme.BTN_DARK,
            hover_color=theme.BTN_DARK_HOVER,
            text_color=theme.BTN_DARK_TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
        ).pack(side="left", padx=(8, 0))

        # Buttons
        buttons = ctk.CTkFrame(body, fg_color="transparent")
        buttons.pack(fill="x", padx=16, pady=(14, 12))
        self.download_btn = ctk.CTkButton(
            buttons,
            text="DOWNLOAD (0)",
            command=self._confirm,
            width=150,
            height=36,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=13, weight="bold"),
        )
        self.download_btn.pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            buttons,
            text="CANCEL",
            command=self._cancel,
            width=100,
            height=36,
            corner_radius=8,
            fg_color=theme.BTN_DARK,
            hover_color=theme.BTN_DARK_HOVER,
            text_color=theme.BTN_DARK_TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=13),
        ).pack(side="right")

        self._on_container_change()
        self._update_count()
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda _e: self._cancel())

    def _select_all(self) -> None:
        for _video, var in self._checks:
            var.set(True)
        self._update_count()

    def _deselect_all(self) -> None:
        for _video, var in self._checks:
            var.set(False)
        self._update_count()

    def _selected(self) -> list:
        return [video for video, var in self._checks if var.get()]

    def _update_count(self) -> None:
        count = len(self._selected())
        self.download_btn.configure(text=f"DOWNLOAD ({count})", state="normal" if count else "disabled")

    def _on_container_change(self, _value=None) -> None:
        container = self.container_var.get()
        self.quality_combo.configure(state="disabled" if container in AUDIO_CONTAINERS else "readonly")

    def _browse_folder(self) -> None:
        path = filedialog.askdirectory(parent=self, initialdir=self.folder_var.get() or None)
        if path:
            self.folder_var.set(path)

    def _cancel(self) -> None:
        self.result = None
        self.destroy()

    def _confirm(self) -> None:
        selected = self._selected()
        if not selected:
            return
        directory = self.folder_var.get().strip()
        if not directory:
            messagebox.showinfo(S["error_title"], "Choose a folder first.", parent=self)
            return
        container = self.container_combo.get()
        if container not in MULTI_CONTAINERS:
            container = "mp4"
        try:
            quality = self._quality_options[
                [QUALITY_DISPLAY[p] for p in self._quality_options].index(self.quality_combo.get())
            ]
        except ValueError:
            quality = QualityPreference.HIGHEST

        try:
            os.makedirs(directory, exist_ok=True)
        except OSError as exc:
            messagebox.showerror(S["error_title"], str(exc), parent=self)
            return

        specs: list[dict] = []
        width = len(str(len(selected)))
        for index, video in enumerate(selected, start=1):
            number = str(index).zfill(width) if len(selected) > 1 else None
            name = naming.apply(self.settings.file_name_template, video, container, number)
            base_path = os.path.join(directory, name)
            if self.settings.skip_existing_files and os.path.exists(base_path):
                continue
            path = naming.unique_path(base_path)
            try:
                naming.reserve_file(path)
            except OSError as exc:
                messagebox.showerror(S["error_title"], f"{path}\n{exc}", parent=self)
                return
            specs.append(
                {
                    "video": video,
                    "container": container,
                    "quality_pref": quality.value,
                    "option": None,
                    "file_path": path,
                }
            )

        if not specs:
            messagebox.showinfo(
                "Nothing to download",
                "All selected files already exist. Turn off 'Skip existing files' to download them again.",
                parent=self,
            )
            self.result = []
            self.destroy()
            return

        self.settings.download_dir = directory
        self.settings.last_container = container
        self.settings.last_quality = quality.value
        self.result = specs
        self.destroy()
