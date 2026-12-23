from __future__ import annotations

import io
import os
import queue
import threading
from tkinter import filedialog
from typing import Optional

import customtkinter as ctk

from core import naming
from core.models import DownloadOption, VideoInfo
from core.ui_theme import format_duration
from .. import theme
from ..strings import S


class SingleDialog(ctk.CTkToplevel):
    """Dialog for one video: metadata, format choice, save path."""

    def __init__(
        self,
        parent,
        video: VideoInfo,
        options: list[DownloadOption],
        template: str,
        last_container: str,
    ):
        super().__init__(parent)
        self.title("Download video")
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)
        self.configure(fg_color=theme.BG)
        self.result: Optional[dict] = None
        self.video = video
        self.options = options
        self.template = template
        self._photo = None
        self._ui_queue: "queue.Queue[tuple]" = queue.Queue()
        self._closed = False

        body = ctk.CTkFrame(self, fg_color=theme.CARD, corner_radius=14)
        body.pack(fill="both", expand=True, padx=12, pady=12)

        ctk.CTkLabel(
            body,
            text=video.title,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=16, weight="bold"),
            text_color=theme.TEXT,
            wraplength=440,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(14, 2))

        meta = f"{video.author or 'Unknown author'}   •   {format_duration(video.duration)}"
        ctk.CTkLabel(
            body,
            text=meta,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            text_color=theme.MUTED,
        ).pack(anchor="w", padx=16, pady=(0, 10))

        self.thumb_label = ctk.CTkLabel(
            body,
            text="No preview",
            width=440,
            height=248,
            fg_color="#222222",
            text_color="#888888",
            corner_radius=10,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
        )
        self.thumb_label.pack(padx=16)

        ctk.CTkLabel(
            body,
            text="Format",
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12, weight="bold"),
            text_color=theme.TEXT,
        ).pack(anchor="w", padx=16, pady=(12, 4))
        self.option_map = [o.display() for o in options] or ["No formats found"]
        self.combo = ctk.CTkComboBox(
            body,
            values=self.option_map,
            state="readonly",
            width=460,
            height=34,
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
        self.combo.pack(anchor="w", padx=16, fill="x")
        if options:
            index = next((i for i, o in enumerate(options) if o.container == last_container), 0)
            self.combo.set(self.option_map[index])
        else:
            self.combo.set(self.option_map[0])

        buttons = ctk.CTkFrame(body, fg_color="transparent")
        buttons.pack(fill="x", padx=16, pady=(16, 14))
        self.download_btn = ctk.CTkButton(
            buttons,
            text="DOWNLOAD",
            command=self._confirm,
            state="normal" if options else "disabled",
            width=120,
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

        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self._load_thumbnail()
        self.after(100, self._poll)
        self.bind("<Return>", lambda _e: self._confirm())
        self.bind("<Escape>", lambda _e: self._cancel())
        self.focus_set()

    def _load_thumbnail(self) -> None:
        url = self.video.thumbnail_url
        if not url:
            return

        def worker() -> None:
            try:
                import requests
                from PIL import Image

                response = requests.get(url, timeout=10)
                if response.ok and not self._closed:
                    image = Image.open(io.BytesIO(response.content)).convert("RGB")
                    self._ui_queue.put(("thumb", image))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _poll(self) -> None:
        if self._closed:
            return
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "thumb":
                    width, height = 440, 248
                    image = payload.copy()
                    image.thumbnail((width, height))
                    self._photo = ctk.CTkImage(light_image=image, dark_image=image, size=image.size)
                    self.thumb_label.configure(image=self._photo, text="")
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _cancel(self) -> None:
        self._closed = True
        self.destroy()

    def _confirm(self) -> None:
        if not self.options:
            return
        value = self.combo.get()
        try:
            index = self.option_map.index(value)
        except ValueError:
            index = 0
        if index < 0 or index >= len(self.options):
            index = 0
        option = self.options[index]
        container = option.container
        initial = naming.apply(self.template, self.video, container)
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Save video",
            defaultextension=f".{container}",
            initialfile=initial,
            filetypes=[(f"{container} file", f"*.{container}"), ("All files", "*.*")],
        )
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += f".{container}"
        try:
            naming.reserve_file(path)
        except OSError as exc:
            from tkinter import messagebox

            messagebox.showerror(S["error_title"], str(exc), parent=self)
            return
        self.result = {
            "video": self.video,
            "option": option,
            "container": container,
            "file_path": path,
        }
        self._closed = True
        self.destroy()
