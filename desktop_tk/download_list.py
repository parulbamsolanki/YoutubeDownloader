"""Scrollable download list with a progress bar under each file name."""

from __future__ import annotations

import os
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable, Optional

from core.models import DownloadJob, JobStatus
from core.ui_theme import format_eta, format_speed
from . import theme
from .strings import S

THUMB_W = 56
THUMB_H = 42
# The progress bar is as tall as the thumbnail.
PROGRESS_H = THUMB_H

# Row colors come from the active theme (theme.LIST_BG / theme.LIST_SELECTED_BG).

# Pastel fills keep the dark text on the bar easy to read.
BAR_FILL = {
    JobStatus.ENQUEUED: "#cfd6dd",
    JobStatus.STARTED: "#8fbdf0",
    JobStatus.COMPLETED: "#9bd6a8",
    JobStatus.CANCELED: "#efd39a",
    JobStatus.FAILED: "#eda3a0",
}

TEXT_FG = "#1a1a1a"


class ProgressBar(tk.Canvas):
    """A flat progress bar with the file name on the left and the percent on the right."""

    def __init__(self, parent, row_bg: str, name: str):
        super().__init__(
            parent,
            height=PROGRESS_H,
            highlightthickness=0,
            bd=0,
            bg=row_bg,
        )
        self._row_bg = row_bg
        self._full_name = name
        self._target = 0.0
        self._shown = 0.0
        self._right_text = ""
        self._extra = ""
        self._status = JobStatus.ENQUEUED
        self._fill = BAR_FILL[JobStatus.ENQUEUED]
        self._active = False
        self._animating = False
        self._font = tkfont.Font(family="Segoe UI", size=10, weight="bold")
        self.bind("<Configure>", lambda _e: self._draw())

    def set_row_bg(self, color: str) -> None:
        if color != self._row_bg:
            self._row_bg = color
            self.configure(bg=color)

    def set_progress(
        self, fraction: float, right_text: str, status: JobStatus, extra: str = ""
    ) -> None:
        fraction = max(0.0, min(1.0, float(fraction or 0.0)))
        self._target = fraction
        self._right_text = right_text
        self._extra = extra
        self._status = status
        self._fill = BAR_FILL.get(status, BAR_FILL[JobStatus.STARTED])
        self._active = status != JobStatus.ENQUEUED
        if status == JobStatus.STARTED and self._target >= self._shown:
            # Glide toward the new value so the bar moves smoothly.
            if not self._animating:
                self._animating = True
                self.after(30, self._tick)
        else:
            # Done, canceled, failed, or a restart: jump to the exact value.
            self._shown = fraction
            self._animating = False
            self._draw()

    def _tick(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if not self._animating:
            return
        diff = self._target - self._shown
        if abs(diff) < 0.002:
            self._shown = self._target
            self._animating = False
        else:
            self._shown += diff * 0.18
            self.after(30, self._tick)
        self._draw()

    def _fit_name(self, available: int) -> str:
        text = self._full_name
        if available <= 0:
            return ""
        if self._font.measure(text) <= available:
            return text
        while len(text) > 1 and self._font.measure(text + "…") > available:
            text = text[:-1]
        return text + "…"

    def _draw(self) -> None:
        self.delete("all")
        width = self.winfo_width()
        if width < 4:
            return
        height = PROGRESS_H
        fraction = self._shown
        right_text = self._right_text
        if self._status == JobStatus.STARTED:
            right_text = f"{fraction * 100:.1f}%"
            if self._extra:
                right_text = f"{right_text}  {self._extra}"
        self.create_rectangle(0, 0, width - 1, height - 1, fill="#e9ecef", outline="#c5c9ce")
        fill_width = int((width - 2) * fraction)
        if self._active and fill_width > 1:
            self.create_rectangle(1, 1, 1 + fill_width, height - 1, fill=self._fill, outline="")

        pad = 8
        right_w = self._font.measure(right_text) if right_text else 0
        name_available = width - pad * 2 - right_w - (pad if right_w else 0)
        name = self._fit_name(max(0, name_available))
        if name:
            self.create_text(
                pad,
                height // 2 + 1,
                text=name,
                anchor="w",
                font=self._font,
                fill=TEXT_FG,
            )
        if right_text:
            self.create_text(
                width - pad,
                height // 2 + 1,
                text=right_text,
                anchor="e",
                font=self._font,
                fill=TEXT_FG,
            )


class DownloadRow(tk.Frame):
    """One download: thumbnail on the left, progress bar with name and percent on the right."""

    def __init__(
        self,
        parent,
        job: DownloadJob,
        on_click: Callable[[int], None],
        on_activate: Callable[[int], None],
        on_context: Callable[[tk.Event, int], None],
        on_open: Callable[[int], None],
        on_wheel: Callable[[tk.Event], None],
    ):
        super().__init__(parent, bg=theme.LIST_BG, padx=6, pady=4)
        self.job_id = job.id
        name = os.path.basename(job.file_path) or job.video.title or "video"
        self._bg = theme.LIST_BG
        self._on_open = on_open

        # Thumbnail holder with a fixed size.
        self.thumb_holder = tk.Frame(self, width=THUMB_W, height=THUMB_H, bg="#222222")
        self.thumb_holder.pack(side="left", anchor="n")
        self.thumb_holder.pack_propagate(False)
        self.thumb = tk.Label(
            self.thumb_holder, bg="#222222", fg="#888888", text="", bd=0, highlightthickness=0
        )
        self.thumb.pack(fill="both", expand=True)

        # Open button: shown only when the download is complete.
        self.open_btn = tk.Button(
            self,
            text="▶ Open",
            command=lambda: self._on_open(self.job_id),
            bg=theme.LIST_BG,
            fg=theme.ACCENT,
            activebackground=theme.LIST_SELECTED_BG,
            activeforeground=theme.ACCENT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=8,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 10, "bold"),
            takefocus=0,
        )

        self.bar = ProgressBar(self, theme.LIST_BG, name)
        self.bar.pack(side="left", fill="x", expand=True, padx=(10, 0))

        self._children = (
            self,
            self.thumb_holder,
            self.thumb,
            self.bar,
        )
        for widget in self._children:
            widget.bind("<Button-1>", lambda _e: on_click(self.job_id))
            widget.bind("<Double-1>", lambda _e: on_activate(self.job_id))
            widget.bind("<Button-3>", lambda e: on_context(e, self.job_id))
            widget.bind("<MouseWheel>", on_wheel)
            widget.bind("<Button-4>", on_wheel)
            widget.bind("<Button-5>", on_wheel)

        self._open_visible = False
        self.update_job(job)

    def set_background(self, color: str) -> None:
        if color == self._bg:
            return
        self._bg = color
        for widget in self._children:
            if widget is self.bar:
                widget.set_row_bg(color)
            else:
                widget.configure(bg=color)
        self.open_btn.configure(bg=color)

    def set_thumb(self, photo) -> None:
        self.thumb.configure(image=photo, text="")

    def _set_open_visible(self, visible: bool) -> None:
        if visible == self._open_visible:
            return
        self._open_visible = visible
        if visible:
            self.open_btn.pack(side="right", padx=(8, 0))
        else:
            self.open_btn.pack_forget()

    def update_job(self, job: DownloadJob) -> None:
        status = job.status
        self._set_open_visible(status == JobStatus.COMPLETED)
        progress = max(0.0, min(1.0, float(job.progress or 0.0)))
        if status == JobStatus.ENQUEUED:
            self.bar.set_progress(0.0, S["status_enqueued"], status)
        elif status == JobStatus.STARTED:
            speed_text = format_speed(job.speed)
            eta_text = format_eta(job.eta)
            if speed_text == "—" and eta_text == "—":
                extra = "—"
            else:
                extra = f"{speed_text}  {eta_text}"
            self.bar.set_progress(progress, "", status, extra=extra)
        elif status == JobStatus.COMPLETED:
            self.bar.set_progress(1.0, S["status_completed"], status)
        elif status == JobStatus.CANCELED:
            self.bar.set_progress(progress, S["status_canceled"], status)
        else:
            self.bar.set_progress(progress, S["status_failed"], status)


class DownloadList(ttk.Frame):
    """A scrollable list of DownloadRow widgets."""

    def __init__(
        self,
        parent,
        on_activate: Callable[[int], None],
        on_context: Callable[[tk.Event, int], None],
        on_open: Callable[[int], None],
        on_delete: Callable[[], None],
    ):
        super().__init__(parent)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, highlightthickness=0, bg=theme.LIST_BG, takefocus=1)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar.grid(row=0, column=1, sticky="ns")

        self.inner = tk.Frame(self.canvas, bg=theme.LIST_BG)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", self._on_wheel)
        self.canvas.bind("<Button-5>", self._on_wheel)
        self.canvas.bind("<Delete>", lambda _e: on_delete())

        self.rows: dict[int, DownloadRow] = {}
        self.selected_id: Optional[int] = None

        self._on_activate = on_activate
        self._on_context = on_context
        self._on_open = on_open

    # ---------- Scrolling ----------

    def _on_inner_configure(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)

    def _on_wheel(self, event) -> None:
        delta = getattr(event, "delta", 0) or 0
        if delta:
            steps = -int(delta / 120) or (-1 if delta > 0 else 1)
        elif getattr(event, "num", 0) == 4:
            steps = -1
        elif getattr(event, "num", 0) == 5:
            steps = 1
        else:
            return
        self.canvas.yview_scroll(steps, "units")

    # ---------- Rows ----------

    def add_row(self, job: DownloadJob) -> DownloadRow:
        row = DownloadRow(
            self.inner,
            job,
            on_click=self._on_row_click,
            on_activate=self._on_activate,
            on_context=self._on_row_context,
            on_open=self._on_open,
            on_wheel=self._on_wheel,
        )
        row.pack(side="top", fill="x")
        self.rows[job.id] = row
        self._refresh_row_bg(job.id)
        return row

    def update_job(self, job: DownloadJob) -> None:
        row = self.rows.get(job.id)
        if row is not None:
            row.update_job(job)

    def set_thumb(self, job_id: int, photo) -> None:
        row = self.rows.get(job_id)
        if row is not None:
            row.set_thumb(photo)

    def remove_row(self, job_id: int) -> None:
        row = self.rows.pop(job_id, None)
        if row is not None:
            row.destroy()
        if self.selected_id == job_id:
            self.selected_id = None

    # ---------- Selection ----------

    def _refresh_row_bg(self, job_id: int) -> None:
        row = self.rows.get(job_id)
        if row is None:
            return
        row.set_background(theme.LIST_SELECTED_BG if job_id == self.selected_id else theme.LIST_BG)

    def _on_row_click(self, job_id: int) -> None:
        previous = self.selected_id
        self.selected_id = job_id
        self.canvas.focus_set()
        if previous is not None and previous != job_id:
            self._refresh_row_bg(previous)
        self._refresh_row_bg(job_id)

    def _on_row_context(self, event, job_id: int) -> None:
        self._on_row_click(job_id)
        self._on_context(event, job_id)
