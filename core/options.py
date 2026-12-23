from __future__ import annotations

from typing import Any, Optional

from .models import (
    AUDIO_CONTAINERS,
    DownloadOption,
    QualityPreference,
)

VIDEO_CONTAINERS = {"mp4", "webm", "mkv"}
# Audio-only formats we offer, mapped to their container name.
AUDIO_ONLY_CONTAINERS = ["mp3", "ogg", "m4a", "webm"]


def _is_audio_only(fmt: dict[str, Any]) -> bool:
    vcodec = fmt.get("vcodec")
    acodec = fmt.get("acodec")
    has_video = vcodec not in (None, "none")
    has_audio = acodec not in (None, "none")
    return has_audio and not has_video


def _is_video(fmt: dict[str, Any]) -> bool:
    return fmt.get("vcodec") not in (None, "none") and bool(fmt.get("height"))


def _is_audio(fmt: dict[str, Any]) -> bool:
    return fmt.get("acodec") not in (None, "none")


def _ext(fmt: dict[str, Any]) -> str:
    return (fmt.get("ext") or "").lower()


def _height(fmt: dict[str, Any]) -> int:
    try:
        return int(fmt.get("height") or 0)
    except (TypeError, ValueError):
        return 0


def _sort_key_video(fmt: dict[str, Any]) -> tuple:
    return (_height(fmt), fmt.get("fps") or 0, fmt.get("tbr") or 0)


def _sort_key_audio(fmt: dict[str, Any]) -> tuple:
    return (fmt.get("abr") or fmt.get("tbr") or 0,)


def _quality_label(fmt: dict[str, Any]) -> str:
    height = _height(fmt)
    if not height:
        return fmt.get("format_note") or "Video"
    fps = fmt.get("fps")
    label = f"{height}p"
    if fps and float(fps) >= 50:
        label += f"{round(float(fps))}"
    return label


def _is_upscaled(fmt: dict[str, Any]) -> bool:
    if fmt.get("is_upscaled"):
        return True
    note = str(fmt.get("format_note") or "").lower()
    return "upscal" in note


def _best_audio(audio_formats: list[dict[str, Any]], prefer_ext: Optional[str] = None):
    if not audio_formats:
        return None
    # An MP4 video uses an m4a audio stream; a WebM video uses WebM audio.
    if prefer_ext == "mp4":
        prefer_ext = "m4a"
    return sorted(
        audio_formats,
        key=lambda f: (
            _ext(f) == prefer_ext if prefer_ext else False,
            _sort_key_audio(f),
        ),
        reverse=True,
    )[0]


def get_options(info: dict[str, Any]) -> list[DownloadOption]:
    """Build the list of download options from a yt-dlp info dict."""
    formats = [f for f in (info.get("formats") or []) if isinstance(f, dict)]
    video_formats = sorted((f for f in formats if _is_video(f)), key=_sort_key_video, reverse=True)
    audio_formats = sorted((f for f in formats if _is_audio_only(f)), key=_sort_key_audio, reverse=True)
    if not audio_formats:
        # Some extractors do not mark audio-only cleanly. Fall back to any audio.
        audio_formats = sorted(
            (f for f in formats if _is_audio(f) and not _is_video(f)),
            key=_sort_key_audio,
            reverse=True,
        )

    options: list[DownloadOption] = []
    seen: set[tuple] = set()

    def add(option: DownloadOption) -> None:
        key = (option.quality_label, option.is_upscaled, option.container, option.is_audio_only)
        if key not in seen:
            seen.add(key)
            options.append(option)

    for video_fmt in video_formats:
        ext = _ext(video_fmt)
        if ext not in VIDEO_CONTAINERS:
            continue
        vcodec = video_fmt.get("acodec")
        selector = str(video_fmt.get("format_id") or "")
        if not selector:
            continue

        if vcodec not in (None, "none"):
            # Muxed stream: already has audio.
            add(
                DownloadOption(
                    container=ext,
                    is_audio_only=False,
                    quality_label=_quality_label(video_fmt),
                    max_height=_height(video_fmt) or None,
                    is_upscaled=_is_upscaled(video_fmt),
                    format_selector=selector,
                    format_id=selector,
                )
            )
            continue

        audio_fmt = _best_audio(audio_formats, prefer_ext=ext)
        if audio_fmt and audio_fmt.get("format_id"):
            selector = f"{selector}+{audio_fmt['format_id']}"
        add(
            DownloadOption(
                container=ext,
                is_audio_only=False,
                quality_label=_quality_label(video_fmt),
                max_height=_height(video_fmt) or None,
                is_upscaled=_is_upscaled(video_fmt),
                format_selector=selector,
                format_id=str(video_fmt.get("format_id") or ""),
            )
        )

    # Audio-only options. MP3 and OGG are converted by FFmpeg later.
    if audio_formats or video_formats:
        add(
            DownloadOption(
                container="mp3",
                is_audio_only=True,
                quality_label="Audio",
                max_height=None,
                is_upscaled=False,
                format_selector="bestaudio/best",
            )
        )
        add(
            DownloadOption(
                container="ogg",
                is_audio_only=True,
                quality_label="Audio",
                max_height=None,
                is_upscaled=False,
                format_selector="bestaudio/best",
            )
        )
        add(
            DownloadOption(
                container="m4a",
                is_audio_only=True,
                quality_label="Audio",
                max_height=None,
                is_upscaled=False,
                format_selector="bestaudio[ext=m4a]/bestaudio/best",
            )
        )
        webm_audio = _best_audio(audio_formats, prefer_ext="webm")
        if webm_audio:
            add(
                DownloadOption(
                    container="webm",
                    is_audio_only=True,
                    quality_label="Audio",
                    max_height=None,
                    is_upscaled=False,
                    format_selector="bestaudio[ext=webm]/bestaudio/best",
                )
            )

    return options


def needs_ffmpeg(option: DownloadOption, subtitles: bool = False) -> bool:
    """True when this option needs FFmpeg to make the final file."""
    if option.is_audio_only:
        # MP3 and OGG need a converter. M4A and WebM audio are downloaded as-is.
        return option.container in ("mp3", "ogg")
    if "+" in option.format_selector:
        return True
    return bool(subtitles)


AVOID_FFMPEG_CONTAINERS = {"mp4", "m4a", "webm"}


def pick_best(
    options: list[DownloadOption],
    container: str,
    quality_pref: QualityPreference | str,
    allow_ffmpeg: bool = True,
    subtitles: bool = False,
) -> Optional[DownloadOption]:
    """Pick the best option for a container and quality preference."""
    if isinstance(quality_pref, str):
        try:
            quality_pref = QualityPreference(quality_pref)
        except ValueError:
            quality_pref = QualityPreference.HIGHEST

    matching = [o for o in options if o.container == container]
    if not allow_ffmpeg:
        matching = [o for o in matching if not needs_ffmpeg(o, subtitles)]
    if not matching:
        return None

    if container in AUDIO_CONTAINERS or all(o.is_audio_only for o in matching):
        return matching[0]

    ordered = sorted(matching, key=lambda o: o.max_height or 0)

    if quality_pref == QualityPreference.HIGHEST:
        return ordered[-1]
    if quality_pref == QualityPreference.LOWEST:
        return ordered[0]

    limit = int(quality_pref.value.rstrip("p"))
    under = [o for o in ordered if (o.max_height or 0) <= limit]
    return under[-1] if under else ordered[0]
