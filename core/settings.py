from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional

from .models import QualityPreference


def default_settings_path() -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home())
        return os.path.join(base, "YtDlpTk", "settings.json")
    if sys.platform == "darwin":
        return os.path.join(str(Path.home()), "Library", "Application Support", "ytdlp-tk", "settings.json")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(str(Path.home()), ".config")
    return os.path.join(base, "ytdlp-tk", "settings.json")


def default_download_dir() -> str:
    videos = os.path.join(str(Path.home()), "Videos")
    return videos if os.path.isdir(videos) else str(Path.home())


@dataclass
class Settings:
    download_dir: str = ""
    last_container: str = "mp4"
    last_quality: str = QualityPreference.HIGHEST.value
    file_name_template: str = "$title"
    parallel_limit: int = 2
    skip_existing_files: bool = True
    inject_subtitles: bool = True
    inject_tags: bool = True
    inject_language_audio: bool = False
    ffmpeg_path: Optional[str] = None
    cookies_file: Optional[str] = None
    theme: str = "light"
    preset: str = "custom"

    def __post_init__(self) -> None:
        if not self.download_dir:
            self.download_dir = default_download_dir()
        self.normalize()

    def normalize(self) -> None:
        try:
            self.parallel_limit = max(1, min(10, int(self.parallel_limit)))
        except (TypeError, ValueError):
            self.parallel_limit = 2
        if not self.file_name_template or not self.file_name_template.strip():
            self.file_name_template = "$title"
        if self.last_container not in ("mp4", "webm", "mp3", "ogg", "m4a"):
            self.last_container = "mp4"
        try:
            QualityPreference(self.last_quality)
        except ValueError:
            self.last_quality = QualityPreference.HIGHEST.value
        if self.theme not in ("light", "dark", "midnight", "emerald", "sunset", "graphite"):
            self.theme = "light"
        if self.preset not in ("custom", "best_mp4_subs", "mp4_720", "mp3_192", "m4a_audio"):
            self.preset = "custom"

    @classmethod
    def load(cls, path: Optional[str] = None) -> "Settings":
        path = path or default_settings_path()
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        allowed = {f.name for f in fields(cls)}
        clean = {k: v for k, v in data.items() if k in allowed}
        try:
            return cls(**clean)
        except TypeError:
            return cls()

    def save(self, path: Optional[str] = None) -> None:
        path = path or default_settings_path()
        self.normalize()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(asdict(self), handle, indent=2, ensure_ascii=False)
        except OSError:
            pass
