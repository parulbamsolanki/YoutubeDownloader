from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class JobStatus(str, Enum):
    ENQUEUED = "enqueued"
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"


class QueryKind(str, Enum):
    VIDEO = "video"
    PLAYLIST = "playlist"
    CHANNEL = "channel"
    SEARCH = "search"
    AGGREGATE = "aggregate"


class QualityPreference(str, Enum):
    LOWEST = "lowest"
    UP_TO_360P = "360p"
    UP_TO_480P = "480p"
    UP_TO_720P = "720p"
    UP_TO_1080P = "1080p"
    HIGHEST = "highest"


QUALITY_DISPLAY = {
    QualityPreference.LOWEST: "Lowest quality",
    QualityPreference.UP_TO_360P: "≤ 360p",
    QualityPreference.UP_TO_480P: "≤ 480p",
    QualityPreference.UP_TO_720P: "≤ 720p",
    QualityPreference.UP_TO_1080P: "≤ 1080p",
    QualityPreference.HIGHEST: "Highest quality",
}

# Highest first, for the UI dropdown.
QUALITY_ORDER = [
    QualityPreference.HIGHEST,
    QualityPreference.UP_TO_1080P,
    QualityPreference.UP_TO_720P,
    QualityPreference.UP_TO_480P,
    QualityPreference.UP_TO_360P,
    QualityPreference.LOWEST,
]

MULTI_CONTAINERS = ["mp4", "webm", "mp3", "ogg", "m4a"]
AUDIO_CONTAINERS = {"mp3", "ogg", "m4a"}


def quality_from_value(value: str) -> QualityPreference:
    for pref in QualityPreference:
        if pref.value == value:
            return pref
    return QualityPreference.HIGHEST


def quality_display(pref: QualityPreference) -> str:
    return QUALITY_DISPLAY.get(pref, str(pref.value))


@dataclass
class VideoInfo:
    id: str
    title: str
    author: str = ""
    duration: Optional[float] = None
    thumbnail_url: Optional[str] = None
    url: str = ""
    upload_date: Optional[str] = None
    description: str = ""


@dataclass
class DownloadOption:
    container: str
    is_audio_only: bool
    quality_label: str
    max_height: Optional[int]
    is_upscaled: bool
    format_selector: str
    format_id: Optional[str] = None

    def display(self) -> str:
        kind = "Audio" if self.is_audio_only else (self.quality_label or "Video")
        text = f"{kind} • {self.container}"
        if self.is_upscaled:
            text += " (Upscaled)"
        return text


@dataclass
class QueryResult:
    kind: QueryKind
    title: str
    videos: list[VideoInfo]

    @staticmethod
    def aggregate(results: list["QueryResult"]) -> "QueryResult":
        if not results:
            raise ValueError("Cannot aggregate empty results.")
        if len(results) == 1:
            return results[0]
        seen: set[str] = set()
        videos: list[VideoInfo] = []
        for result in results:
            for video in result.videos:
                if video.id not in seen:
                    seen.add(video.id)
                    videos.append(video)
        return QueryResult(QueryKind.AGGREGATE, f"{len(results)} queries", videos)


@dataclass
class DownloadJob:
    id: int
    video: VideoInfo
    container: str
    quality_pref: QualityPreference = QualityPreference.HIGHEST
    option: Optional[DownloadOption] = None
    file_path: str = ""
    status: JobStatus = JobStatus.ENQUEUED
    progress: float = 0.0
    error: Optional[str] = None
    speed: Optional[float] = None
    eta: Optional[int] = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
