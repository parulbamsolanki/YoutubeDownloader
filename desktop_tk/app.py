from __future__ import annotations

import io
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core.downloader import get_options_for_url
from core.ffmpeg import download_ffmpeg, find_ffmpeg
from core.log import get_logger, setup_logging
from core.models import (
    DownloadJob,
    JobStatus,
    QueryResult,
)
from core.presets import CUSTOM_PRESET, PRESETS
from core.queue import DownloadManager
from core.queue_store import (
    load_jobs,
    option_from_dict,
    queue_path,
    save_jobs,
    video_from_dict,
)
from core.resolver import QueryResolver, ResolveError
from core.settings import Settings, default_settings_path
from core.updater import check_for_update, enable_local_update, install_update
from .dialogs.cookies import CookiesDialog
from .dialogs.multiple import MultipleDialog
from .dialogs.settings import SettingsDialog
from .dialogs.single import SingleDialog
from .download_list import DownloadList
from .hidden import creation_flags, hide_console_windows
from .strings import S
from . import theme


class App(ctk.CTk):
    def __init__(self, settings: Settings):
        theme.apply_theme(getattr(settings, "theme", theme.DEFAULT_THEME) or theme.DEFAULT_THEME)
        super().__init__()
        self.settings = settings
        self.title(f"{S['app_title']} v0.1.0")
        self.geometry("820x660")
        self.minsize(640, 440)
        self.configure(fg_color=theme.BG)
        theme.set_window_icon(self)

        self.manager = DownloadManager(settings)
        self.ui_queue: "queue.Queue[tuple]" = queue.Queue()
        self.jobs: dict[int, DownloadJob] = {}
        self._thumbs: dict[int, object] = {}
        self._thumb_loading: set[int] = set()
        self._busy = False
        self._has_placeholder = False
        self._closing = False

        self._build_ui()
        self._center_window()
        self._setup_dnd()
        self._setup_shortcuts()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll)
        self.after(200, self._check_ffmpeg)
        self.after(1500, self._check_ytdlp_update)
        self.after(100, self._restore_queue)

    # ---------- window placement ----------

    def _work_area(self) -> tuple[int, int, int, int]:
        # Usable screen area (left, top, width, height), without the taskbar.
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                rect = wintypes.RECT()
                if ctypes.windll.user32.SystemParametersInfoW(
                    0x0030, 0, ctypes.byref(rect), 0
                ):
                    return (
                        rect.left,
                        rect.top,
                        rect.right - rect.left,
                        rect.bottom - rect.top,
                    )
            except Exception:
                pass
        return 0, 0, self.winfo_screenwidth(), self.winfo_screenheight()

    def _center_window(self) -> None:
        left, top, work_w, work_h = self._work_area()
        width = min(820, work_w)
        height = min(660, work_h)
        x = left + max(0, (work_w - width) // 2)
        y = top + max(0, (work_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    # ---------- UI building ----------

    def _build_ui(self) -> None:
        # Header: logo, title, top buttons
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(12, 6))
        header.columnconfigure(1, weight=1)

        logo = theme.logo_ctk_image(40)
        if logo is not None:
            self.logo_label = ctk.CTkLabel(header, text="", image=logo)
            self.logo_label.grid(row=0, column=0, padx=(0, 10), sticky="w")

        title_wrap = ctk.CTkFrame(header, fg_color="transparent")
        title_wrap.grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(
            title_wrap,
            text=S["app_title"],
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=20, weight="bold"),
            text_color=theme.TEXT,
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_wrap,
            text="Paste links or import a .txt file",
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            text_color=theme.MUTED,
        ).pack(anchor="w")

        self.browse_btn = ctk.CTkButton(
            header,
            text=S["import_txt"],
            command=self._on_browse_txt,
            width=110,
            height=34,
            corner_radius=8,
            fg_color=theme.BTN_DARK,
            hover_color=theme.BTN_DARK_HOVER,
            text_color=theme.BTN_DARK_TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12, weight="bold"),
        )
        self.browse_btn.grid(row=0, column=2, padx=(6, 0))
        ctk.CTkButton(
            header,
            text=S["cookies"],
            command=self._show_cookies,
            width=90,
            height=34,
            corner_radius=8,
            fg_color=theme.BTN_DARK,
            hover_color=theme.BTN_DARK_HOVER,
            text_color=theme.BTN_DARK_TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12, weight="bold"),
        ).grid(row=0, column=3, padx=(6, 0))
        ctk.CTkButton(
            header,
            text=S["settings"],
            command=self._show_settings,
            width=90,
            height=34,
            corner_radius=8,
            fg_color=theme.BTN_DARK,
            hover_color=theme.BTN_DARK_HOVER,
            text_color=theme.BTN_DARK_TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12, weight="bold"),
        ).grid(row=0, column=4, padx=(6, 0))

        # Link input card
        input_card = ctk.CTkFrame(self, fg_color=theme.CARD, corner_radius=12)
        input_card.pack(fill="x", padx=14, pady=(4, 6))
        input_card.columnconfigure(0, weight=1)

        self.query_text = ctk.CTkTextbox(
            input_card,
            height=78,
            wrap="word",
            corner_radius=8,
            border_width=1,
            border_color=theme.BORDER,
            fg_color=theme.FIELD,
            text_color=theme.TEXT,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=13),
        )
        self.query_text.grid(row=0, column=0, sticky="ew", padx=(12, 8), pady=12)
        self.query_text.bind("<FocusIn>", self._on_query_focus_in)
        self.query_text.bind("<FocusOut>", self._on_query_focus_out)
        self.query_text.bind("<Return>", self._on_query_return)
        self.query_text.bind("<Shift-Return>", self._on_query_shift_return)
        self.query_text.bind("<Button-3>", self._show_query_menu)
        self._show_placeholder()

        self.process_btn = ctk.CTkButton(
            input_card,
            text=S["process"],
            command=self._on_process,
            width=84,
            height=44,
            corner_radius=10,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=14, weight="bold"),
        )
        self.process_btn.grid(row=0, column=1, padx=(0, 12), pady=12)

        # Right-click menu for the link input box
        self.query_menu = tk.Menu(
            self,
            tearoff=0,
            bg=theme.CARD,
            fg=theme.TEXT,
            activebackground=theme.ACCENT,
            activeforeground="#ffffff",
            bd=0,
        )
        self.query_menu.add_command(label="Cut", command=self._cut_query)
        self.query_menu.add_command(label="Copy", command=self._copy_query)
        self.query_menu.add_command(label="Paste", command=self._paste_query)
        self.query_menu.add_separator()
        self.query_menu.add_command(label="Select all", command=self._select_all_query)

        self.progress = ctk.CTkProgressBar(
            self,
            height=6,
            corner_radius=4,
            fg_color=theme.BAR_BG,
            progress_color=theme.ACCENT,
        )
        self.progress.pack(fill="x", padx=14, pady=(0, 4))
        self.progress.set(0)

        # Body
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=(4, 6))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)

        self.empty_frame = ctk.CTkFrame(body, fg_color=theme.CARD, corner_radius=12)
        self.empty_frame.grid(row=0, column=0, sticky="nsew")
        ctk.CTkLabel(
            self.empty_frame, text="▶", font=ctk.CTkFont(size=56), text_color=theme.EMPTY_ICON
        ).pack(pady=(50, 10))
        ctk.CTkLabel(
            self.empty_frame,
            text=S["empty_title"],
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=15, weight="bold"),
            text_color=theme.TEXT,
            wraplength=480,
            justify="center",
        ).pack()
        ctk.CTkLabel(
            self.empty_frame,
            text=S["empty_hint"],
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            text_color=theme.MUTED,
            wraplength=480,
            justify="center",
        ).pack(pady=(8, 0))

        self.tree_frame = ctk.CTkFrame(body, fg_color=theme.CARD, corner_radius=12)
        self.tree_frame.grid(row=0, column=0, sticky="nsew")
        self.tree_frame.rowconfigure(0, weight=1)
        self.tree_frame.columnconfigure(0, weight=1)

        self.list = DownloadList(
            self.tree_frame,
            on_activate=self._on_row_double_click,
            on_context=self._on_row_right_click,
            on_open=self._open_job,
            on_delete=self._remove_selected,
        )
        self.list.grid(row=0, column=0, sticky="nsew", padx=2, pady=2)

        # Context menu
        self.context_menu = tk.Menu(self, tearoff=0)
        self.context_menu.add_command(label=S["ctx_cancel"], command=self._cancel_selected)
        self.context_menu.add_command(label=S["ctx_restart"], command=self._restart_selected)
        self.context_menu.add_separator()
        self.context_menu.add_command(label=S["ctx_open"], command=self._open_selected)
        self.context_menu.add_command(label=S["ctx_show"], command=self._show_selected_in_folder)
        self.context_menu.add_command(label=S["ctx_copy_error"], command=self._copy_error_selected)
        self.context_menu.add_command(label=S["ctx_remove"], command=self._remove_selected)
        self.context_menu.add_separator()
        self.context_menu.add_command(label=S["ctx_remove_successful"], command=self._remove_successful)
        self.context_menu.add_command(label=S["ctx_remove_inactive"], command=self._remove_inactive)
        self.context_menu.add_command(label=S["ctx_restart_failed"], command=self._restart_failed)
        self.context_menu.add_command(label=S["ctx_cancel_all"], command=self._cancel_all)

        self.tree_frame.grid_remove()

        # Action bar
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=14, pady=(0, 4))
        for text, command in (
            (S["btn_cancel"], self._cancel_selected),
            (S["btn_restart"], self._restart_selected),
            (S["btn_open"], self._open_selected),
            (S["btn_show"], self._show_selected_in_folder),
            (S["btn_remove"], self._remove_selected),
        ):
            ctk.CTkButton(
                actions,
                text=text,
                command=command,
                height=32,
                corner_radius=8,
                fg_color=theme.BTN_DARK,
                hover_color=theme.BTN_DARK_HOVER,
                text_color=theme.BTN_DARK_TEXT,
                font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
            ).pack(side="left", padx=(0, 6))

        # Status bar
        self.status_var = tk.StringVar(value="")
        ctk.CTkLabel(
            self,
            textvariable=self.status_var,
            height=24,
            anchor="w",
            text_color=theme.MUTED,
            font=ctk.CTkFont(family=theme.FONT_FAMILY, size=12),
        ).pack(fill="x", padx=16, pady=(0, 8))

    # ---------- Drag and drop ----------

    def _setup_dnd(self) -> None:
        try:
            import types

            import tkinterdnd2

            wrapper = tkinterdnd2.TkinterDnD.DnDWrapper
            tkinterdnd2.TkinterDnD.require(self)
            # CTk root is a tk.Tk, not a BaseWidget, so attach the DnD helpers.
            for name in ("_substitute_dnd", "_dnd_bind", "dnd_bind", "drop_target_register"):
                if not hasattr(self, name):
                    setattr(self, name, types.MethodType(getattr(wrapper, name), self))
            self.drop_target_register("DND_Files", "DND_Text")
            self.dnd_bind("<<Drop>>", self._on_drop)
        except Exception:
            pass

    def _on_drop(self, event):
        data = getattr(event, "data", "") or ""
        try:
            tokens = list(self.tk.splitlist(data))
        except Exception:
            tokens = [data]
        links: list[str] = []
        files = 0
        for token in tokens:
            token = token.strip()
            if not token:
                continue
            if token.startswith("http://") or token.startswith("https://"):
                links.append(token)
                continue
            path = token.strip("{}")
            if os.path.isfile(path) and path.lower().endswith(".txt"):
                try:
                    with open(path, "r", encoding="utf-8", errors="ignore") as handle:
                        links.extend(line.strip() for line in handle if line.strip())
                    files += 1
                except OSError as exc:
                    messagebox.showerror(S["error_title"], str(exc), parent=self)
                continue
            # Plain text that is not a URL or a file: use it as a line.
            if "://" in token or token.startswith("?"):
                links.append(token)
        if links:
            self._append_links(links)
            if files:
                self._notice(f"Dropped {files} file(s): added {len(links)} link(s).")
            else:
                self._notice(f"Added {len(links)} dropped link(s).")
        return getattr(event, "action", None) or "copy"

    # ---------- Keyboard shortcuts ----------

    def _setup_shortcuts(self) -> None:
        self.bind("<F5>", lambda _e: self._restart_failed())
        self.bind("<Control-l>", self._focus_query)
        self.bind("<Control-L>", self._focus_query)

    def _focus_query(self, _event=None):
        self.query_text.focus_set()
        return "break"

    # ---------- Link input helpers ----------

    def _append_links(self, lines: list[str]) -> None:
        """Add link lines to the link box. One link per line."""
        if not lines:
            return
        self._clear_placeholder()
        existing = self.query_text.get("1.0", "end").strip()
        if existing:
            self.query_text.insert("end", "\n" + "\n".join(lines))
        else:
            self.query_text.insert("1.0", "\n".join(lines))
        self.query_text.configure(text_color=theme.TEXT)

    def _show_placeholder(self) -> None:
        if self.query_text.get("1.0", "end").strip():
            return
        self.query_text.configure(text_color=theme.PLACEHOLDER)
        self.query_text.insert("1.0", S["query_placeholder"])
        self._has_placeholder = True

    def _clear_placeholder(self) -> None:
        if self._has_placeholder:
            self.query_text.delete("1.0", "end")
            self._has_placeholder = False
        self.query_text.configure(text_color=theme.TEXT)

    def _on_query_focus_in(self, _event=None) -> None:
        self._clear_placeholder()

    def _on_query_focus_out(self, _event=None) -> None:
        self._show_placeholder()

    def _on_query_return(self, _event=None):
        self._on_process()
        return "break"

    def _on_query_shift_return(self, _event=None):
        self._clear_placeholder()
        self.query_text.insert("insert", "\n")
        return "break"

    def _show_query_menu(self, event) -> None:
        try:
            self.query_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.query_menu.grab_release()

    def _cut_query(self) -> None:
        self._clear_placeholder()
        try:
            text = self.query_text._textbox.get("sel.first", "sel.last")  # type: ignore[attr-defined]
        except tk.TclError:
            return
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.query_text.delete("sel.first", "sel.last")

    def _copy_query(self) -> None:
        if self._has_placeholder:
            return
        try:
            text = self.query_text._textbox.get("sel.first", "sel.last")  # type: ignore[attr-defined]
        except tk.TclError:
            return
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)

    def _paste_query(self) -> None:
        try:
            text = self.clipboard_get()
        except tk.TclError:
            return
        if not text:
            return
        self._clear_placeholder()
        self.query_text.insert("insert", text)
        self.query_text.focus_set()

    def _select_all_query(self) -> None:
        if self._has_placeholder:
            return
        self.query_text.focus_set()
        self.query_text._textbox.tag_add("sel", "1.0", "end-1c")  # type: ignore[attr-defined]

    def _on_browse_txt(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Import links from a .txt file",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as handle:
                lines = [line.strip() for line in handle if line.strip()]
        except OSError as exc:
            messagebox.showerror(S["error_title"], str(exc), parent=self)
            return
        if not lines:
            messagebox.showinfo(S["nothing_title"], "The file has no links.", parent=self)
            return
        self._append_links(lines)
        self._notice(f"Imported {len(lines)} link(s) from {os.path.basename(path)}.")

    # ---------- Busy and progress ----------

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        self.process_btn.configure(state="disabled" if busy else "normal")
        if busy:
            self.progress.configure(mode="indeterminate")
            self.progress.start()
            if message:
                self.status_var.set(message)
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate")
            self.progress.set(0)

    def _notice(self, text: str) -> None:
        self.status_var.set(text)

    # ---------- Resolve flow ----------

    def _on_process(self) -> None:
        if self._busy:
            return
        if self._has_placeholder:
            return
        text = self.query_text.get("1.0", "end").strip()
        if not text:
            return
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return
        self._set_busy(True, S["resolving"])
        threading.Thread(target=self._resolve_worker, args=(lines,), daemon=True).start()

    def _resolve_worker(self, lines: list[str]) -> None:
        resolver = QueryResolver(cookies_file=self.settings.cookies_file or None)
        results: list[QueryResult] = []
        notices: list[str] = []
        for line in lines:
            try:
                results.append(resolver.resolve(line))
            except ResolveError as exc:
                if len(lines) > 1:
                    notices.append(f"{line}: {exc}")
                else:
                    self.ui_queue.put(("resolve_error", str(exc)))
                    self.ui_queue.put(("resolve_finished", None))
                    return
            except Exception as exc:
                self.ui_queue.put(("resolve_error", str(exc)))
                self.ui_queue.put(("resolve_finished", None))
                return
        for notice in notices:
            self.ui_queue.put(("notice", notice))

        if not results:
            self.ui_queue.put(("resolve_finished", None))
            return

        aggregated = QueryResult.aggregate(results)
        if not aggregated.videos:
            self.ui_queue.put(("nothing", None))
            self.ui_queue.put(("resolve_finished", None))
            return

        if len(aggregated.videos) == 1:
            video = aggregated.videos[0]
            try:
                video_info, options = get_options_for_url(video.url, self.settings.cookies_file or None)
            except Exception:
                video_info, options = video, []
            self.ui_queue.put(("single", (video_info, options)))
        else:
            self.ui_queue.put(("multi", aggregated))
        self.ui_queue.put(("resolve_finished", None))

    def _handle_ui_event(self, kind: str, payload) -> None:
        if kind == "notice":
            self._notice(payload)
        elif kind == "resolve_finished":
            self._set_busy(False)
        elif kind == "resolve_error":
            self._set_busy(False)
            get_logger().warning("Resolve error: %s", payload)
            messagebox.showerror(S["error_title"], payload, parent=self)
        elif kind == "nothing":
            messagebox.showinfo(S["nothing_title"], S["nothing_message"], parent=self)
        elif kind == "single":
            video, options = payload
            default_container = self.settings.last_container
            preset = PRESETS.get(getattr(self.settings, "preset", CUSTOM_PRESET), PRESETS[CUSTOM_PRESET])
            if preset.get("container"):
                default_container = preset["container"]
            dialog = SingleDialog(
                self, video, options, self.settings.file_name_template, default_container
            )
            dialog.wait_window()
            if dialog.result:
                spec = dialog.result
                self.settings.last_container = spec["container"]
                self.settings.save()
                self._submit_spec(spec)
                self.query_text.delete("1.0", "end")
                self._has_placeholder = False
                self._show_placeholder()
        elif kind == "multi":
            dialog = MultipleDialog(self, payload, self.settings)
            dialog.wait_window()
            if dialog.result:
                for spec in dialog.result:
                    self._submit_spec(spec)
                self.settings.save()
                self.query_text.delete("1.0", "end")
                self._has_placeholder = False
                self._show_placeholder()
        elif kind == "thumb":
            job_id, image = payload
            try:
                from PIL import ImageTk

                photo = ImageTk.PhotoImage(image)
                self._thumbs[job_id] = photo
                self.list.set_thumb(job_id, photo)
            except Exception:
                pass
        elif kind == "ffmpeg_done":
            path, error = payload
            if error:
                get_logger().warning("FFmpeg download failed: %s", error)
                messagebox.showerror(S["error_title"], S["ffmpeg_failed"].format(error), parent=self)
            else:
                self.settings.ffmpeg_path = path
                self.settings.save()
                self._notice(S["ffmpeg_downloaded"])
        elif kind == "ytdlp_check":
            current, latest, newer = payload
            if not newer or not latest:
                return
            get_logger().info("yt-dlp update found: current=%s latest=%s", current, latest)
            self._notice(f"Updating yt-dlp to {latest}...")
            threading.Thread(
                target=self._ytdlp_update_worker, args=(latest,), daemon=True
            ).start()
        elif kind == "ytdlp_updated":
            ok, detail = payload
            if ok:
                self._notice(
                    f"yt-dlp {detail} installed. Restart the app to use the new version."
                )
            else:
                get_logger().warning("yt-dlp update failed: %s", detail)
                self._notice("yt-dlp update failed. See the log file.")

    def _submit_spec(self, spec: dict) -> None:
        self.manager.submit(
            video=spec["video"],
            container=spec["container"],
            file_path=spec["file_path"],
            quality_pref=spec.get("quality_pref", "highest"),
            option=spec.get("option"),
        )

    # ---------- Manager events ----------

    def _handle_manager_event(self, kind: str, payload) -> None:
        if kind == "added":
            job: DownloadJob = payload
            self.jobs[job.id] = job
            self._ensure_table_visible()
            self.list.add_row(job)
            self._load_thumb(job)
        elif kind == "progress":
            job = payload
            if job.status == JobStatus.STARTED:
                self.list.update_job(job)
        elif kind == "status":
            self.list.update_job(payload)
        elif kind == "removed":
            job_id = payload
            self.list.remove_row(job_id)
            self.jobs.pop(job_id, None)
            self._thumbs.pop(job_id, None)
            self._thumb_loading.discard(job_id)
            if not self.jobs:
                self._show_empty_state()
        if kind in ("added", "status", "removed"):
            self._save_queue()

    def _ensure_table_visible(self) -> None:
        self.empty_frame.grid_remove()
        self.tree_frame.grid()

    def _show_empty_state(self) -> None:
        self.tree_frame.grid_remove()
        self.empty_frame.grid()

    def _load_thumb(self, job: DownloadJob) -> None:
        url = job.video.thumbnail_url
        if not url or job.id in self._thumb_loading or job.id in self._thumbs:
            return
        self._thumb_loading.add(job.id)

        def worker() -> None:
            try:
                import requests
                from PIL import Image

                response = requests.get(url, timeout=10)
                if response.ok:
                    image = Image.open(io.BytesIO(response.content)).convert("RGB")
                    image.thumbnail((56, 42))
                    self.ui_queue.put(("thumb", (job.id, image)))
            except Exception:
                pass
            finally:
                self._thumb_loading.discard(job.id)

        threading.Thread(target=worker, daemon=True).start()

    # ---------- Saved queue ----------

    def _queue_path(self) -> str:
        return queue_path(default_settings_path())

    def _save_queue(self) -> None:
        jobs = []
        for job_id in self.manager.job_ids:
            job = self.manager.get_job(job_id)
            if job is not None:
                jobs.append(job)
        save_jobs(jobs, self._queue_path())

    def _restore_queue(self) -> None:
        if self._closing:
            return
        items = load_jobs(self._queue_path())
        if not items:
            return
        restored = 0
        for item in items:
            video = video_from_dict(item.get("video") or {})
            if video is None:
                continue
            option = option_from_dict(item.get("option"))
            job = self.manager.restore_job(
                video=video,
                container=item.get("container") or "mp4",
                file_path=item.get("file_path") or "",
                quality_pref=item.get("quality_pref") or "highest",
                option=option,
                status=item.get("status") or "enqueued",
                progress=float(item.get("progress") or 0.0),
                error=item.get("error"),
            )
            if job is not None:
                restored += 1
        if restored:
            self._notice(f"Restored {restored} item(s) from the last session.")

    # ---------- Polling ----------

    def _poll(self) -> None:
        if self._closing:
            return
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                self._handle_ui_event(kind, payload)
        except queue.Empty:
            pass
        try:
            while True:
                kind, payload = self.manager.events.get_nowait()
                self._handle_manager_event(kind, payload)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    # ---------- Row actions ----------

    def _selected_job_id(self) -> int | None:
        return self.list.selected_id

    def _require_selected(self) -> int | None:
        job_id = self._selected_job_id()
        if job_id is None:
            self._notice("Select a download first.")
        return job_id

    def _on_row_double_click(self, job_id: int) -> None:
        job = self.manager.get_job(job_id)
        if job is None:
            return
        if job.status == JobStatus.FAILED:
            messagebox.showerror(S["error_title"], job.error or "Unknown error", parent=self)
        elif job.status == JobStatus.COMPLETED:
            self._open_path(job.file_path)

    def _open_job(self, job_id: int) -> None:
        job = self.manager.get_job(job_id)
        if job is None or job.status != JobStatus.COMPLETED:
            return
        self._open_path(job.file_path)

    def _on_row_right_click(self, event, _job_id: int) -> None:
        try:
            self.context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.context_menu.grab_release()

    def _cancel_selected(self) -> None:
        job_id = self._require_selected()
        if job_id is not None:
            self.manager.cancel(job_id)

    def _restart_selected(self) -> None:
        job_id = self._require_selected()
        if job_id is not None:
            job = self.manager.get_job(job_id)
            if job is not None and job.status in (JobStatus.FAILED, JobStatus.CANCELED):
                self.manager.restart(job_id)
            elif job is not None and job.status == JobStatus.COMPLETED:
                self._notice("This download is already complete.")

    def _open_selected(self) -> None:
        job_id = self._require_selected()
        if job_id is None:
            return
        job = self.manager.get_job(job_id)
        if job is None:
            return
        if job.status != JobStatus.COMPLETED:
            self._notice("Only completed downloads can be opened.")
            return
        self._open_path(job.file_path)

    def _show_selected_in_folder(self) -> None:
        job_id = self._require_selected()
        if job_id is None:
            return
        job = self.manager.get_job(job_id)
        if job is None:
            return
        if not os.path.exists(job.file_path):
            self._notice("File not found.")
            return
        try:
            if os.name == "nt":
                subprocess.Popen(
                    ["explorer", "/select,", os.path.normpath(job.file_path)],
                    creationflags=creation_flags(),
                )
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", job.file_path])
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(os.path.abspath(job.file_path))])
        except Exception as exc:
            messagebox.showerror(S["error_title"], str(exc), parent=self)

    def _copy_error_selected(self) -> None:
        job_id = self._require_selected()
        if job_id is None:
            return
        job = self.manager.get_job(job_id)
        if job is None or not job.error:
            self._notice("No error message for this download.")
            return
        self.clipboard_clear()
        self.clipboard_append(job.error)
        self._notice("Error message copied.")

    def _remove_selected(self) -> None:
        job_id = self._require_selected()
        if job_id is not None:
            self.manager.remove(job_id)

    def _remove_successful(self) -> None:
        ids = [i for i in self.manager.job_ids if (self.manager.get_job(i) and self.manager.get_job(i).status == JobStatus.COMPLETED)]
        self.manager.remove_many(ids)

    def _remove_inactive(self) -> None:
        inactive = {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELED}
        ids = [i for i in self.manager.job_ids if (self.manager.get_job(i) and self.manager.get_job(i).status in inactive)]
        self.manager.remove_many(ids)

    def _restart_failed(self) -> None:
        for job_id in list(self.manager.job_ids):
            job = self.manager.get_job(job_id)
            if job is not None and job.status == JobStatus.FAILED:
                self.manager.restart(job_id)

    def _cancel_all(self) -> None:
        self.manager.cancel_all()

    def _open_path(self, path: str) -> None:
        if not os.path.exists(path):
            self._notice("File not found.")
            return
        try:
            if os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            messagebox.showerror(S["error_title"], str(exc), parent=self)

    # ---------- Dialogs ----------

    def _show_settings(self) -> None:
        previous_theme = self.settings.theme
        dialog = SettingsDialog(self, self.settings, on_save=self._save_settings)
        dialog.wait_window()
        if self.settings.theme != previous_theme:
            self._rebuild_ui()

    def _rebuild_ui(self) -> None:
        """Rebuild the window with the new theme and keep the download list."""
        theme.apply_theme(self.settings.theme)
        self.configure(fg_color=theme.BG)
        for child in self.winfo_children():
            child.destroy()
        self._has_placeholder = False
        self._build_ui()
        if self.jobs:
            self._ensure_table_visible()
            for job in self.jobs.values():
                self.list.add_row(job)
                if job.id in self._thumbs:
                    self.list.set_thumb(job.id, self._thumbs[job.id])

    def _show_cookies(self) -> None:
        dialog = CookiesDialog(self, self.settings, on_save=self._save_settings)
        dialog.wait_window()

    def _save_settings(self) -> None:
        self.settings.save()

    # ---------- FFmpeg ----------

    def _check_ytdlp_update(self) -> None:
        if self._closing:
            return

        def worker() -> None:
            current, latest, newer = check_for_update()
            self.ui_queue.put(("ytdlp_check", (current, latest, newer)))

        threading.Thread(target=worker, daemon=True).start()

    def _ytdlp_update_worker(self, latest: str) -> None:
        ok, detail = install_update(latest)
        self.ui_queue.put(("ytdlp_updated", (ok, detail)))
    def _check_ffmpeg(self) -> None:
        if find_ffmpeg(self.settings.ffmpeg_path):
            return
        if messagebox.askyesno(S["ffmpeg_missing_title"], S["ffmpeg_missing_message"], parent=self):
            self._notice(S["ffmpeg_downloading"])

            def worker() -> None:
                if getattr(sys, "frozen", False):
                    destination = os.path.dirname(os.path.abspath(sys.executable))
                else:
                    destination = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                try:
                    path = download_ffmpeg(destination)
                    self.ui_queue.put(("ffmpeg_done", (path, None)))
                except Exception as exc:
                    self.ui_queue.put(("ffmpeg_done", (None, str(exc))))

            threading.Thread(target=worker, daemon=True).start()
        else:
            self._notice("FFmpeg not found. Set its path in Settings before downloading merged formats.")

    # ---------- Shutdown ----------

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            self._save_queue()
        except Exception:
            pass
        try:
            self.manager.shutdown()
        except Exception:
            pass
        try:
            self.settings.save()
        except Exception:
            pass
        self.destroy()


def main() -> None:
    hide_console_windows()
    log = get_logger()
    log_file = setup_logging()
    enable_local_update()
    try:
        from yt_dlp.version import __version__ as ytdlp_version
    except Exception:
        ytdlp_version = "unknown"
    log.info("App start: frozen=%s python=%s yt-dlp=%s log=%s", getattr(sys, "frozen", False), sys.version.split()[0], ytdlp_version, log_file)

    def log_uncaught(exc_type, exc, tb):
        log.error("Uncaught error", exc_info=(exc_type, exc, tb))

    sys.excepthook = log_uncaught
    settings = Settings.load()
    app = App(settings)
    app.mainloop()
