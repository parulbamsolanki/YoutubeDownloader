"""Save the download list to a JSON file and load it on the next start."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, fields
from typing import Optional

from .models import DownloadJob, DownloadOption, JobStatus, VideoInfo


def queue_path(settings_path: str) -> str:
    """Queue file lives next to the settings file."""
    return os.path.join(os.path.dirname(settings_path), "queue.json")


def snapshot(jobs: list[DownloadJob]) -> list[dict]:
    """Turn jobs into JSON-safe dicts. Active jobs are saved as enqueued."""
    items: list[dict] = []
    for job in jobs:
        status = job.status
        if status in (JobStatus.ENQUEUED, JobStatus.STARTED):
            status = JobStatus.ENQUEUED
        items.append(
            {
                "video": asdict(job.video),
                "container": job.container,
                "quality_pref": job.quality_pref.value,
                "option": asdict(job.option) if job.option is not None else None,
                "file_path": job.file_path,
                "status": status.value,
                "progress": 1.0 if status == JobStatus.COMPLETED else job.progress,
                "error": job.error,
            }
        )
    return items


def save_jobs(jobs: list[DownloadJob], path: str) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(snapshot(jobs), handle, ensure_ascii=False, indent=1)
    except OSError:
        pass


def load_jobs(path: str) -> list[dict]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def video_from_dict(data: dict) -> Optional[VideoInfo]:
    if not isinstance(data, dict) or not data.get("id") or not data.get("url"):
        return None
    allowed = {f.name for f in fields(VideoInfo)}
    try:
        return VideoInfo(**{k: v for k, v in data.items() if k in allowed})
    except TypeError:
        return None


def option_from_dict(data: Optional[dict]) -> Optional[DownloadOption]:
    if not isinstance(data, dict):
        return None
    allowed = {f.name for f in fields(DownloadOption)}
    try:
        return DownloadOption(**{k: v for k, v in data.items() if k in allowed})
    except TypeError:
        return None
