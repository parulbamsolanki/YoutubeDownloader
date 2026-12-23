from __future__ import annotations

import os
import re
from typing import Optional

from .models import VideoInfo

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_MAX_NAME_LENGTH = 150


def sanitize_filename(name: str) -> str:
    """Remove characters that are not valid in a file name on Windows."""
    name = _INVALID_CHARS.sub("_", name)
    name = name.strip().rstrip(". ")
    if not name:
        return "video"
    if name.split(".")[0].upper() in _RESERVED_NAMES:
        name = "_" + name
    if len(name) > _MAX_NAME_LENGTH:
        name = name[:_MAX_NAME_LENGTH].rstrip(". ")
    return name or "video"


def _format_upload_date(value: Optional[str]) -> str:
    if not value:
        return ""
    value = str(value).strip()
    if re.fullmatch(r"\d{8}", value):
        return f"{value[0:4]}-{value[4:6]}-{value[6:8]}"
    return value


def apply(
    template: str,
    video: VideoInfo,
    container: str,
    number: Optional[str] = None,
) -> str:
    """Build a file name from a template and a video, with extension."""
    template = (template or "").strip() or "$title"

    text = template
    text = text.replace("$numc", number or "")
    text = text.replace("$num", f"[{number}]" if number is not None else "")
    text = text.replace("$id", video.id or "")
    text = text.replace("$title", video.title or "")
    text = text.replace("$author", video.author or "")
    text = text.replace("$uploadDate", _format_upload_date(video.upload_date))
    text = text.strip()

    name = sanitize_filename(text)
    ext = (container or "").strip().lstrip(".")
    return f"{name}.{ext}" if ext else name


def unique_path(path: str) -> str:
    """Return path, or path with ' (n)' added if the file already exists."""
    if not os.path.exists(path):
        return path
    directory = os.path.dirname(path)
    base = os.path.basename(path)
    stem, ext = os.path.splitext(base)
    n = 1
    while True:
        candidate = os.path.join(directory, f"{stem} ({n}){ext}")
        if not os.path.exists(candidate):
            return candidate
        n += 1


def ensure_parent_dir(path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def reserve_file(path: str) -> None:
    """Create an empty file so two jobs do not pick the same path."""
    ensure_parent_dir(path)
    with open(path, "wb"):
        pass
