"""KivyMD mobile UI for YoutubeDownloader.

Uses the shared ``core`` package for resolve, options, queue, naming, and
downloads. The colors, theme names, layout, and status text match the desktop
Tkinter app as closely as a phone screen allows.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from typing import Any, Optional

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.graphics import Color, Line, Rectangle, RoundedRectangle
from kivy.graphics.texture import Texture
from kivy.metrics import dp, sp
from kivy.properties import ListProperty, NumericProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex
from kivymd.app import MDApp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDFlatButton, MDIconButton
from kivymd.uix.card import MDCard
from kivymd.uix.dialog import MDDialog
from kivymd.uix.label import MDLabel
from kivymd.uix.menu import MDDropdownMenu
from kivymd.uix.progressbar import MDProgressBar
from kivymd.uix.selectioncontrol import MDCheckbox
from kivymd.uix.textfield import MDTextFieldRect

from core import naming
from core.downloader import DownloadError, get_options_for_url
from core.ffmpeg import (
    ffmpeg_env,
    ffmpeg_probe,
    ffmpeg_works,
    find_ffmpeg,
    set_ffmpeg_ld_library_path,
)
from core.log import get_logger, setup_logging
from core.options import needs_ffmpeg
from core.models import (
    AUDIO_CONTAINERS,
    MULTI_CONTAINERS,
    QUALITY_DISPLAY,
    QUALITY_ORDER,
    DownloadJob,
    DownloadOption,
    JobStatus,
    QualityPreference,
    QueryKind,
    QueryResult,
    VideoInfo,
)
from core.presets import CUSTOM_PRESET, PRESETS, preset_by_label, preset_label
from core.queue import DownloadManager
from core.queue_store import load_jobs, option_from_dict, save_jobs, video_from_dict
from core.resolver import QueryResolver, ResolveError, classify_query
from core.settings import Settings
from core.strings import S
from core.unicode_fonts import available_script_fonts, format_kivy_markup, primary_script_font
from core.ui_theme import (
    DEFAULT_THEME,
    THEMES,
    format_duration,
    format_eta,
    format_speed,
    palette,
    theme_by_label,
    theme_label,
)

IS_ANDROID = "ANDROID_ARGUMENT" in os.environ or "ANDROID_ROOT" in os.environ

ANDROID_PUBLIC_DOWNLOADS = "/storage/emulated/0/Download"
# Only these FFmpeg libs are linked into the isolated LD_LIBRARY_PATH dir so
# the app's OpenSSL 3 libcrypto.so/libssl.so never shadow Android's BoringSSL
# system libraries when FFmpeg loads libmediandk.so/libcamera2ndk.so.
_ANDROID_FFMPEG_LIBS = (
    "libavcodec.so",
    "libavdevice.so",
    "libavfilter.so",
    "libavformat.so",
    "libavutil.so",
    "libswresample.so",
    "libswscale.so",
    "libshine.so",
)
ANDROID_MIME = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
}

BAR_FILL = {
    JobStatus.ENQUEUED: "#cfd6dd",
    JobStatus.STARTED: "#8fbdf0",
    JobStatus.COMPLETED: "#9bd6a8",
    JobStatus.CANCELED: "#efd39a",
    JobStatus.FAILED: "#eda3a0",
}


def C(value: str, alpha: float = 1.0) -> list[float]:
    """Turn a hex color from the shared palette into RGBA floats."""
    rgba = list(get_color_from_hex(value))
    rgba[3] = alpha
    return rgba


def _asset_path(name: str) -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "assets", name),
        os.path.join(here, "data", name),
        os.path.join(os.path.dirname(here), "assets", name),
    ]
    if getattr(sys, "_MEIPASS", None):
        candidates.append(os.path.join(sys._MEIPASS, "assets", name))
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ""


class ThumbBox(BoxLayout):
    """Dark thumbnail holder that loads its image in a background thread.

    AsyncImage can fail silently on Android with TLS errors. Loading the
    bytes with requests (which uses certifi) works on phones and on desktop.
    """

    _cache: dict[str, str] = {}
    _cache_lock = threading.Lock()

    def __init__(self, url: str = "", **kwargs):
        super().__init__(orientation="horizontal", **kwargs)
        with self.canvas.before:
            Color(0.133, 0.133, 0.133, 1)
            self._rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._update_rect, size=self._update_rect)
        self._url = (url or "").strip()
        self.image = Image(fit_mode="contain")
        self.add_widget(self.image)
        if self._url:
            self._load(self._url)

    def _load(self, url: str) -> None:
        with self._cache_lock:
            path = self._cache.get(url)
        if path and os.path.isfile(path):
            Clock.schedule_once(lambda _dt: self._show(path), 0)
            return

        def worker() -> None:
            try:
                import hashlib
                import tempfile

                import requests

                response = requests.get(
                    url,
                    timeout=12,
                    headers={"User-Agent": "Mozilla/5.0 (Linux; Android 13)"},
                )
                response.raise_for_status()
                data = response.content
            except Exception:
                return
            if not data:
                return
            content_type = (response.headers.get("content-type") or "").lower()
            if "png" in content_type or url.lower().endswith(".png"):
                ext = ".png"
            elif "webp" in content_type or url.lower().endswith(".webp"):
                ext = ".webp"
            else:
                ext = ".jpg"
            try:
                folder = os.path.join(tempfile.gettempdir(), "ytdlp_thumbs")
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, hashlib.sha1(url.encode("utf-8")).hexdigest() + ext)
                if not os.path.isfile(path):
                    with open(path, "wb") as handle:
                        handle.write(data)
            except OSError:
                return
            with self._cache_lock:
                if len(self._cache) > 120:
                    self._cache.clear()
                self._cache[url] = path
            Clock.schedule_once(lambda _dt: self._show(path), 0)

        threading.Thread(target=worker, daemon=True).start()

    def _show(self, path: str) -> None:
        try:
            self.image.source = path
        except Exception:
            pass

    def _update_rect(self, *_args) -> None:
        self._rect.pos = self.pos
        self._rect.size = self.size


class JobBar(Widget):
    """Progress bar with the file name inside on the left and status on the right."""

    fraction = NumericProperty(0.0)
    fill_color = ListProperty([0.81, 0.84, 0.87, 1.0])
    name_text = StringProperty("")
    right_text = StringProperty("")

    def __init__(self, **kwargs):
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(42))
        super().__init__(**kwargs)
        with self.canvas:
            Color(0.914, 0.925, 0.937, 1)  # #e9ecef
            self._bg_rect = Rectangle(pos=self.pos, size=self.size)
            Color(0.773, 0.788, 0.808, 1)  # #c5c9ce
            self._border = Line(points=[], width=1)
            self._fill_color = Color(*self.fill_color)
            self._fill_rect = Rectangle(pos=self.pos, size=(0, 0))

        self._name_label = Label(
            text="",
            color=(0.102, 0.102, 0.102, 1),
            font_size=sp(12),
            bold=True,
            markup=True,
            halign="left",
            valign="middle",
            shorten=True,
            shorten_from="right",
        )
        self._right_label = Label(
            text="",
            color=(0.102, 0.102, 0.102, 1),
            font_size=sp(11),
            bold=True,
            halign="right",
            valign="middle",
        )
        self.add_widget(self._right_label)
        self.add_widget(self._name_label)
        for prop in ("fraction", "fill_color", "name_text", "right_text", "pos", "size"):
            self.bind(**{prop: self._apply})
        self._apply()

    def _apply(self, *_args) -> None:
        if not hasattr(self, "_bg_rect"):
            return
        self._bg_rect.pos = self.pos
        self._bg_rect.size = self.size
        x, y, w, h = self.x, self.y, self.width, self.height
        self._border.points = [x, y, x + w, y, x + w, y + h, x, y + h, x, y]
        self._fill_color.rgba = self.fill_color
        frac = max(0.0, min(1.0, float(self.fraction or 0.0)))
        self._fill_rect.pos = (x + 1, y + 1)
        self._fill_rect.size = (max(0.0, (w - 2) * frac), max(0.0, h - 2))

        pad = dp(8)
        right = self._right_label
        right.text = self.right_text or ""
        right.text_size = (None, None)
        right.texture_update()
        rw = right.texture_size[0] if right.text else 0
        rw = min(rw, max(0.0, w - pad * 2))
        right.size = (rw, h)
        right.text_size = (rw, h)
        right.pos = (x + w - pad - rw, y)

        avail = max(0.0, w - pad * 2 - rw - (pad if rw else 0))
        name = self._name_label
        name.text = format_kivy_markup(self.name_text or "", bold=True)
        name.size = (avail, h)
        name.text_size = (avail, h)
        name.pos = (x + pad, y)


class JobRow(BoxLayout):
    """One download row: thumbnail, progress bar with name, and Open button."""

    def __init__(self, app: "MobileDownloaderApp", job: DownloadJob, **kwargs):
        super().__init__(
            orientation="horizontal",
            size_hint_y=None,
            height=dp(58),
            padding=[dp(4), dp(6)],
            spacing=dp(6),
            **kwargs,
        )
        self.app = app
        self.job = job
        self._selected = False
        with self.canvas.before:
            self._bg_color = Color(*app._c("LIST_BG"))
            self._bg_rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._update_bg, size=self._update_bg)

        self.thumb = ThumbBox(
            url=job.video.thumbnail_url or "",
            size_hint=(None, None),
            size=(dp(52), dp(40)),
            pos_hint={"center_y": 0.5},
        )
        self.add_widget(self.thumb)

        name = os.path.basename(job.file_path) or job.video.title or "video"
        self.bar = JobBar(size_hint=(1, None), height=dp(40), pos_hint={"center_y": 0.5}, name_text=name)
        self.add_widget(self.bar)

        self.open_btn = MDFlatButton(
            text="Open",
            size_hint=(None, None),
            height=dp(40),
            width=0,
            font_size=sp(11),
            md_bg_color=app._c("CARD", 0),
            theme_text_color="Custom",
            text_color=app._c("ACCENT"),
        )
        self.open_btn.bind(on_release=lambda *_: app._open_job(self.job.id))
        self.add_widget(self.open_btn)
        self.update_job(job)

    def _update_bg(self, *_args) -> None:
        self._bg_rect.pos = self.pos
        self._bg_rect.size = self.size

    def set_selected(self, selected: bool) -> None:
        if selected == self._selected:
            return
        self._selected = selected
        self._bg_color.rgba = self.app._c("LIST_SELECTED_BG" if selected else "LIST_BG")

    def update_job(self, job: DownloadJob) -> None:
        self.job = job
        status = job.status
        progress = max(0.0, min(1.0, float(job.progress or 0.0)))
        fraction = progress
        right_text = ""
        extra = ""
        if status == JobStatus.ENQUEUED:
            fraction = 0.0
            right_text = S["status_enqueued"]
        elif status == JobStatus.STARTED:
            right_text = f"{progress * 100:.1f}%"
            speed_text = format_speed(job.speed)
            eta_text = format_eta(job.eta)
            extra = "—" if speed_text == "—" and eta_text == "—" else f"{speed_text}  {eta_text}"
        elif status == JobStatus.COMPLETED:
            fraction = 1.0
            right_text = S["status_completed"]
        elif status == JobStatus.CANCELED:
            right_text = S["status_canceled"]
        else:
            right_text = S["status_failed"]
        if extra:
            right_text = f"{right_text}  {extra}"
        self.bar.fraction = fraction
        self.bar.right_text = right_text
        self.bar.fill_color = C(BAR_FILL.get(status, BAR_FILL[JobStatus.STARTED]))

        completed = status == JobStatus.COMPLETED
        self.open_btn.width = dp(50) if completed else 0
        self.open_btn.opacity = 1.0 if completed else 0.0
        self.open_btn.disabled = not completed

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            on_open = self.open_btn.width > 0 and self.open_btn.collide_point(*touch.pos)
            if not on_open:
                self.app._on_row_tap(self.job.id)
        return super().on_touch_down(touch)


class FormatDialog(MDDialog):
    """Choose one format and download a single video."""

    def __init__(self, app: "MobileDownloaderApp", video: VideoInfo, options: list[DownloadOption],
                 template: str, default_container: str, note: str = "", **kwargs):
        self.app = app
        self.video = video
        self.options = options
        self.template = template
        self.selected_index = 0
        if options:
            self.selected_index = next(
                (i for i, o in enumerate(options) if o.container == default_container), 0
            )
        self._menu: Optional[MDDropdownMenu] = None

        content = MDBoxLayout(
            orientation="vertical",
            spacing=dp(6),
            size_hint_y=None,
            adaptive_height=True,
        )

        content.add_widget(app._wrap_label(video.title, size=15, bold=True, color="TEXT", halign="left"))
        meta = f"{video.author or 'Unknown author'}   •   {format_duration(video.duration)}"
        content.add_widget(app._plain_label(meta, size=11, color="MUTED"))
        if note:
            content.add_widget(app._wrap_label(note, size=10, color="MUTED", halign="left"))

        preview = ThumbBox(
            url=video.thumbnail_url or "",
            size_hint_y=None,
            height=dp(150),
            padding=[dp(2)],
        )
        content.add_widget(preview)

        content.add_widget(app._plain_label("Format", size=12, bold=True, color="TEXT", height=dp(22)))
        first_text = options[self.selected_index].display() if options else "No formats found"
        self.option_btn = MDFlatButton(
            text=first_text,
            size_hint_y=None,
            height=dp(42),
            font_size=sp(12),
            md_bg_color=app._c("FIELD"),
            theme_text_color="Custom",
            text_color=app._c("TEXT"),
        )
        self.option_btn.bind(on_release=self._open_formats)
        content.add_widget(self.option_btn)

        buttons = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44), spacing=dp(8))
        buttons.add_widget(Widget())
        cancel = app._button("CANCEL", self._cancel, bg="BTN_DARK", fg="BTN_DARK_TEXT", width=dp(92), height=dp(42))
        self.download_btn = app._button(
            "DOWNLOAD", self._confirm, bg="ACCENT", fg="#ffffff", width=dp(112), height=dp(42)
        )
        if not options:
            self.download_btn.disabled = True
        buttons.add_widget(cancel)
        buttons.add_widget(self.download_btn)
        content.add_widget(buttons)

        super().__init__(
            type="custom",
            title="Download video",
            content_cls=content,
            buttons=[],
            auto_dismiss=False,
            md_bg_color=app._c("CARD"),
            radius=[dp(14), dp(14), dp(14), dp(14)],
            **kwargs,
        )

    def _open_formats(self, *_args) -> None:
        if not self.options:
            return
        items = [
            {
                "viewclass": "OneLineListItem",
                "text": option.display(),
                "on_release": (lambda i=i: self._pick_format(i)),
            }
            for i, option in enumerate(self.options)
        ]
        self._menu = MDDropdownMenu(
            caller=self.option_btn,
            items=items,
            width_mult=8,
            max_height=dp(260),
        )
        self._menu.open()

    def _pick_format(self, index: int) -> None:
        if self._menu:
            self._menu.dismiss()
        self.selected_index = index
        self.option_btn.text = self.options[index].display()

    def _cancel(self, *_args) -> None:
        self.dismiss()

    def _confirm(self, *_args) -> None:
        if not self.options:
            return
        option = self.options[self.selected_index]
        container = option.container
        app = self.app
        name = naming.apply(self.template, self.video, container)
        work_dir = app._work_dir()
        try:
            os.makedirs(work_dir, exist_ok=True)
        except OSError as exc:
            app._show_message(S["error_title"], str(exc))
            return
        path = naming.unique_path(os.path.join(work_dir, name))
        try:
            naming.reserve_file(path)
        except OSError as exc:
            app._show_message(S["error_title"], str(exc))
            return
        app.settings.last_container = container
        app.settings.save(app.settings_path)
        app.dismiss_dialog()
        app._submit_spec(
            {
                "video": self.video,
                "option": option,
                "container": container,
                "file_path": path,
            }
        )
        app._clear_query()


class MultipleDialog(MDDialog):
    """Choose videos, quality, and container for playlists, channels, and searches."""

    PAGE = 50

    def __init__(self, app: "MobileDownloaderApp", result: QueryResult, **kwargs):
        self.app = app
        self.result = result
        self.settings = app.settings
        self._checks: list[tuple[VideoInfo, MDCheckbox]] = []
        self._shown = 0
        self._menu: Optional[MDDropdownMenu] = None
        allowed_containers = app._platform_containers()
        self.container = (
            self.settings.last_container if self.settings.last_container in allowed_containers else "mp4"
        )
        self.quality = QualityPreference.HIGHEST
        for pref in QUALITY_ORDER:
            if pref.value == self.settings.last_quality:
                self.quality = pref
                break

        content = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None, height=dp(560))

        content.add_widget(app._wrap_label(result.title, size=15, bold=True, color="TEXT", halign="left"))

        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        self.check_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(1))
        self.check_box.bind(minimum_height=self.check_box.setter("height"))
        self.scroll.add_widget(self.check_box)
        content.add_widget(self.scroll)

        self.preselect = result.kind not in (QueryKind.SEARCH, QueryKind.AGGREGATE)
        self._add_page()

        select_row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(40), spacing=dp(6))
        select_row.add_widget(
            app._button("Select all", self._select_all, bg="BTN_DARK", fg="BTN_DARK_TEXT", width=dp(94), height=dp(38))
        )
        select_row.add_widget(
            app._button("Deselect all", self._deselect_all, bg="BTN_DARK", fg="BTN_DARK_TEXT", width=dp(104), height=dp(38))
        )
        self.more_btn = app._button(
            "Load more", self._add_page, bg="BTN_DARK", fg="BTN_DARK_TEXT", width=dp(94), height=dp(38)
        )
        if len(result.videos) <= self.PAGE:
            self.more_btn.width = 0
            self.more_btn.opacity = 0
            self.more_btn.disabled = True
        select_row.add_widget(Widget())
        select_row.add_widget(self.more_btn)
        content.add_widget(select_row)

        # Container and quality
        pref_row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(64), spacing=dp(8))
        left = BoxLayout(orientation="vertical", spacing=dp(2))
        left.add_widget(app._plain_label("Container", size=11, color="MUTED", height=dp(18)))
        self.container_btn = MDFlatButton(
            text=self.container,
            size_hint_y=None,
            height=dp(40),
            font_size=sp(12),
            md_bg_color=app._c("FIELD"),
            theme_text_color="Custom",
            text_color=app._c("TEXT"),
        )
        self.container_btn.bind(on_release=self._open_containers)
        left.add_widget(self.container_btn)
        pref_row.add_widget(left)

        right = BoxLayout(orientation="vertical", spacing=dp(2))
        right.add_widget(app._plain_label("Video quality", size=11, color="MUTED", height=dp(18)))
        self.quality_btn = MDFlatButton(
            text=QUALITY_DISPLAY[self.quality],
            size_hint_y=None,
            height=dp(40),
            font_size=sp(12),
            md_bg_color=app._c("FIELD"),
            theme_text_color="Custom",
            text_color=app._c("TEXT"),
        )
        self.quality_btn.bind(on_release=self._open_qualities)
        right.add_widget(self.quality_btn)
        pref_row.add_widget(right)
        content.add_widget(pref_row)

        content.add_widget(app._plain_label("Save to folder", size=11, color="MUTED", height=dp(18)))
        self.folder_field = app._input(self.settings.download_dir, height=dp(40))
        content.add_widget(self.folder_field)

        buttons = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44), spacing=dp(8))
        buttons.add_widget(Widget())
        buttons.add_widget(
            app._button("CANCEL", self._cancel, bg="BTN_DARK", fg="BTN_DARK_TEXT", width=dp(92), height=dp(42))
        )
        self.download_btn = app._button(
            "DOWNLOAD (0)", self._confirm, bg="ACCENT", fg="#ffffff", width=dp(132), height=dp(42)
        )
        buttons.add_widget(self.download_btn)
        content.add_widget(buttons)

        super().__init__(
            type="custom",
            title="Download multiple videos",
            content_cls=content,
            buttons=[],
            auto_dismiss=False,
            md_bg_color=app._c("CARD"),
            radius=[dp(14), dp(14), dp(14), dp(14)],
            **kwargs,
        )
        self._on_container_change()
        self._update_count()

    def _add_page(self, *_args) -> None:
        end = min(len(self.result.videos), self._shown + self.PAGE)
        for video in self.result.videos[self._shown:end]:
            row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44), spacing=dp(2))
            cb = MDCheckbox(
                active=self.preselect,
                size_hint=(None, None),
                size=(dp(40), dp(40)),
                pos_hint={"center_y": 0.5},
                color_active=self.app._c("ACCENT"),
                color_inactive=self.app._c("MUTED"),
            )
            cb.bind(active=lambda *_a: self._update_count())
            text = f"{video.title}  —  {video.author}" if video.author else video.title
            lbl = Label(
                text=format_kivy_markup(text),
                color=self.app._c("TEXT"),
                font_size=sp(12),
                markup=True,
                halign="left",
                valign="middle",
                shorten=True,
                shorten_from="right",
            )
            lbl.bind(size=lambda o, s: setattr(o, "text_size", (max(0, s[0]), s[1])))
            row.add_widget(cb)
            row.add_widget(lbl)
            self.check_box.add_widget(row)
            self._checks.append((video, cb))
            self._shown += 1
        remaining = len(self.result.videos) - self._shown
        if hasattr(self, "more_btn"):
            self.more_btn.disabled = remaining <= 0
            self.more_btn.opacity = 1.0 if remaining > 0 else 0.0
            self.more_btn.width = dp(94) if remaining > 0 else 0

    def _select_all(self, *_args) -> None:
        for _video, cb in self._checks:
            cb.active = True
        self._update_count()

    def _deselect_all(self, *_args) -> None:
        for _video, cb in self._checks:
            cb.active = False
        self._update_count()

    def _selected(self) -> list[VideoInfo]:
        return [video for video, cb in self._checks if cb.active]

    def _update_count(self, *_args) -> None:
        count = len(self._selected())
        self.download_btn.text = f"DOWNLOAD ({count})"
        self.download_btn.disabled = count == 0

    def _open_containers(self, *_args) -> None:
        items = [
            {
                "viewclass": "OneLineListItem",
                "text": name,
                "on_release": (lambda n=name: self._pick_container(n)),
            }
            for name in self.app._platform_containers()
        ]
        self._menu = MDDropdownMenu(caller=self.container_btn, items=items, width_mult=5)
        self._menu.open()

    def _pick_container(self, name: str) -> None:
        if self._menu:
            self._menu.dismiss()
        self.container = name
        self.container_btn.text = name
        self._on_container_change()

    def _open_qualities(self, *_args) -> None:
        if self.container in AUDIO_CONTAINERS:
            return
        items = [
            {
                "viewclass": "OneLineListItem",
                "text": QUALITY_DISPLAY[pref],
                "on_release": (lambda p=pref: self._pick_quality(p)),
            }
            for pref in QUALITY_ORDER
        ]
        self._menu = MDDropdownMenu(
            caller=self.quality_btn, items=items, width_mult=6, max_height=dp(280)
        )
        self._menu.open()

    def _pick_quality(self, pref: QualityPreference) -> None:
        if self._menu:
            self._menu.dismiss()
        self.quality = pref
        self.quality_btn.text = QUALITY_DISPLAY[pref]

    def _on_container_change(self) -> None:
        audio = self.container in AUDIO_CONTAINERS
        self.quality_btn.disabled = audio
        self.quality_btn.opacity = 0.5 if audio else 1.0

    def _cancel(self, *_args) -> None:
        self.dismiss()

    def _confirm(self, *_args) -> None:
        selected = self._selected()
        if not selected:
            return
        app = self.app
        directory = self.folder_field.text.strip()
        if not directory:
            app._show_message(S["error_title"], "Choose a folder first.")
            return
        container = self.container if self.container in self.app._platform_containers() else "mp4"
        quality = self.quality
        work_dir = app._work_dir()
        try:
            os.makedirs(work_dir, exist_ok=True)
        except OSError as exc:
            app._show_message(S["error_title"], str(exc))
            return

        specs: list[dict[str, Any]] = []
        width = len(str(len(selected)))
        for index, video in enumerate(selected, start=1):
            number = str(index).zfill(width) if len(selected) > 1 else None
            name = naming.apply(app.settings.file_name_template, video, container, number)
            base_path = os.path.join(work_dir, name)
            if not IS_ANDROID and app.settings.skip_existing_files and os.path.exists(base_path):
                continue
            path = naming.unique_path(base_path)
            try:
                naming.reserve_file(path)
            except OSError as exc:
                app._show_message(S["error_title"], f"{path}\n{exc}")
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

        if IS_ANDROID:
            app.settings.download_dir = app._android_public_downloads()
        else:
            app.settings.download_dir = directory
        app.settings.last_container = container
        app.settings.last_quality = quality.value
        app.settings.save(app.settings_path)
        app.dismiss_dialog()

        if not specs:
            app._show_message(
                "Nothing to download",
                "All selected files already exist. Turn off 'Skip existing files' to download them again.",
            )
            app._clear_query()
            return
        for spec in specs:
            app._submit_spec(spec)
        app._clear_query()


class SettingsModal(ModalView):
    """Scrollable settings form using the same options and theme list as desktop."""

    def __init__(self, app: "MobileDownloaderApp", **kwargs):
        super().__init__(
            auto_dismiss=False,
            size_hint=(0.96, 0.96),
            background_color=(0, 0, 0, 0.55),
            **kwargs,
        )
        self.app = app
        self.s = app.settings
        self._menu: Optional[MDDropdownMenu] = None
        self.theme_key = self.s.theme if self.s.theme in THEMES else DEFAULT_THEME
        self.preset_key = getattr(self.s, "preset", CUSTOM_PRESET)
        if self.preset_key not in PRESETS:
            self.preset_key = CUSTOM_PRESET
        allowed_containers = app._platform_containers()
        self.container = self.s.last_container if self.s.last_container in allowed_containers else "mp4"
        self.quality = QualityPreference.HIGHEST
        for pref in QUALITY_ORDER:
            if pref.value == self.s.last_quality:
                self.quality = pref
                break

        card = MDCard(
            orientation="vertical",
            md_bg_color=app._c("BG"),
            radius=[dp(14), dp(14), dp(14), dp(14)],
            elevation=0,
            padding=[dp(12), dp(10)],
            spacing=dp(6),
        )
        self.add_widget(card)

        header = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(38))
        header.add_widget(app._plain_label(S["settings"], size=18, bold=True, color="TEXT", height=dp(36)))
        card.add_widget(header)

        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        form = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4), padding=[0, 0, dp(4), dp(6)])
        form.bind(minimum_height=form.setter("height"))
        scroll.add_widget(form)
        card.add_widget(scroll)

        def form_label(text: str, top: int = dp(4)) -> MDLabel:
            lbl = app._plain_label(text, size=12, color="TEXT", height=dp(20))
            lbl.padding = (0, top, 0, 0)
            return lbl

        # UI theme
        form.add_widget(form_label("UI theme"))
        self.theme_btn = app._field_button(theme_label(self.theme_key), self._open_themes)
        form.add_widget(self.theme_btn)

        # Preset
        form.add_widget(form_label("Download preset"))
        self.preset_btn = app._field_button(preset_label(self.preset_key), self._open_presets)
        form.add_widget(self.preset_btn)

        # Folder
        form.add_widget(form_label("Download folder"))
        self.folder_field = app._input(self.s.download_dir, hint="Download folder")
        form.add_widget(self.folder_field)

        # Container
        form.add_widget(form_label("Default container"))
        self.container_btn = app._field_button(self.container, self._open_containers)
        form.add_widget(self.container_btn)

        # Quality
        form.add_widget(form_label("Default quality"))
        self.quality_btn = app._field_button(QUALITY_DISPLAY[self.quality], self._open_qualities)
        form.add_widget(self.quality_btn)

        # Template
        form.add_widget(form_label("File name template"))
        self.template_field = app._input(self.s.file_name_template, hint="$title")
        form.add_widget(self.template_field)
        form.add_widget(
            app._plain_label(
                "Tokens: $title, $author, $id, $num, $numc, $uploadDate",
                size=10,
                color="MUTED",
                height=dp(18),
            )
        )

        # Parallel limit
        form.add_widget(form_label("Parallel limit (1-10)"))
        self.parallel_field = app._input(
            str(self.s.parallel_limit), hint="1-10", input_filter="int", height=dp(40)
        )
        form.add_widget(self.parallel_field)

        # Checkboxes
        self.checks: dict[str, MDCheckbox] = {}
        for label, key in (
            ("Skip existing files (multi-download)", "skip_existing_files"),
            ("Inject subtitles", "inject_subtitles"),
            ("Inject media tags and cover", "inject_tags"),
            ("Inject alternative language audio (not in v1)", "inject_language_audio"),
        ):
            row, cb = app._check_row(label, bool(getattr(self.s, key)))
            self.checks[key] = cb
            form.add_widget(row)

        # FFmpeg path
        form.add_widget(form_label("FFmpeg path"))
        self.ffmpeg_field = app._input(self.s.ffmpeg_path or "", hint="Empty = auto-detect")
        form.add_widget(self.ffmpeg_field)

        # Cookies
        form.add_widget(form_label("Cookies file"))
        self.cookies_field = app._input(self.s.cookies_file or "", hint="cookies.txt")
        form.add_widget(self.cookies_field)

        form.add_widget(
            app._wrap_label(
                "Empty FFmpeg path = auto-detect. Cookies file is a Netscape cookies.txt export.",
                size=10,
                color="MUTED",
                halign="left",
            )
        )

        close_btn = app._button("CLOSE", self._apply, bg="ACCENT", fg="#ffffff", height=dp(44))
        card.add_widget(close_btn)

        self.bind(on_open=lambda *_: Clock.schedule_once(self._after_open, 0))

    def _after_open(self, *_args) -> None:
        # Refresh the folder field after the modal gets its real size.
        self.folder_field.width = max(1, self.width)

    # ---------- Dropdowns ----------

    def _open_themes(self, *_args) -> None:
        items = [
            {
                "viewclass": "OneLineListItem",
                "text": data["label"],
                "on_release": (lambda k=key: self._pick_theme(k)),
            }
            for key, data in THEMES.items()
        ]
        self._menu = MDDropdownMenu(caller=self.theme_btn, items=items, width_mult=7, max_height=dp(300))
        self._menu.open()

    def _pick_theme(self, key: str) -> None:
        if self._menu:
            self._menu.dismiss()
        self.theme_key = key
        self.theme_btn.text = theme_label(key)

    def _open_presets(self, *_args) -> None:
        items = [
            {
                "viewclass": "OneLineListItem",
                "text": data["label"],
                "on_release": (lambda k=key: self._pick_preset(k)),
            }
            for key, data in PRESETS.items()
        ]
        self._menu = MDDropdownMenu(caller=self.preset_btn, items=items, width_mult=8, max_height=dp(300))
        self._menu.open()

    def _pick_preset(self, key: str) -> None:
        if self._menu:
            self._menu.dismiss()
        self.preset_key = key
        self.preset_btn.text = preset_label(key)

    def _open_containers(self, *_args) -> None:
        items = [
            {
                "viewclass": "OneLineListItem",
                "text": name,
                "on_release": (lambda n=name: self._pick_container(n)),
            }
            for name in self.app._platform_containers()
        ]
        self._menu = MDDropdownMenu(caller=self.container_btn, items=items, width_mult=5)
        self._menu.open()

    def _pick_container(self, name: str) -> None:
        if self._menu:
            self._menu.dismiss()
        self.container = name
        self.container_btn.text = name

    def _open_qualities(self, *_args) -> None:
        items = [
            {
                "viewclass": "OneLineListItem",
                "text": QUALITY_DISPLAY[pref],
                "on_release": (lambda p=pref: self._pick_quality(p)),
            }
            for pref in QUALITY_ORDER
        ]
        self._menu = MDDropdownMenu(caller=self.quality_btn, items=items, width_mult=6, max_height=dp(280))
        self._menu.open()

    def _pick_quality(self, pref: QualityPreference) -> None:
        if self._menu:
            self._menu.dismiss()
        self.quality = pref
        self.quality_btn.text = QUALITY_DISPLAY[pref]

    # ---------- Apply ----------

    def _apply(self, *_args) -> None:
        s = self.s
        preset = PRESETS.get(self.preset_key, PRESETS[CUSTOM_PRESET])
        if preset.get("container"):
            self.container = preset["container"]
        if preset.get("quality"):
            try:
                self.quality = QualityPreference(preset["quality"])
            except ValueError:
                pass
        if preset.get("subtitles") is not None:
            self.checks["inject_subtitles"].active = bool(preset["subtitles"])

        s.theme = self.theme_key
        s.preset = self.preset_key
        s.download_dir = self.folder_field.text.strip() or s.download_dir
        if IS_ANDROID:
            s.download_dir = self.app._android_public_downloads()
        s.last_container = self.container
        s.last_quality = self.quality.value
        s.file_name_template = self.template_field.text.strip() or "$title"
        try:
            s.parallel_limit = int(self.parallel_field.text)
        except (TypeError, ValueError):
            s.parallel_limit = 2
        s.skip_existing_files = bool(self.checks["skip_existing_files"].active)
        s.inject_subtitles = bool(self.checks["inject_subtitles"].active)
        s.inject_tags = bool(self.checks["inject_tags"].active)
        s.inject_language_audio = bool(self.checks["inject_language_audio"].active)
        s.ffmpeg_path = self.ffmpeg_field.text.strip() or None
        s.cookies_file = self.cookies_field.text.strip() or None
        s.normalize()
        try:
            os.makedirs(s.download_dir, exist_ok=True)
        except OSError:
            pass
        s.save(self.app.settings_path)
        self.dismiss()
        self.app._apply_theme_state(s.theme)
        self.app._rebuild_ui()


class CookiesModal(ModalView):
    """Simple cookies file dialog (path typed or pasted)."""

    def __init__(self, app: "MobileDownloaderApp", **kwargs):
        super().__init__(
            auto_dismiss=False,
            size_hint=(0.92, None),
            height=dp(330),
            background_color=(0, 0, 0, 0.55),
            **kwargs,
        )
        self.app = app
        card = MDCard(
            orientation="vertical",
            md_bg_color=app._c("CARD"),
            radius=[dp(14), dp(14), dp(14), dp(14)],
            elevation=0,
            padding=[dp(14)],
            spacing=dp(8),
        )
        self.add_widget(card)
        card.add_widget(app._plain_label(S["cookies"], size=16, bold=True, color="TEXT", height=dp(30)))
        card.add_widget(
            app._wrap_label(
                "Export a cookies.txt file in Netscape format from a browser while signed in, "
                "then type its path here. Private content needs valid cookies. "
                "YouTube may expire them.",
                size=11,
                color="MUTED",
                halign="left",
            )
        )
        self.path_field = app._input(app.settings.cookies_file or "", hint="Path to cookies.txt")
        card.add_widget(self.path_field)
        self.status_lbl = app._wrap_label(
            f"Cookies loaded: {app.settings.cookies_file}" if app.settings.cookies_file else "Not signed in",
            size=11,
            color="MUTED",
            halign="left",
        )
        card.add_widget(self.status_lbl)
        row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44), spacing=dp(8))
        row.add_widget(
            app._button("CLEAR", self._clear, bg="BTN_DARK", fg="BTN_DARK_TEXT", width=dp(86), height=dp(42))
        )
        row.add_widget(Widget())
        row.add_widget(
            app._button("CLOSE", self._close, bg="ACCENT", fg="#ffffff", width=dp(92), height=dp(42))
        )
        card.add_widget(row)

    def _clear(self, *_args) -> None:
        self.path_field.text = ""
        self.status_lbl.text = "Cookies cleared. Close to save."

    def _close(self, *_args) -> None:
        path = self.path_field.text.strip() or None
        self.app.settings.cookies_file = path
        self.app.settings.save(self.app.settings_path)
        self.dismiss()


class MobileDownloaderApp(MDApp):
    """App with the same single-window layout as the desktop app."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.title = f"{S['app_title']} v0.1.4"
        self.pal: dict[str, str] = palette(DEFAULT_THEME)
        self.settings: Optional[Settings] = None
        self.settings_path = ""
        self.queue_file = ""
        self.manager: Optional[DownloadManager] = None
        self.jobs: dict[int, DownloadJob] = {}
        self.rows: dict[int, JobRow] = {}
        self.selected_id: Optional[int] = None
        self._busy = False
        self._query_text = ""
        self._status_text = ""
        self._last_tap_id: Optional[int] = None
        self._last_tap_time = 0.0
        self._dialog: Optional[Any] = None
        self._modal: Optional[ModalView] = None
        self._ui_q: "queue.Queue[tuple]" = queue.Queue()
        self._keep_awake = False
        self._closing = False
        self._exit_requested = False
        self._resolve_started = 0.0
        self._poll_event = None
        self._splash_logo: Optional[Image] = None
        self._splash_bar: Optional[MDProgressBar] = None
        self._splash_start_btn: Optional[MDFlatButton] = None
        self._splash_ev = None
        self._splash_auto_ev = None
        self._splash_t = 0.0
        self._splash_ready = False
        self._splash_done = False
        self._ffmpeg_problem = ""
        self._header_menu: Optional[MDDropdownMenu] = None
        self.menu_btn: Optional[MDIconButton] = None
        self._export_uris: dict[str, str] = {}
        self._export_uris_path = ""

        self.query_field: Optional[MDTextFieldRect] = None
        self.root_box: Optional[MDBoxLayout] = None
        self.body_box: Optional[BoxLayout] = None
        self.list_scroll: Optional[ScrollView] = None
        self.list_box: Optional[BoxLayout] = None
        self.empty_card: Optional[MDCard] = None
        self.status_lbl: Optional[MDLabel] = None
        self.resolve_bar: Optional[MDProgressBar] = None

    # ---------- Colors and small widgets ----------

    def _c(self, key: str, alpha: float = 1.0) -> list[float]:
        return C(self.pal.get(key, "#000000"), alpha)

    def _plain_label(self, text: str, *, size: int = 13, bold: bool = False, color: str = "TEXT",
                     height: Optional[float] = None, halign: str = "left",
                     shorten: bool = False) -> MDLabel:
        lbl = MDLabel(
            text=format_kivy_markup(text, bold=bold),
            markup=True,
            theme_text_color="Custom",
            text_color=self._c(color),
            font_size=sp(size),
            bold=bold,
            halign=halign,
            valign="middle",
            size_hint_y=None,
            height=height or dp(22),
            shorten=shorten,
            shorten_from="right",
        )
        if shorten:
            lbl.bind(size=lambda o, s: setattr(o, "text_size", (max(0, s[0]), s[1])))
        return lbl

    def _wrap_label(self, text: str, *, size: int = 13, bold: bool = False, color: str = "TEXT",
                    halign: str = "left") -> MDLabel:
        lbl = MDLabel(
            text=format_kivy_markup(text, bold=bold),
            markup=True,
            theme_text_color="Custom",
            text_color=self._c(color),
            font_size=sp(size),
            bold=bold,
            halign=halign,
            valign="top",
            size_hint_y=None,
            height=dp(20),
        )
        lbl.bind(width=lambda o, w: setattr(o, "text_size", (max(0, w), None)))
        lbl.bind(texture_size=lambda o, ts: setattr(o, "height", ts[1] + dp(2)))
        return lbl

    def _button(self, text: str, callback, *, bg: str = "BTN_DARK", fg: str = "BTN_DARK_TEXT",
                width: Optional[float] = None, height: float = dp(42)) -> MDFlatButton:
        kwargs: dict[str, Any] = dict(
            text=text,
            md_bg_color=self._c(bg),
            theme_text_color="Custom",
            text_color=self._c(fg),
            font_size=sp(12),
        )
        if width is not None:
            btn = MDFlatButton(size_hint=(None, None), width=width, height=height, **kwargs)
        else:
            btn = MDFlatButton(size_hint=(1, None), height=height, **kwargs)
        btn.bind(on_release=lambda *_: callback())
        return btn

    def _field_button(self, text: str, callback) -> MDFlatButton:
        btn = MDFlatButton(
            text=text,
            size_hint_y=None,
            height=dp(42),
            font_size=sp(12),
            md_bg_color=self._c("FIELD"),
            theme_text_color="Custom",
            text_color=self._c("TEXT"),
        )
        btn.bind(on_release=lambda *_: callback())
        return btn

    def _input(self, text: str = "", hint: str = "", *, height: float = dp(42),
               multiline: bool = False, **kwargs) -> MDTextFieldRect:
        field = MDTextFieldRect(
            text=text or "",
            hint_text=hint,
            multiline=multiline,
            size_hint_y=None,
            height=height,
            background_color=self._c("FIELD"),
            foreground_color=self._c("TEXT"),
            cursor_color=self._c("ACCENT"),
            hint_text_color=self._c("PLACEHOLDER"),
            selection_color=self._c("LIST_SELECTED_BG"),
            font_size=sp(13),
            padding=[dp(10), dp(8) if multiline else dp(10)],
            **kwargs,
        )
        default_font = field.font_name

        def _sync_font(_obj, value: str) -> None:
            target = primary_script_font(value or "") or default_font
            if field.font_name != target:
                field.font_name = target

        field.bind(text=_sync_font)
        _sync_font(field, field.text)
        return field

    def _check_row(self, label: str, active: bool) -> tuple[BoxLayout, MDCheckbox]:
        row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(42), spacing=dp(4))
        cb = MDCheckbox(
            active=active,
            size_hint=(None, None),
            size=(dp(40), dp(40)),
            pos_hint={"center_y": 0.5},
            color_active=self._c("ACCENT"),
            color_inactive=self._c("MUTED"),
        )
        lbl = MDLabel(
            text=label,
            theme_text_color="Custom",
            text_color=self._c("TEXT"),
            font_size=sp(12),
            halign="left",
            valign="middle",
        )
        lbl.bind(size=lambda o, s: setattr(o, "text_size", (max(0, s[0]), None)))
        row.add_widget(cb)
        row.add_widget(lbl)
        return row, cb

    # ---------- Lifecycle ----------

    def _request_permissions(self) -> None:
        if not IS_ANDROID:
            return
        try:
            from android.permissions import Permission, request_permissions

            request_permissions([Permission.INTERNET, Permission.WRITE_EXTERNAL_STORAGE])
        except Exception:
            pass

    def _apply_theme_state(self, name: str) -> None:
        self.pal = palette(name)
        dark = self.pal.get("APPEARANCE") == "dark"
        self.theme_cls.theme_style = "Dark" if dark else "Light"
        self.theme_cls.primary_palette = "Blue"
        try:
            Window.clearcolor = self._c("BG")
        except Exception:
            pass

    def build(self):
        try:
            setup_logging(self.user_data_dir)
        except Exception:
            pass
        self._log = get_logger()
        if not IS_ANDROID:
            try:
                Window.size = (412, 820)
            except Exception:
                pass
        try:
            Window.softinput_mode = "below_target"
        except Exception:
            pass
        try:
            Window.bind(on_keyboard=self._on_keyboard)
        except Exception:
            pass

        self._request_permissions()
        self.settings_path = os.path.join(self.user_data_dir, "settings.json")
        self.queue_file = os.path.join(self.user_data_dir, "queue.json")
        self._export_uris_path = os.path.join(self.user_data_dir, "exports.json")
        self._load_export_uris()
        first_run = not os.path.isfile(self.settings_path)
        self.settings = Settings.load(self.settings_path)
        if first_run or not self.settings.download_dir:
            self.settings.download_dir = os.path.join(self.user_data_dir, "downloads")
            if IS_ANDROID:
                self.settings.parallel_limit = 1
                # Android has no subtitle support without a full FFmpeg.
                self.settings.inject_subtitles = False
            self.settings.save(self.settings_path)
        if IS_ANDROID:
            # Old installs saved the private app folder. Files now go to the
            # phone Downloads folder.
            if not self.settings.download_dir or self.settings.download_dir.startswith(self.user_data_dir):
                self.settings.download_dir = self._android_public_downloads()
                try:
                    self.settings.save(self.settings_path)
                except Exception:
                    pass
        self._configure_android_ffmpeg()
        self._log.info("Unicode script fonts detected: %d", len(available_script_fonts()))
        try:
            os.makedirs(self._work_dir(), exist_ok=True)
        except OSError:
            pass
        self._apply_theme_state(self.settings.theme)
        self.manager = DownloadManager(self.settings)
        self.root_box = self._build_root()
        self._poll_event = Clock.schedule_interval(self._poll, 0.1)
        Clock.schedule_once(lambda _dt: self._restore_queue(), 0.2)
        Clock.schedule_once(lambda _dt: self._check_ffmpeg(), 0.4)
        return self._build_splash()

    def _configure_android_ffmpeg(self) -> None:
        """Pick a working FFmpeg on Android."""
        if not IS_ANDROID:
            return
        # p4a sets LD_LIBRARY_PATH to nativeLibraryDir, which also holds
        # Python's OpenSSL 3 libcrypto.so/libssl.so. Build an isolated folder
        # with symlinks only to FFmpeg's own .so files so Android system libs
        # loaded by FFmpeg still bind to /system/lib64/libcrypto.so (BoringSSL).
        lib_path = self._android_lib_ffmpeg()
        if lib_path:
            iso_dir = self._android_isolated_ffmpeg_lib_dir(os.path.dirname(lib_path))
            if iso_dir:
                set_ffmpeg_ld_library_path(iso_dir)
                self._log.info("FFmpeg isolated LD_LIBRARY_PATH: %s", iso_dir)
        current = self.settings.ffmpeg_path
        if current and ffmpeg_works(current):
            return
        # p4a links the bundled binary as <app>/.bin/ffmpeg and adds it to
        # PATH. start.c skips links that already exist, so after an APK
        # update this link can still point to an old FFmpeg. Point it at
        # the FFmpeg of the installed APK, and also make a fresh link in
        # our data folder so a stale link cannot hide a working FFmpeg.
        candidates: list[str] = []
        if lib_path:
            app_dir = os.environ.get("ANDROID_APP_PATH") or os.path.dirname(self.user_data_dir)
            old_link = self._android_fresh_link(lib_path, os.path.join(app_dir, ".bin", "ffmpeg"))
            fresh_link = self._android_fresh_link(
                lib_path, os.path.join(self.user_data_dir, "bin", "ffmpeg")
            )
            for candidate in (fresh_link, old_link, lib_path):
                if candidate and candidate not in candidates:
                    candidates.append(candidate)
        on_path = shutil.which("ffmpeg")
        if on_path and on_path not in candidates:
            candidates.append(on_path)
        self.settings.ffmpeg_path = None
        problems: list[str] = []
        for candidate in candidates:
            ok, reason = ffmpeg_probe(candidate)
            if ok:
                self.settings.ffmpeg_path = candidate
                self._log.info("FFmpeg found on Android: %s", candidate)
                return
            problems.append(reason)
        if lib_path:
            # Diagnostic only: the linker may run a binary that direct exec
            # refuses on newer Android versions.
            try:
                result = subprocess.run(
                    ["/system/bin/linker64", lib_path, "-version"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    env=ffmpeg_env(),
                )
                problems.append(f"linker64 exit {result.returncode}")
            except Exception as exc:
                problems.append(f"linker64: {exc}")
        self._ffmpeg_problem = "; ".join(problems) or "FFmpeg was not found."
        self._log.warning(
            "FFmpeg not usable on Android (LD_LIBRARY_PATH=%s): %s",
            os.environ.get("LD_LIBRARY_PATH", ""),
            self._ffmpeg_problem,
        )

    def _android_isolated_ffmpeg_lib_dir(self, native_lib_dir: str) -> Optional[str]:
        """Create a dir holding symlinks only to FFmpeg's own .so files."""
        iso_dir = os.path.join(self.user_data_dir, "ffmpeg_lib")
        try:
            os.makedirs(iso_dir, exist_ok=True)
            allowed = set(_ANDROID_FFMPEG_LIBS)
            for entry in os.listdir(iso_dir):
                if entry not in allowed:
                    try:
                        os.remove(os.path.join(iso_dir, entry))
                    except OSError:
                        pass
            linked = 0
            for name in _ANDROID_FFMPEG_LIBS:
                target = os.path.join(native_lib_dir, name)
                if os.path.isfile(target):
                    if self._android_fresh_link(target, os.path.join(iso_dir, name)):
                        linked += 1
            return iso_dir if linked else None
        except OSError as exc:
            self._log.warning("Could not prepare isolated FFmpeg lib dir: %s", exc)
            return None

    def _android_lib_ffmpeg(self) -> Optional[str]:
        """Path to the FFmpeg binary bundled in the APK, if present."""
        try:
            from jnius import autoclass

            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            lib_dir = str(activity.getApplicationInfo().nativeLibraryDir)
            candidate = os.path.join(lib_dir, "libffmpegbin.so")
            return candidate if os.path.isfile(candidate) else None
        except Exception:
            return None

    def _android_fresh_link(self, target: str, link: str) -> Optional[str]:
        """Make link point at target. Returns the link path, or None."""
        try:
            folder = os.path.dirname(link)
            if folder:
                os.makedirs(folder, exist_ok=True)
            if os.path.lexists(link):
                try:
                    if os.path.realpath(link) == os.path.realpath(target):
                        return link
                except OSError:
                    pass
                os.remove(link)
            os.symlink(target, link)
            return link
        except OSError:
            return None

    def _check_ffmpeg(self) -> None:
        if IS_ANDROID:
            return
        if not ffmpeg_works(find_ffmpeg(self.settings.ffmpeg_path)):
            self._set_status("FFmpeg not found. Merged video, MP3/OGG, and subtitles need it.")

    def _ffmpeg_ready(self) -> bool:
        return ffmpeg_works(find_ffmpeg(self.settings.ffmpeg_path))

    # ---------- Android storage ----------

    def _android_public_downloads(self) -> str:
        """Public Downloads folder of the phone."""
        try:
            from jnius import autoclass

            Environment = autoclass("android.os.Environment")
            path = Environment.getExternalStoragePublicDirectory(
                Environment.DIRECTORY_DOWNLOADS
            ).getAbsolutePath()
            if path:
                return str(path)
        except Exception:
            pass
        return ANDROID_PUBLIC_DOWNLOADS

    def _android_sdk_int(self) -> int:
        try:
            from jnius import autoclass

            return int(autoclass("android.os.Build$VERSION").SDK_INT)
        except Exception:
            return 34

    def _work_dir(self) -> str:
        """Folder where the downloader writes files."""
        if IS_ANDROID:
            # Android blocks direct writes to shared Downloads, so jobs land
            # in the app folder and are copied to Downloads on completion.
            return os.path.join(self.user_data_dir, "downloads")
        return self.settings.download_dir

    def _load_export_uris(self) -> None:
        try:
            with open(self._export_uris_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                self._export_uris = {str(k): str(v) for k, v in data.items()}
        except Exception:
            self._export_uris = {}

    def _save_export_uris(self) -> None:
        try:
            with open(self._export_uris_path, "w", encoding="utf-8") as handle:
                json.dump(self._export_uris, handle)
        except Exception:
            pass

    def _save_to_android_downloads(self, src: str) -> tuple[str, str]:
        """Copy a finished file to phone Downloads. Returns (uri, public path)."""
        name = os.path.basename(src)
        public_dir = self._android_public_downloads()
        public_path = os.path.join(public_dir, name)
        if self._android_sdk_int() < 29:
            shutil.copyfile(src, public_path)
            return "", public_path
        from jnius import autoclass

        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        resolver = activity.getContentResolver()
        # pyjnius does not expose nested interfaces as attributes on the outer
        # class (MediaStore.MediaColumns raises AttributeError), so load the
        # nested class directly with "$".
        MediaColumns = autoclass("android.provider.MediaStore$MediaColumns")
        DownloadStore = autoclass("android.provider.MediaStore$Downloads")
        ContentValues = autoclass("android.content.ContentValues")
        Integer = autoclass("java.lang.Integer")
        ext = os.path.splitext(name)[1].lower()
        values = ContentValues()
        values.put(MediaColumns.DISPLAY_NAME, name)
        values.put(MediaColumns.MIME_TYPE, ANDROID_MIME.get(ext, "application/octet-stream"))
        values.put(MediaColumns.RELATIVE_PATH, "Download/")
        values.put(MediaColumns.IS_PENDING, Integer.valueOf(1))
        uri = resolver.insert(DownloadStore.EXTERNAL_CONTENT_URI, values)
        if uri is None:
            raise OSError("MediaStore refused the file")
        out = None
        completed = False
        try:
            out = resolver.openOutputStream(uri)
            if out is None:
                raise OSError("Cannot write to Downloads")
            with open(src, "rb") as handle:
                while True:
                    chunk = handle.read(512 * 1024)
                    if not chunk:
                        break
                    out.write(chunk, 0, len(chunk))
            out.flush()
            out.close()
            out = None
            values.clear()
            values.put(MediaColumns.IS_PENDING, Integer.valueOf(0))
            resolver.update(uri, values, None, None)
            completed = True
        finally:
            if out is not None:
                try:
                    out.close()
                except Exception:
                    pass
            if not completed:
                try:
                    resolver.delete(uri, None, None)
                except Exception:
                    pass
        saved_name = self._query_android_display_name(resolver, MediaColumns, uri) or name
        return str(uri.toString()), os.path.join(public_dir, saved_name)

    def _query_android_display_name(self, resolver: Any, MediaColumns: Any, uri: Any) -> str:
        cursor = None
        try:
            cursor = resolver.query(uri, [MediaColumns.DISPLAY_NAME], None, None, None)
            if cursor is not None and cursor.moveToFirst():
                val = cursor.getString(0)
                if val:
                    return str(val)
        except Exception:
            pass
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
        return ""

    def _find_android_download_uri(self, name: str) -> str:
        """Look up an existing file in MediaStore Downloads by display name."""
        if not name or self._android_sdk_int() < 29:
            return ""
        cursor = None
        try:
            from jnius import autoclass

            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            resolver = activity.getContentResolver()
            MediaColumns = autoclass("android.provider.MediaStore$MediaColumns")
            BaseColumns = autoclass("android.provider.BaseColumns")
            DownloadStore = autoclass("android.provider.MediaStore$Downloads")
            ContentUris = autoclass("android.content.ContentUris")
            cursor = resolver.query(
                DownloadStore.EXTERNAL_CONTENT_URI,
                [BaseColumns._ID],
                f"{MediaColumns.DISPLAY_NAME}=?",
                [name],
                None,
            )
            if cursor is not None and cursor.moveToFirst():
                row_id = int(cursor.getLong(0))
                return str(ContentUris.withAppendedId(DownloadStore.EXTERNAL_CONTENT_URI, row_id).toString())
        except Exception as exc:
            self._log.warning("MediaStore lookup failed for %s: %s", name, exc)
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
        return ""

    def _start_export(self, job: DownloadJob, open_after: bool = False) -> None:
        src = job.file_path
        if not src or not os.path.isfile(src):
            return
        work = os.path.abspath(self._work_dir())
        if not os.path.abspath(src).startswith(work + os.sep):
            return
        threading.Thread(
            target=self._export_worker, args=(job.id, src, open_after), daemon=True
        ).start()

    def _export_worker(self, job_id: int, src: str, open_after: bool = False) -> None:
        try:
            uri, public_path = self._save_to_android_downloads(src)
            self._ui_q.put(("exported", (job_id, src, public_path, uri, None, open_after)))
        except Exception as exc:
            self._log.warning("Export to Downloads failed: %s", exc)
            self._ui_q.put(("exported", (job_id, src, None, None, str(exc), open_after)))

    def _handle_exported(self, payload: Any) -> None:
        job_id, src, public_path, uri, error = payload[:5]
        open_after = bool(payload[5]) if len(payload) > 5 else False
        if error or not public_path:
            self._set_status(f"Could not copy to Downloads: {error}")
            if open_after:
                self._show_message("Open file", f"Cannot open this file here.\nSaved to: {src}\n\n{error}")
            return
        job = self.manager.get_job(job_id) if self.manager is not None else None
        if job is not None:
            job.file_path = public_path
        name = os.path.basename(public_path)
        if uri:
            self._export_uris[name] = uri
            self._save_export_uris()
        try:
            if src and os.path.isfile(src) and os.path.abspath(src) != os.path.abspath(public_path):
                os.remove(src)
        except OSError:
            pass
        if job is not None:
            row = self.rows.get(job_id)
            if row is not None:
                row.update_job(job)
        self._set_status(f"Saved to Downloads: {name}")
        self._save_queue()
        if open_after:
            self._open_android(public_path)

    def _platform_containers(self) -> list[str]:
        """Containers the phone build can save without extra tools."""
        if IS_ANDROID:
            return ["mp4", "m4a"]
        return list(MULTI_CONTAINERS)

    def _allowed_options(self, options: list[DownloadOption]) -> list[DownloadOption]:
        """Drop formats that cannot finish on this device."""
        has_ffmpeg = self._ffmpeg_ready()
        containers = self._platform_containers()
        result: list[DownloadOption] = []
        for option in options:
            if option.container not in containers:
                continue
            if not has_ffmpeg and needs_ffmpeg(option, False):
                continue
            result.append(option)
        return result

    def _on_keyboard(self, _window, key, *_args):
        if key == 27:  # Android back button
            if self._dialog is not None:
                try:
                    self._dialog.dismiss()
                except Exception:
                    pass
                self._dialog = None
                return True
            if self._modal is not None:
                try:
                    self._modal.dismiss()
                except Exception:
                    pass
                self._modal = None
                return True
        return False

    def on_stop(self) -> None:
        self._closing = True
        try:
            if self._poll_event is not None:
                self._poll_event.cancel()
            self._save_queue()
            if self.manager is not None:
                self.manager.shutdown()
            if self.settings is not None:
                self.settings.save(self.settings_path)
        except Exception:
            pass
        if self._exit_requested and IS_ANDROID:
            try:
                from jnius import autoclass

                activity = autoclass("org.kivy.android.PythonActivity").mActivity
                activity.finish()
            except Exception:
                pass

    # ---------- Splash screen ----------

    @staticmethod
    def _make_splash_gradient() -> Texture:
        """Build a smooth vertical blue-to-cyan gradient matching presplash.png."""
        steps = 64
        top = (0x18, 0x5A, 0xDF, 255)
        mid = (0x10, 0x7A, 0xE2, 255)
        bot = (0x03, 0x99, 0xE8, 255)
        buf = bytearray()
        for i in range(steps):
            # Kivy Texture origin is bottom-left.
            t = i / float(steps - 1)
            if t < 0.5:
                u = t * 2.0
                c0, c1 = bot, mid
            else:
                u = (t - 0.5) * 2.0
                c0, c1 = mid, top
            buf.extend(
                int(c0[k] + (c1[k] - c0[k]) * u) for k in range(4)
            )
        tex = Texture.create(size=(1, steps), colorfmt="rgba")
        tex.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
        tex.mag_filter = "linear"
        tex.min_filter = "linear"
        return tex

    def _build_splash(self):
        root = FloatLayout()
        grad_tex = self._make_splash_gradient()
        with root.canvas.before:
            Color(1, 1, 1, 1)
            bg_rect = Rectangle(texture=grad_tex, pos=root.pos, size=root.size)

        # Two pulsing rings behind the logo + subtle floating sparkle dots.
        ring_state: list[tuple[Color, Line]] = []
        with root.canvas.before:
            for _ in range(2):
                rc = Color(1, 1, 1, 0.0)
                rl = Line(circle=(0, 0, dp(72)), width=dp(2))
                ring_state.append((rc, rl))

        def update_bg(*_args):
            bg_rect.pos = root.pos
            bg_rect.size = root.size

        root.bind(pos=update_bg, size=update_bg)

        center = BoxLayout(
            orientation="vertical",
            spacing=dp(10),
            padding=[dp(28), 0, dp(28), 0],
            size_hint=(1, None),
            height=dp(300),
            pos_hint={"center_x": 0.5, "center_y": 0.55},
        )
        logo_holder = FloatLayout(size_hint=(1, None), height=dp(168))
        logo_path = _asset_path("logo.png")
        if logo_path:
            self._splash_logo = Image(
                source=logo_path,
                size_hint=(None, None),
                size=(dp(120), dp(120)),
                pos_hint={"center_x": 0.5, "center_y": 0.5},
                fit_mode="contain",
                opacity=1,
            )
            logo_holder.add_widget(self._splash_logo)
        center.add_widget(logo_holder)

        title_lbl = Label(
            text=S["app_title"],
            font_size=sp(26),
            bold=True,
            color=(1, 1, 1, 1),
            size_hint_y=None,
            height=dp(36),
            halign="center",
            valign="middle",
            shorten=True,
            shorten_from="right",
            opacity=1,
        )
        title_lbl.bind(size=lambda o, s: setattr(o, "text_size", (max(0, s[0]), s[1])))
        center.add_widget(title_lbl)

        sub_lbl = Label(
            text="Video, playlist, and audio downloads",
            font_size=sp(13),
            color=(1, 1, 1, 0.9),
            size_hint_y=None,
            height=dp(24),
            halign="center",
            valign="middle",
            shorten=True,
            shorten_from="right",
            opacity=1,
        )
        sub_lbl.bind(size=lambda o, s: setattr(o, "text_size", (max(0, s[0]), s[1])))
        center.add_widget(sub_lbl)
        root.add_widget(center)

        # Bottom smooth rounded progress bar + animated loading dots.
        footer = BoxLayout(
            orientation="vertical",
            spacing=dp(10),
            padding=[dp(48), 0, dp(48), 0],
            size_hint=(1, None),
            height=dp(68),
            pos_hint={"center_x": 0.5, "y": 0.11},
        )
        bar_holder = Widget(size_hint_y=None, height=dp(6))
        with bar_holder.canvas:
            Color(1, 1, 1, 0.28)
            track_rect = RoundedRectangle(pos=bar_holder.pos, size=bar_holder.size, radius=[dp(3)])
            Color(1, 1, 1, 0.96)
            fill_rect = RoundedRectangle(pos=bar_holder.pos, size=(0, dp(6)), radius=[dp(3)])

        progress_state = {"val": 0.0}

        def update_bar(*_args):
            track_rect.pos = bar_holder.pos
            track_rect.size = bar_holder.size
            fill_rect.pos = bar_holder.pos
            fill_w = max(0.0, min(1.0, progress_state["val"])) * bar_holder.width
            fill_rect.size = (fill_w, bar_holder.height)

        bar_holder.bind(pos=update_bar, size=update_bar)
        self._splash_bar = bar_holder
        footer.add_widget(bar_holder)

        dots_widget = Widget(size_hint_y=None, height=dp(14))
        dot_colors: list[Color] = []
        dot_rects: list[RoundedRectangle] = []
        with dots_widget.canvas:
            for _ in range(3):
                dc = Color(1, 1, 1, 0.4)
                dr = RoundedRectangle(pos=(0, 0), size=(dp(7), dp(7)), radius=[dp(3.5)])
                dot_colors.append(dc)
                dot_rects.append(dr)

        loading_lbl = Label(
            text="Loading...",
            font_size=sp(11),
            color=(1, 1, 1, 0.8),
            size_hint_y=None,
            height=dp(18),
            halign="center",
            valign="middle",
        )
        footer.add_widget(dots_widget)
        footer.add_widget(loading_lbl)
        root.add_widget(footer)

        import math

        duration = 1.95
        self._splash_t = 0.0
        self._splash_start_btn = None

        def start_intro(_dt=0):
            if self._splash_done:
                return
            if self._splash_logo is not None:
                Animation(opacity=1.0, duration=0.4).start(self._splash_logo)
                Animation(size=(dp(146), dp(146)), duration=0.65, t="out_back").start(self._splash_logo)
            Animation(opacity=1.0, duration=0.45).start(title_lbl)
            Clock.schedule_once(
                lambda _d: Animation(opacity=1.0, duration=0.45).start(sub_lbl) if not self._splash_done else None,
                0.15,
            )

        def tick(dt: float):
            if self._splash_done:
                return False
            self._splash_t += dt
            t = self._splash_t
            # Smooth ease-in-out progress fill.
            u = max(0.0, min(1.0, t / duration))
            progress_state["val"] = u * u * (3.0 - 2.0 * u)
            update_bar()

            # Pulsing concentric rings radiating smoothly from behind the logo.
            cx = logo_holder.center_x
            cy = logo_holder.center_y
            for i, (rc, rl) in enumerate(ring_state):
                phase = (t * 0.85 + i * 0.5) % 1.0
                radius = dp(76) + phase * dp(54)
                rc.a = (1.0 - phase) * 0.45
                rl.circle = (cx, cy, radius)

            # Subtle vertical bob on the logo once popped in.
            if self._splash_logo is not None and t > 0.55:
                self._splash_logo.pos_hint = {
                    "center_x": 0.5,
                    "center_y": 0.5 + 0.03 * math.sin((t - 0.55) * 4.2),
                }

            # Three waving loading dots.
            dw = dots_widget.width
            dx0 = dots_widget.x + (dw - dp(35)) / 2.0
            dy0 = dots_widget.y + dp(3)
            for i in range(3):
                wave = 0.5 + 0.5 * math.sin(t * 6.5 - i * 0.85)
                dot_colors[i].a = 0.35 + 0.65 * wave
                dot_rects[i].pos = (dx0 + i * dp(14), dy0 + wave * dp(4))

            if t >= duration + 0.15:
                self._splash_ready = True
                self._dismiss_splash(fade=True)
                return False
            return True

        Clock.schedule_once(start_intro, 0.05)
        self._splash_ev = Clock.schedule_interval(tick, 1.0 / 60.0)
        return root

    def _animate_splash(self, _dt=0) -> None:
        # Kept as a no-op hook for backwards compatibility.
        pass

    def _enable_splash_start(self, _dt=0) -> None:
        self._splash_ready = True

    def _set_screen(self, widget: Optional[Widget]) -> None:
        """Swap the widget shown in the window.

        Assigning ``self.root`` alone does not update the window after
        ``run()`` starts, so remove the old screen and add the new one.
        """
        if widget is None:
            return
        old = self.root
        self.root = widget
        try:
            if old is not None and old is not widget and old.parent is Window:
                Window.remove_widget(old)
            if widget.parent is None:
                Window.add_widget(widget)
        except Exception:
            pass

    def _dismiss_splash(self, *_args, fade: bool = False) -> None:
        if self._splash_done:
            return
        self._splash_ready = True
        self._splash_done = True
        if self._splash_ev is not None:
            try:
                self._splash_ev.cancel()
            except Exception:
                pass
            self._splash_ev = None
        if self._splash_auto_ev is not None:
            try:
                self._splash_auto_ev.cancel()
            except Exception:
                pass
            self._splash_auto_ev = None
        old = self.root
        if fade and old is not None and old is not self.root_box and self.root_box is not None:
            def finish(*_a):
                if self.root_box is not None:
                    self._set_screen(self.root_box)
                if old is not None:
                    old.opacity = 1.0

            anim = Animation(opacity=0.0, duration=0.25)
            anim.bind(on_complete=finish)
            anim.start(old)
            return
        if self.root_box is not None:
            self._set_screen(self.root_box)

    def _has_active_jobs(self) -> bool:
        return any(
            job.status in (JobStatus.ENQUEUED, JobStatus.STARTED) for job in self.jobs.values()
        )

    def _close_app(self, *_args) -> None:
        if self._has_active_jobs() and self.manager is not None:
            self.dismiss_dialog()
            dlg = MDDialog(
                title="Close app?",
                text="Downloads in progress will stop. You can resume them next time.",
                buttons=[
                    self._button("CANCEL", self.dismiss_dialog, bg="BTN_DARK", fg="BTN_DARK_TEXT", width=dp(92), height=dp(40)),
                    self._button("CLOSE", self._stop_app, bg="ACCENT", fg="#ffffff", width=dp(92), height=dp(40)),
                ],
                auto_dismiss=True,
                md_bg_color=self._c("CARD"),
                radius=[dp(14), dp(14), dp(14), dp(14)],
            )
            self._dialog = dlg
            dlg.open()
            return
        self._stop_app()

    def _stop_app(self, *_args) -> None:
        self.dismiss_dialog()
        self._exit_requested = True
        self._closing = True
        try:
            self._save_queue()
        except Exception:
            pass
        try:
            self.stop()
        except Exception:
            pass

    # ---------- Main layout ----------

    def _build_root(self) -> MDBoxLayout:
        pal = self.pal
        root = MDBoxLayout(
            orientation="vertical",
            md_bg_color=self._c("BG"),
            padding=[dp(12), dp(10), dp(12), dp(6)],
            spacing=dp(6),
        )
        self.root_box = root

        # Header: logo, title, subtitle, and three-dot overflow menu.
        header = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(52), spacing=dp(8))
        logo_path = _asset_path("logo.png")
        if logo_path:
            logo = Image(
                source=logo_path,
                size_hint=(None, None),
                size=(dp(38), dp(38)),
                pos_hint={"center_y": 0.5},
                fit_mode="contain",
            )
            header.add_widget(logo)
        titles = BoxLayout(
            orientation="vertical",
            spacing=dp(1),
            size_hint=(1, None),
            height=dp(46),
            pos_hint={"center_y": 0.5},
        )
        titles.add_widget(
            self._plain_label(
                S["app_title"], size=18, bold=True, color="TEXT", height=dp(26), shorten=True
            )
        )
        titles.add_widget(
            self._plain_label(
                "Paste a link or ?text to search", size=11, color="MUTED", height=dp(18), shorten=True
            )
        )
        header.add_widget(titles)
        menu_btn = MDIconButton(
            icon="dots-vertical",
            md_bg_color=self._c("BTN_DARK"),
            theme_icon_color="Custom",
            icon_color=self._c("BTN_DARK_TEXT"),
            icon_size=sp(22),
            size_hint=(None, None),
            size=(dp(42), dp(42)),
            pos_hint={"center_y": 0.5},
        )
        menu_btn.bind(on_release=lambda *_: self._open_header_menu())
        self.menu_btn = menu_btn
        self.close_btn = menu_btn
        header.add_widget(menu_btn)
        root.add_widget(header)

        # Link input card.
        input_card = MDCard(
            orientation="horizontal",
            md_bg_color=self._c("CARD"),
            radius=[dp(12), dp(12), dp(12), dp(12)],
            elevation=0,
            padding=[dp(10)],
            spacing=dp(8),
            size_hint_y=None,
            height=dp(74),
        )
        self.query_field = self._input(
            self._query_text,
            hint="URL or search query  (?text)",
            height=dp(54),
            multiline=True,
        )
        self.query_field.background_color = self._c("FIELD")
        self.query_field.hint_text = S["query_placeholder"]
        input_card.add_widget(self.query_field)
        go_btn = MDFlatButton(
            text=S["process"],
            md_bg_color=self._c("ACCENT"),
            theme_text_color="Custom",
            text_color=self._c("#ffffff"),
            font_size=sp(14),
            size_hint=(None, 1),
            width=dp(62),
        )
        go_btn.bind(on_release=lambda *_: self._on_process())
        self.go_btn = go_btn
        input_card.add_widget(go_btn)
        root.add_widget(input_card)

        # Thin progress bar (animated while resolving).
        self.resolve_bar = MDProgressBar(
            height=dp(6),
            size_hint_y=None,
            value=0,
            color=self._c("ACCENT"),
            back_color=self._c("BAR_BG"),
        )
        root.add_widget(self.resolve_bar)

        # Body: empty card or scrollable download list.
        self.body_box = BoxLayout(orientation="vertical")
        self.empty_card = self._build_empty_card()
        self.list_scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(1), padding=[0, 0, 0, dp(4)])
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        self.list_scroll.add_widget(self.list_box)
        self.body_box.add_widget(self.empty_card)
        root.add_widget(self.body_box)

        self.rows = {}
        self.selected_id = None
        for job_id in self.manager.job_ids:
            job = self.manager.get_job(job_id)
            if job is not None:
                self.jobs[job.id] = job
                self._add_row(job)
        self._sync_body()

        # Action bar: compact version of the desktop action bar.
        actions_scroll = ScrollView(
            do_scroll_x=True,
            do_scroll_y=False,
            size_hint_y=None,
            height=dp(46),
            bar_width=dp(2),
        )
        actions = BoxLayout(
            orientation="horizontal",
            size_hint_x=None,
            size_hint_y=1,
            height=dp(44),
            spacing=dp(5),
        )
        actions.bind(minimum_width=actions.setter("width"))
        for label, callback in (
            (S["ctx_cancel"], self._cancel_selected),
            (S["ctx_restart"], self._restart_selected),
            (S["btn_open"], self._open_selected),
            (S["btn_remove"], self._remove_selected),
            (S["ctx_cancel_all"], self._cancel_all),
        ):
            actions.add_widget(
                self._button(label, callback, bg="BTN_DARK", fg="BTN_DARK_TEXT", width=dp(88), height=dp(42))
            )
        actions_scroll.add_widget(actions)
        root.add_widget(actions_scroll)

        self.status_lbl = MDLabel(
            text=format_kivy_markup(self._status_text),
            markup=True,
            theme_text_color="Custom",
            text_color=self._c("MUTED"),
            font_size=sp(11),
            size_hint_y=None,
            height=dp(20),
            halign="left",
            valign="middle",
            shorten=True,
            shorten_from="right",
        )
        self.status_lbl.bind(size=lambda o, s: setattr(o, "text_size", (max(0, s[0]), s[1])))
        root.add_widget(self.status_lbl)
        return root

    def _open_header_menu(self) -> None:
        if self.menu_btn is None:
            return
        if self._header_menu is not None:
            try:
                self._header_menu.dismiss()
            except Exception:
                pass

        def run(callback):
            def handler(*_args):
                if self._header_menu is not None:
                    self._header_menu.dismiss()
                callback()
            return handler

        entries = [
            (S["cookies"], self._show_cookies),
            (S["settings"], self._show_settings),
            ("Open Downloads", self._open_downloads_folder),
            ("Close", self._close_app),
        ]
        items = [
            {
                "viewclass": "OneLineListItem",
                "text": text,
                "on_release": run(cb),
            }
            for text, cb in entries
        ]
        self._header_menu = MDDropdownMenu(
            caller=self.menu_btn,
            items=items,
            position="bottom",
            width_mult=4,
            max_height=dp(220),
        )
        self._header_menu.open()

    def _open_downloads_folder(self) -> None:
        if IS_ANDROID:
            try:
                from jnius import autoclass

                Intent = autoclass("android.content.Intent")
                DownloadManager = autoclass("android.app.DownloadManager")
                activity = autoclass("org.kivy.android.PythonActivity").mActivity
                folder_intent = Intent(DownloadManager.ACTION_VIEW_DOWNLOADS)
                folder_intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                activity.startActivity(folder_intent)
                self._set_status("Opened Downloads.")
                return
            except Exception as exc:
                self._log.warning("Could not open Downloads folder: %s", exc)
                self._show_message("Downloads", f"Folder: {self._android_public_downloads()}")
                return
        folder = self.settings.download_dir
        if folder and os.path.isdir(folder):
            self._open_path(folder)
        else:
            self._set_status("Downloads folder not found.")

    def _build_empty_card(self) -> MDCard:
        card = MDCard(
            orientation="vertical",
            md_bg_color=self._c("CARD"),
            radius=[dp(12), dp(12), dp(12), dp(12)],
            elevation=0,
            padding=[dp(18)],
            spacing=dp(8),
        )
        card.add_widget(Widget(size_hint_y=None, height=dp(26)))
        card.add_widget(self._plain_label("▶", size=52, color="EMPTY_ICON", height=dp(68), halign="center"))
        card.add_widget(
            self._wrap_label(
                S["empty_title"], size=15, bold=True, color="TEXT", halign="center"
            )
        )
        card.add_widget(
            self._wrap_label(
                S["mobile_empty_hint"], size=12, color="MUTED", halign="center"
            )
        )
        card.add_widget(Widget())
        return card

    def _sync_body(self) -> None:
        if self.body_box is None or self.empty_card is None or self.list_scroll is None:
            return
        self.body_box.clear_widgets()
        self.empty_card.width = self.body_box.width
        if self.jobs:
            self.body_box.add_widget(self.list_scroll)
        else:
            self.body_box.add_widget(self.empty_card)

    def _add_row(self, job: DownloadJob) -> None:
        if self.list_box is None:
            return
        row = JobRow(self, job)
        self.rows[job.id] = row
        self.list_box.add_widget(row)

    def _rebuild_ui(self) -> None:
        if self.query_field is not None:
            self._query_text = self.query_field.text
        new_root = self._build_root()
        if self._splash_done:
            self._set_screen(new_root)
        if self.query_field is not None:
            self.query_field.text = self._query_text

    def _set_status(self, text: str) -> None:
        self._status_text = text or ""
        if self.status_lbl is not None:
            self.status_lbl.text = format_kivy_markup(self._status_text)

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        if self.go_btn is not None:
            self.go_btn.disabled = busy
            self.go_btn.opacity = 0.6 if busy else 1.0
        if busy:
            self._resolve_started = time.monotonic()
            if message:
                self._set_status(message)
        else:
            if self.resolve_bar is not None:
                self.resolve_bar.value = 0

    # ---------- Resolve flow ----------

    def _on_process(self) -> None:
        if self._busy or self.manager is None:
            return
        text = self.query_field.text.strip() if self.query_field is not None else ""
        if not text:
            self._set_status("Paste a link or type ?text to search.")
            return
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            self._set_status("Paste a link or type ?text to search.")
            return
        self._query_text = text
        self._set_busy(True, S["resolving"])
        threading.Thread(target=self._resolve_worker, args=(lines,), daemon=True).start()

    def _resolve_worker(self, lines: list[str]) -> None:
        try:
            self._resolve_lines(lines)
        except Exception as exc:
            self._log.warning("Resolve worker error", exc_info=True)
            self._ui_q.put(("resolve_error", str(exc)))
            self._ui_q.put(("resolve_finished", None))

    def _resolve_lines(self, lines: list[str]) -> None:
        cookies = self.settings.cookies_file or None
        resolver = QueryResolver(cookies_file=cookies)
        results: list[QueryResult] = []
        notices: list[str] = []
        options_by_id: dict[str, tuple[VideoInfo, list[DownloadOption]]] = {}
        for line in lines:
            try:
                kind, target = classify_query(line)
                if kind == QueryKind.VIDEO:
                    # One extraction gives both the video and its formats.
                    video_info, options = get_options_for_url(target, cookies)
                    options_by_id[video_info.id] = (video_info, options)
                    results.append(QueryResult(QueryKind.VIDEO, video_info.title, [video_info]))
                else:
                    results.append(resolver.resolve(line))
            except (ResolveError, DownloadError) as exc:
                message = str(exc).strip()
                if message.startswith("ERROR:"):
                    message = message[6:].strip()
                if len(lines) > 1:
                    notices.append(f"{line}: {message}")
                else:
                    self._ui_q.put(("resolve_error", message))
                    self._ui_q.put(("resolve_finished", None))
                    return
            except Exception as exc:
                self._log.warning("Resolve error for %s", line, exc_info=True)
                if len(lines) > 1:
                    notices.append(f"{line}: {exc}")
                else:
                    self._ui_q.put(("resolve_error", str(exc)))
                    self._ui_q.put(("resolve_finished", None))
                    return
        for notice in notices:
            self._ui_q.put(("notice", notice))
        if not results:
            self._ui_q.put(("resolve_finished", None))
            return
        aggregated = QueryResult.aggregate(results)
        if not aggregated.videos:
            self._ui_q.put(("nothing", None))
            self._ui_q.put(("resolve_finished", None))
            return
        if len(aggregated.videos) == 1:
            video = aggregated.videos[0]
            cached = options_by_id.get(video.id)
            if cached is not None:
                video_info, options = cached
            else:
                try:
                    video_info, options = get_options_for_url(video.url, cookies)
                except Exception:
                    video_info, options = video, []
            self._ui_q.put(("single", (video_info, options)))
        else:
            self._ui_q.put(("multi", aggregated))
        self._ui_q.put(("resolve_finished", None))

    # ---------- Dialogs ----------

    def dismiss_dialog(self) -> None:
        if self._dialog is not None:
            try:
                self._dialog.dismiss()
            except Exception:
                pass
            self._dialog = None

    def _show_message(self, title: str, text: str) -> None:
        self.dismiss_dialog()
        btn = self._button("OK", self.dismiss_dialog, bg="ACCENT", fg="#ffffff", width=dp(88), height=dp(40))
        dlg = MDDialog(
            title=title,
            text=str(text),
            buttons=[btn],
            auto_dismiss=True,
            md_bg_color=self._c("CARD"),
            radius=[dp(14), dp(14), dp(14), dp(14)],
        )
        self._dialog = dlg
        dlg.open()

    def _clear_query(self) -> None:
        self._query_text = ""
        if self.query_field is not None:
            self.query_field.text = ""

    def _handle_ui_event(self, kind: str, payload: Any) -> None:
        if kind == "notice":
            self._set_status(str(payload))
        elif kind == "resolve_finished":
            self._set_busy(False)
        elif kind == "exported":
            self._handle_exported(payload)
        elif kind == "resolve_error":
            self._set_busy(False)
            self._log.warning("Resolve error: %s", payload)
            self._set_status("Resolve failed.")
            self._show_message(S["error_title"], str(payload))
        elif kind == "nothing":
            self._show_message(S["nothing_title"], S["nothing_message"])
        elif kind == "single":
            video, options = payload
            default_container = self.settings.last_container
            preset = PRESETS.get(getattr(self.settings, "preset", CUSTOM_PRESET), PRESETS[CUSTOM_PRESET])
            if preset.get("container"):
                default_container = preset["container"]
            allowed = self._allowed_options(options)
            note = ""
            if not self._ffmpeg_ready():
                problem = (self._ffmpeg_problem if IS_ANDROID else "").strip() or "FFmpeg was not found."
                note = f"Video formats need FFmpeg. {problem}"[:450]
            self.dismiss_dialog()
            dlg = FormatDialog(
                self, video, allowed, self.settings.file_name_template, default_container, note=note
            )
            self._dialog = dlg
            dlg.open()
        elif kind == "multi":
            self.dismiss_dialog()
            dlg = MultipleDialog(self, payload)
            self._dialog = dlg
            dlg.open()

    def _submit_spec(self, spec: dict[str, Any]) -> None:
        if self.manager is None:
            return
        self.manager.submit(
            video=spec["video"],
            container=spec["container"],
            file_path=spec["file_path"],
            quality_pref=spec.get("quality_pref", "highest"),
            option=spec.get("option"),
        )

    # ---------- Manager events and polling ----------

    def _poll(self, _dt) -> None:
        if self._closing:
            return
        if self._busy and self.resolve_bar is not None:
            self.resolve_bar.value = (time.monotonic() * 60.0) % 100.0
        try:
            while True:
                kind, payload = self._ui_q.get_nowait()
                try:
                    self._handle_ui_event(kind, payload)
                except Exception as exc:
                    self._log.warning("UI event error: %s", kind, exc_info=True)
                    self._set_busy(False)
                    self._set_status("Something went wrong.")
                    self._show_message(S["error_title"], str(exc))
        except queue.Empty:
            pass
        if self.manager is not None:
            try:
                while True:
                    kind, payload = self.manager.events.get_nowait()
                    self._handle_manager_event(kind, payload)
            except queue.Empty:
                pass

    def _handle_manager_event(self, kind: str, payload: Any) -> None:
        if kind == "added":
            job: DownloadJob = payload
            self.jobs[job.id] = job
            self._add_row(job)
            self._sync_body()
        elif kind == "progress":
            job = payload
            if job.status == JobStatus.STARTED:
                row = self.rows.get(job.id)
                if row is not None:
                    row.update_job(job)
        elif kind == "status":
            job = payload
            row = self.rows.get(job.id)
            if row is not None:
                row.update_job(job)
            if job.status == JobStatus.FAILED:
                message = (job.error or "Unknown error").strip().splitlines()[0][:160]
                self._set_status(f"Download failed: {message}")
            elif job.status == JobStatus.COMPLETED and IS_ANDROID:
                self._start_export(job)
            self._save_queue()
            self._update_keep_awake()
        elif kind == "removed":
            job_id = payload
            row = self.rows.pop(job_id, None)
            if row is not None and self.list_box is not None:
                self.list_box.remove_widget(row)
            self.jobs.pop(job_id, None)
            if self.selected_id == job_id:
                self.selected_id = None
            self._sync_body()
            self._save_queue()
            self._update_keep_awake()
        if kind == "added":
            self._save_queue()
            self._update_keep_awake()

    def _update_keep_awake(self) -> None:
        active = any(
            job.status in (JobStatus.ENQUEUED, JobStatus.STARTED) for job in self.jobs.values()
        )
        if active == self._keep_awake:
            return
        self._keep_awake = active
        if not IS_ANDROID:
            return
        try:
            from jnius import autoclass

            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            window = activity.getWindow()
            flag = 0x00000080  # WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
            if active:
                window.addFlags(flag)
            else:
                window.clearFlags(flag)
        except Exception:
            pass

    # ---------- Queue persistence ----------

    def _save_queue(self) -> None:
        if self.manager is None or not self.queue_file:
            return
        jobs: list[DownloadJob] = []
        for job_id in self.manager.job_ids:
            job = self.manager.get_job(job_id)
            if job is not None:
                jobs.append(job)
        save_jobs(jobs, self.queue_file)

    def _restore_queue(self) -> None:
        if self._closing or self.manager is None:
            return
        items = load_jobs(self.queue_file)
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
            self._set_status(f"Restored {restored} item(s) from the last session.")

    # ---------- Row selection and actions ----------

    def _on_row_tap(self, job_id: int) -> None:
        now = time.monotonic()
        if job_id == self._last_tap_id and now - self._last_tap_time < 0.35:
            self._last_tap_id = None
            self._select_job(job_id)
            self._show_job_actions(job_id)
            return
        self._last_tap_id = job_id
        self._last_tap_time = now
        self._select_job(job_id)

    def _select_job(self, job_id: int) -> None:
        previous = self.selected_id
        self.selected_id = job_id
        if previous is not None and previous != job_id:
            row = self.rows.get(previous)
            if row is not None:
                row.set_selected(False)
        row = self.rows.get(job_id)
        if row is not None:
            row.set_selected(True)

    def _require_selected(self) -> Optional[int]:
        if self.selected_id is None or self.manager is None or self.manager.get_job(self.selected_id) is None:
            self._set_status("Select a download first.")
            return None
        return self.selected_id

    def _cancel_selected(self) -> None:
        job_id = self._require_selected()
        if job_id is not None and self.manager is not None:
            self.manager.cancel(job_id)

    def _restart_selected(self) -> None:
        job_id = self._require_selected()
        if job_id is not None and self.manager is not None:
            self.manager.restart(job_id)

    def _remove_selected(self) -> None:
        job_id = self._require_selected()
        if job_id is not None and self.manager is not None:
            self.manager.remove(job_id)

    def _cancel_all(self) -> None:
        if self.manager is not None:
            self.manager.cancel_all()

    def _open_selected(self) -> None:
        job_id = self._require_selected()
        if job_id is not None:
            self._open_job(job_id)

    def _open_job(self, job_id: int) -> None:
        if self.manager is None:
            return
        job = self.manager.get_job(job_id)
        if job is None:
            return
        if job.status != JobStatus.COMPLETED:
            self._set_status("The download is not complete yet.")
            return
        if IS_ANDROID:
            self._open_android(job.file_path, job=job)
            return
        self._open_path(job.file_path)

    def _open_path(self, path: str) -> None:
        if IS_ANDROID:
            self._open_android(path)
            return
        if not path or not os.path.isfile(path):
            self._set_status("File not found.")
            return
        try:
            if os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                webbrowser.open("file://" + path)
        except Exception:
            self._show_message("Open file", f"Cannot open this file here.\nSaved to: {path}")

    def _open_android(self, path: str, job: Optional[DownloadJob] = None) -> None:
        name = os.path.basename(path or "")
        uri = self._export_uris.get(name, "")
        if not uri and name:
            # If the file is still in the private app folder (for example, an
            # earlier export failed), copy it to Downloads now and then open it.
            if job is not None and path and os.path.isfile(path):
                work = os.path.abspath(self._work_dir())
                if os.path.abspath(path).startswith(work + os.sep):
                    self._set_status("Copying to Downloads...")
                    self._start_export(job, open_after=True)
                    return
            uri = self._find_android_download_uri(name)
            if uri:
                self._export_uris[name] = uri
                self._save_export_uris()
        if uri:
            try:
                from jnius import autoclass

                Intent = autoclass("android.content.Intent")
                Uri = autoclass("android.net.Uri")
                activity = autoclass("org.kivy.android.PythonActivity").mActivity
                mime = ANDROID_MIME.get(os.path.splitext(name)[1].lower(), "*/*")
                intent = Intent(Intent.ACTION_VIEW)
                intent.setDataAndType(Uri.parse(uri), mime)
                intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK)
                try:
                    activity.startActivity(intent)
                    return
                except Exception as exc:
                    self._log.warning("Direct ACTION_VIEW failed for %s: %s", uri, exc)
                    chooser = Intent.createChooser(intent, "Open file")
                    chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    activity.startActivity(chooser)
                    return
            except Exception as exc:
                self._log.warning("Could not open URI %s: %s", uri, exc)
        # Fallback: open the Downloads folder so the user can see the file.
        try:
            from jnius import autoclass

            Intent = autoclass("android.content.Intent")
            DownloadManager = autoclass("android.app.DownloadManager")
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            folder_intent = Intent(DownloadManager.ACTION_VIEW_DOWNLOADS)
            folder_intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            activity.startActivity(folder_intent)
            self._set_status(f"Opened Downloads: {name}" if name else "Opened Downloads.")
            return
        except Exception as exc:
            self._log.warning("Could not open Downloads folder: %s", exc)
        self._show_message("Open file", f"Cannot open this file here.\nSaved to: {path}")

    def _show_job_actions(self, job_id: int) -> None:
        if self.manager is None:
            return
        job = self.manager.get_job(job_id)
        if job is None:
            return

        def action(callback):
            def run(*_args):
                self.dismiss_dialog()
                callback(job_id)

            return run

        def copy_error(*_args):
            Clipboard.copy(job.error or "No error message.")
            self._set_status("Error message copied.")
            self.dismiss_dialog()

        def show_info(*_args):
            status = {
                JobStatus.ENQUEUED: S["status_enqueued"],
                JobStatus.STARTED: f"{job.progress * 100:.1f}%",
                JobStatus.COMPLETED: S["status_completed"],
                JobStatus.CANCELED: S["status_canceled"],
                JobStatus.FAILED: S["status_failed"],
            }.get(job.status, "")
            lines = [
                f"Title: {job.video.title}",
                f"Status: {status}",
                f"File: {job.file_path}",
            ]
            if job.error:
                lines.append(f"Error: {job.error}")
            self._show_message("Download details", "\n".join(lines))

        content = MDBoxLayout(orientation="vertical", spacing=dp(4), size_hint_y=None, adaptive_height=True)
        content.add_widget(self._wrap_label(job.video.title, size=14, bold=True, color="TEXT", halign="left"))
        content.add_widget(self._wrap_label(os.path.basename(job.file_path) or "", size=11, color="MUTED", halign="left"))
        if job.error:
            content.add_widget(self._wrap_label(job.error, size=11, color="MUTED", halign="left"))
        actions = [
            ("Cancel", action(self._manager_cancel)),
            ("Restart", action(self._manager_restart)),
            ("Open file", action(self._open_job)),
            ("Remove from list", action(self._manager_remove)),
        ]
        if job.error:
            actions.append(("Copy error message", copy_error))
        actions.append(("Details", show_info))
        for text, callback in actions:
            content.add_widget(
                self._button(text, callback, bg="BTN_DARK", fg="BTN_DARK_TEXT", height=dp(38))
            )
        self.dismiss_dialog()
        dlg = MDDialog(
            type="custom",
            title="Download actions",
            content_cls=content,
            buttons=[],
            auto_dismiss=True,
            md_bg_color=self._c("CARD"),
            radius=[dp(14), dp(14), dp(14), dp(14)],
        )
        self._dialog = dlg
        dlg.open()

    def _manager_cancel(self, job_id: int) -> None:
        if self.manager is not None:
            self.manager.cancel(job_id)

    def _manager_restart(self, job_id: int) -> None:
        if self.manager is not None:
            self.manager.restart(job_id)

    def _manager_remove(self, job_id: int) -> None:
        if self.manager is not None:
            self.manager.remove(job_id)

    # ---------- Settings and cookies ----------

    def _show_settings(self) -> None:
        self._close_modal()
        modal = SettingsModal(self)
        self._modal = modal
        modal.bind(on_dismiss=lambda *_: setattr(self, "_modal", None))
        modal.open()

    def _show_cookies(self) -> None:
        self._close_modal()
        modal = CookiesModal(self)
        self._modal = modal
        modal.bind(on_dismiss=lambda *_: setattr(self, "_modal", None))
        modal.open()

    def _close_modal(self) -> None:
        if self._modal is not None:
            try:
                self._modal.dismiss()
            except Exception:
                pass
            self._modal = None


def main() -> None:
    MobileDownloaderApp().run()


if __name__ == "__main__":
    main()
