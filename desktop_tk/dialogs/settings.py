from __future__ import annotations

import tkinter as tk
from tkinter import filedialog

import customtkinter as ctk

from core.models import MULTI_CONTAINERS, QUALITY_DISPLAY, QUALITY_ORDER
from core.presets import CUSTOM_PRESET, PRESETS, preset_by_label, preset_label
from .. import theme
from ..strings import S


class SettingsDialog(ctk.CTkToplevel):
    """Edit preferences. Changes are applied and saved when the dialog closes."""

    def __init__(self, parent, settings, on_save=None):
        super().__init__(parent)
        self.title(S["settings"])
        self.transient(parent)
        self.grab_set()
        self.minsize(500, 560)
        self.configure(fg_color=theme.BG)
        self.settings = settings
        self.on_save = on_save

        outer = ctk.CTkFrame(self, fg_color=theme.CARD, corner_radius=14)
        outer.pack(fill="both", expand=True, padx=12, pady=12)

        ctk.CTkLabel(
            outer,
            text=S["settings"],
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=16, weight="bold"),
            text_color=theme.TEXT,
        ).pack(anchor="w", padx=16, pady=(12, 4))

        form = ctk.CTkScrollableFrame(
            outer,
            fg_color=theme.CARD_ALT,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER,
        )
        form.pack(fill="both", expand=True, padx=16, pady=(4, 8))
        form.columnconfigure(1, weight=1)

        self.vars: dict[str, tk.Variable] = {}
        row = 0

        label_font = ctk.CTkFont(family=theme.FONT_FAMILY, size=12)
        entry_style = dict(
            height=32,
            corner_radius=8,
            border_color=theme.BORDER,
            fg_color=theme.FIELD,
            text_color=theme.TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
        )
        combo_style = dict(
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

        def small_button(parent, text, command):
            return ctk.CTkButton(
                parent,
                text=text,
                command=command,
                width=80,
                height=32,
                corner_radius=8,
                fg_color=theme.BTN_DARK,
                hover_color=theme.BTN_DARK_HOVER,
                text_color=theme.BTN_DARK_TEXT,
                font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            )

        def add_label(text: str, r: int) -> None:
            ctk.CTkLabel(form, text=text, font=label_font, text_color=theme.TEXT).grid(
                row=r, column=0, sticky="w", padx=(6, 10), pady=6
            )

        # UI theme
        add_label("UI theme", row)
        self.vars["theme"] = tk.StringVar(value=theme.theme_label(settings.theme))
        ctk.CTkComboBox(
            form,
            variable=self.vars["theme"],
            values=[data["label"] for data in theme.THEMES.values()],
            state="readonly",
            **combo_style,
        ).grid(row=row, column=1, sticky="ew", pady=6, padx=(0, 6))
        row += 1

        # Download preset
        add_label("Download preset", row)
        self.vars["preset"] = tk.StringVar(value=preset_label(getattr(settings, "preset", CUSTOM_PRESET)))
        ctk.CTkComboBox(
            form,
            variable=self.vars["preset"],
            values=[data["label"] for data in PRESETS.values()],
            state="readonly",
            **combo_style,
        ).grid(row=row, column=1, sticky="ew", pady=6, padx=(0, 6))
        row += 1

        # Download folder
        add_label("Download folder", row)
        self.vars["download_dir"] = tk.StringVar(value=settings.download_dir)
        folder_row = ctk.CTkFrame(form, fg_color="transparent")
        folder_row.grid(row=row, column=1, sticky="ew", pady=6, padx=(0, 6))
        ctk.CTkEntry(folder_row, textvariable=self.vars["download_dir"], **entry_style).pack(
            side="left", fill="x", expand=True
        )
        small_button(folder_row, "Browse...", self._browse_folder).pack(side="left", padx=(6, 0))
        row += 1

        # Last container
        add_label("Default container", row)
        self.vars["last_container"] = tk.StringVar(value=settings.last_container)
        ctk.CTkComboBox(
            form,
            variable=self.vars["last_container"],
            values=MULTI_CONTAINERS,
            state="readonly",
            **combo_style,
        ).grid(row=row, column=1, sticky="ew", pady=6, padx=(0, 6))
        row += 1

        # Last quality
        add_label("Default quality", row)
        self.vars["last_quality"] = tk.StringVar()
        quality_names = [QUALITY_DISPLAY[p] for p in QUALITY_ORDER]
        for pref in QUALITY_ORDER:
            if pref.value == settings.last_quality:
                self.vars["last_quality"].set(QUALITY_DISPLAY[pref])
                break
        ctk.CTkComboBox(
            form,
            variable=self.vars["last_quality"],
            values=quality_names,
            state="readonly",
            **combo_style,
        ).grid(row=row, column=1, sticky="ew", pady=6, padx=(0, 6))
        row += 1

        # Filename template
        add_label("File name template", row)
        self.vars["file_name_template"] = tk.StringVar(value=settings.file_name_template)
        ctk.CTkEntry(form, textvariable=self.vars["file_name_template"], **entry_style).grid(
            row=row, column=1, sticky="ew", pady=6, padx=(0, 6)
        )
        row += 1
        ctk.CTkLabel(
            form,
            text="Tokens: $title, $author, $id, $num, $numc, $uploadDate",
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=10),
            text_color=theme.MUTED,
        ).grid(row=row, column=1, sticky="w", pady=(0, 4), padx=(0, 6))
        row += 1

        # Parallel limit
        add_label("Parallel limit (1-10)", row)
        self.vars["parallel_limit"] = tk.StringVar(value=str(settings.parallel_limit))
        ctk.CTkEntry(form, textvariable=self.vars["parallel_limit"], width=70, **entry_style).grid(
            row=row, column=1, sticky="w", pady=6, padx=(0, 6)
        )
        row += 1

        def add_check(label: str, key: str) -> None:
            nonlocal row
            self.vars[key] = tk.BooleanVar(value=bool(getattr(settings, key)))
            ctk.CTkCheckBox(
                form,
                text=label,
                variable=self.vars[key],
                checkbox_width=20,
                checkbox_height=20,
                corner_radius=5,
                border_width=2,
                fg_color=theme.ACCENT,
                hover_color=theme.ACCENT_HOVER,
                text_color=theme.TEXT,
                font=label_font,
            ).grid(row=row, column=0, columnspan=2, sticky="w", padx=6, pady=5)
            row += 1

        add_check("Skip existing files (multi-download)", "skip_existing_files")
        add_check("Inject subtitles", "inject_subtitles")
        add_check("Inject media tags and cover", "inject_tags")
        add_check("Inject alternative language audio (not in v1)", "inject_language_audio")

        # FFmpeg path
        add_label("FFmpeg path", row)
        self.vars["ffmpeg_path"] = tk.StringVar(value=settings.ffmpeg_path or "")
        ff_row = ctk.CTkFrame(form, fg_color="transparent")
        ff_row.grid(row=row, column=1, sticky="ew", pady=6, padx=(0, 6))
        ctk.CTkEntry(ff_row, textvariable=self.vars["ffmpeg_path"], **entry_style).pack(
            side="left", fill="x", expand=True
        )
        small_button(ff_row, "Browse...", self._browse_ffmpeg).pack(side="left", padx=(6, 0))
        small_button(ff_row, "Reset", lambda: self.vars["ffmpeg_path"].set("")).pack(
            side="left", padx=(6, 0)
        )
        row += 1

        # Cookies
        add_label("Cookies file", row)
        self.vars["cookies_file"] = tk.StringVar(value=settings.cookies_file or "")
        ck_row = ctk.CTkFrame(form, fg_color="transparent")
        ck_row.grid(row=row, column=1, sticky="ew", pady=6, padx=(0, 6))
        ctk.CTkEntry(ck_row, textvariable=self.vars["cookies_file"], **entry_style).pack(
            side="left", fill="x", expand=True
        )
        small_button(ck_row, "Browse...", self._browse_cookies).pack(side="left", padx=(6, 0))
        small_button(ck_row, "Clear", lambda: self.vars["cookies_file"].set("")).pack(
            side="left", padx=(6, 0)
        )
        row += 1

        ctk.CTkLabel(
            form,
            text="Empty FFmpeg path = auto-detect. Cookies file is a Netscape cookies.txt export.",
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=10),
            text_color=theme.MUTED,
            wraplength=380,
            justify="left",
        ).grid(row=row, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 6))

        ctk.CTkButton(
            outer,
            text="CLOSE",
            command=self._apply,
            height=38,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=13, weight="bold"),
        ).pack(fill="x", padx=16, pady=(0, 14))
        self.protocol("WM_DELETE_WINDOW", self._apply)
        self.bind("<Escape>", lambda _e: self._apply())

    def _browse_folder(self) -> None:
        path = filedialog.askdirectory(parent=self, initialdir=self.vars["download_dir"].get() or None)
        if path:
            self.vars["download_dir"].set(path)

    def _browse_ffmpeg(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Select FFmpeg executable",
            filetypes=[("FFmpeg executable", "*.exe"), ("All files", "*.*")],
        )
        if path:
            self.vars["ffmpeg_path"].set(path)

    def _browse_cookies(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Select cookies.txt",
            filetypes=[("Cookies file", "*.txt"), ("All files", "*.*")],
        )
        if path:
            self.vars["cookies_file"].set(path)

    def _apply(self) -> None:
        s = self.settings
        s.theme = theme.theme_by_label(self.vars["theme"].get())
        s.preset = preset_by_label(self.vars["preset"].get())
        preset = PRESETS.get(s.preset, PRESETS[CUSTOM_PRESET])
        if preset.get("container"):
            self.vars["last_container"].set(preset["container"])
        if preset.get("quality"):
            for pref in QUALITY_ORDER:
                if pref.value == preset["quality"]:
                    self.vars["last_quality"].set(QUALITY_DISPLAY[pref])
                    break
        if preset.get("subtitles") is not None:
            self.vars["inject_subtitles"].set(bool(preset["subtitles"]))
        s.download_dir = self.vars["download_dir"].get().strip() or s.download_dir
        s.last_container = self.vars["last_container"].get()
        quality_name = self.vars["last_quality"].get()
        for pref in QUALITY_ORDER:
            if QUALITY_DISPLAY[pref] == quality_name:
                s.last_quality = pref.value
                break
        s.file_name_template = self.vars["file_name_template"].get().strip() or "$title"
        try:
            s.parallel_limit = int(self.vars["parallel_limit"].get())
        except ValueError:
            s.parallel_limit = 2
        s.skip_existing_files = bool(self.vars["skip_existing_files"].get())
        s.inject_subtitles = bool(self.vars["inject_subtitles"].get())
        s.inject_tags = bool(self.vars["inject_tags"].get())
        s.inject_language_audio = bool(self.vars["inject_language_audio"].get())
        s.ffmpeg_path = self.vars["ffmpeg_path"].get().strip() or None
        s.cookies_file = self.vars["cookies_file"].get().strip() or None
        s.normalize()
        if self.on_save:
            self.on_save()
        self.destroy()
