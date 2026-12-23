from __future__ import annotations

import os
import time
from collections import deque
from typing import Any, Callable, Optional

from .ffmpeg import ffmpeg_works, find_ffmpeg, install_ytdlp_ffmpeg_env_hook
from .log import get_logger, ytdlp_logger
from .models import (
    DownloadJob,
    DownloadOption,
    VideoInfo,
)
from .options import get_options, needs_ffmpeg, pick_best
from .resolver import video_from_entry


class DownloadCanceled(Exception):
    pass


class DownloadError(Exception):
    pass


def _base_params(cookies_file: Optional[str] = None) -> dict[str, Any]:
    params: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
        "logger": ytdlp_logger(),
    }
    if cookies_file and os.path.isfile(cookies_file):
        params["cookiefile"] = cookies_file
    return params


def extract_info(url: str, cookies_file: Optional[str] = None) -> dict[str, Any]:
    import yt_dlp

    try:
        with yt_dlp.YoutubeDL(_base_params(cookies_file)) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise DownloadError(str(exc)) from exc
    if not isinstance(info, dict):
        raise DownloadError("Nothing found for this video.")
    return info


def get_options_for_url(
    url: str, cookies_file: Optional[str] = None
) -> tuple[VideoInfo, list[DownloadOption]]:
    """Fetch video metadata and available download options."""
    info = extract_info(url, cookies_file)
    if info.get("entries"):
        entries = [e for e in info["entries"] if e]
        if not entries:
            raise DownloadError("Nothing found for this video.")
        info = entries[0]
    video = video_from_entry(info)
    if video is None:
        raise DownloadError("Nothing found for this video.")
    return video, get_options(info)


def _needs_ffmpeg(option: DownloadOption, subtitles: bool) -> bool:
    return needs_ffmpeg(option, subtitles)


def _build_download_params(
    job: DownloadJob,
    option: DownloadOption,
    cookies_file: Optional[str],
    inject_subtitles: bool,
    ffmpeg_path: Optional[str],
    hook: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    stem = os.path.splitext(job.file_path)[0]
    had_ext = bool(os.path.splitext(job.file_path)[1])
    outtmpl = (stem + ".%(ext)s") if had_ext else (job.file_path + ".%(ext)s")

    params: dict[str, Any] = {
        "outtmpl": {"default": outtmpl},
        "format": option.format_selector,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "continuedl": True,
        "retries": 3,
        "progress_hooks": [hook],
        "logger": ytdlp_logger(),
    }
    if ffmpeg_path:
        params["ffmpeg_location"] = ffmpeg_path
    if cookies_file and os.path.isfile(cookies_file):
        params["cookiefile"] = cookies_file

    postprocessors: list[dict[str, Any]] = []
    if option.is_audio_only:
        # M4A and WebM audio are saved as downloaded, so they work without
        # FFmpeg. Only MP3 and OGG need a converter.
        if option.container == "mp3":
            postprocessors.append(
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
            )
        elif option.container == "ogg":
            postprocessors.append(
                {"key": "FFmpegExtractAudio", "preferredcodec": "vorbis", "preferredquality": "192"}
            )
    else:
        params["merge_output_format"] = option.container
        if inject_subtitles:
            params["writesubtitles"] = True
            params["writeautomaticsub"] = True
            # English only, exact codes. "all" and translated tracks (for
            # example "en-de") make YouTube answer with HTTP 429.
            params["subtitleslangs"] = ["en", "en-US", "en-GB"]
            # FFmpeg can read vtt and srt. Other formats (srv3, ttml, json3)
            # make FFmpeg fail with "Invalid data found when processing input".
            params["subtitlesformat"] = "vtt/srt"
            postprocessors.append({"key": "FFmpegEmbedSubtitle"})

    if postprocessors:
        params["postprocessors"] = postprocessors
    return params


def _cleanup_partial(job: DownloadJob, keep_partial: bool = False) -> None:
    """Remove files left by a stopped download.

    With keep_partial=True, keep yt-dlp's .part and .ytdl files, so the next
    attempt resumes from the last byte. Subtitle files and the final file are
    still removed.
    """
    directory = os.path.dirname(os.path.abspath(job.file_path))
    stem = os.path.splitext(os.path.basename(job.file_path))[0]
    try:
        if os.path.isfile(job.file_path):
            os.remove(job.file_path)
    except OSError:
        pass
    try:
        names = os.listdir(directory)
    except OSError:
        return
    subtitle_exts = {".vtt", ".srt", ".ass", ".lrc"}
    for name in names:
        path = os.path.join(directory, name)
        if not name.startswith(stem + ".") or not os.path.isfile(path):
            continue
        ext = os.path.splitext(name)[1].lower()
        is_subtitle = ext in subtitle_exts or any(
            name.endswith(suffix + ".part") for suffix in subtitle_exts
        )
        if keep_partial and not is_subtitle:
            continue
        if ext in {
            ".part", ".ytdl", ".temp", ".mp3", ".ogg", ".m4a", ".mp4", ".webm", ".mkv",
            ".vtt", ".srt", ".ass", ".lrc",
        }:
            try:
                os.remove(path)
            except OSError:
                pass


def _is_retryable(message: str) -> bool:
    """True for network and URL-expiry errors that a fresh attempt can fix."""
    lower = message.lower()
    return any(
        marker in lower
        for marker in (
            "http error 403",
            "http error 429",
            "http error 5",
            "unable to download video data",
            "timed out",
            "timeout",
            "connection",
            "remote end closed",
            "incompleteread",
            "eof occurred",
            "temporary failure",
        )
    )


_MAX_RESUME_RETRIES = 2
_RESUME_RETRY_DELAY = 2.0


def _format_size(fmt: dict[str, Any], duration: Any) -> Optional[float]:
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    if isinstance(size, (int, float)) and size > 0:
        return float(size)
    tbr = fmt.get("tbr")
    if not tbr:
        tbr = (fmt.get("vbr") or 0) + (fmt.get("abr") or 0)
    if isinstance(tbr, (int, float)) and tbr > 0 and isinstance(duration, (int, float)) and duration > 0:
        return float(tbr) * 1000.0 / 8.0 * float(duration)
    return None


def download_job(
    job: DownloadJob,
    settings: Any,
    progress_cb: Optional[Callable[[float], None]] = None,
) -> str:
    """Download the job with yt-dlp and return the final file path."""
    import yt_dlp

    cookies_file = getattr(settings, "cookies_file", None)
    prefer_subtitles = bool(getattr(settings, "inject_subtitles", True))
    ffmpeg_path = find_ffmpeg(getattr(settings, "ffmpeg_path", None))

    has_ffmpeg = bool(ffmpeg_path) and ffmpeg_works(ffmpeg_path)
    if not has_ffmpeg:
        # A missing or broken FFmpeg must not reach yt-dlp.
        ffmpeg_path = None
        # Subtitles need FFmpeg to join them to the video.
        prefer_subtitles = False
    else:
        install_ytdlp_ffmpeg_env_hook()

    option = job.option
    if option is None:
        info = extract_info(job.video.url, cookies_file)
        options = get_options(info)
        option = pick_best(
            options,
            job.container,
            job.quality_pref,
            allow_ffmpeg=has_ffmpeg,
            subtitles=prefer_subtitles,
        )
        if option is None:
            raise DownloadError(f"No suitable format found for container '{job.container}'.")
        job.option = option

    if _needs_ffmpeg(option, prefer_subtitles) and not has_ffmpeg:
        raise DownloadError(
            "This format needs FFmpeg, but FFmpeg was not found. Pick a single-file format instead."
        )

    os.makedirs(os.path.dirname(os.path.abspath(job.file_path)), exist_ok=True)

    # Dialogs reserve the target path with an empty file. If that placeholder
    # stays, yt-dlp sees the final file and skips the download.
    try:
        if os.path.isfile(job.file_path) and os.path.getsize(job.file_path) == 0:
            os.remove(job.file_path)
    except OSError:
        pass

    # A "video+audio" selector downloads two files. Weight each phase by its
    # byte size so the bar shows the real share of each stream.
    selector_ids = [part.strip() for part in option.format_selector.split("+")]
    total_phases = max(1, len(selector_ids))
    phase_sizes: list[Optional[float]] = [None] * total_phases
    downloaded: list[float] = [0.0] * total_phases
    state: dict[str, Any] = {"idx": 0, "active": False, "last_emit": 0.0, "start": 0.0}
    samples: deque[tuple[float, float]] = deque()

    subtitle_exts = {".vtt", ".srt", ".ass", ".lrc", ".ttml", ".srv3", ".json3"}

    def is_auxiliary(data: dict[str, Any]) -> bool:
        # Subtitles download through the same progress hook before the video.
        # They must not count as a video/audio phase.
        info = data.get("info_dict") or {}
        filename = str(data.get("filename") or info.get("filename") or "")
        ext = os.path.splitext(filename)[1].lower()
        if ext in subtitle_exts:
            return True
        sub_ext = str(info.get("ext") or "").lower()
        return not info.get("format_id") and f".{sub_ext}" in subtitle_exts

    def current_fraction() -> Optional[float]:
        known = [s for s in phase_sizes if s and s > 0]
        if known:
            average = sum(known) / len(known)
            full = [s if s and s > 0 else average for s in phase_sizes]
            total = sum(full)
            if total <= 0:
                return None
            done = sum(min(downloaded[i], full[i]) for i in range(total_phases))
            return min(0.99, done / total)
        total = sum(downloaded)
        if total <= 0:
            return None
        # No sizes at all: fall back to equal phase weights.
        idx = min(state["idx"], total_phases - 1)
        phase_total = max(downloaded[idx], 1.0)
        within = min(1.0, downloaded[idx] / phase_total) if phase_total else 0.0
        return min(0.99, (idx + within) / total_phases)

    def reset_run() -> None:
        for i in range(total_phases):
            phase_sizes[i] = None
            downloaded[i] = 0.0
        state["idx"] = 0
        state["active"] = False
        state["last_emit"] = 0.0
        samples.clear()

    def hook(data: dict[str, Any]) -> None:
        if job.cancel_event.is_set():
            raise DownloadCanceled()
        if is_auxiliary(data):
            return
        status = data.get("status")
        if status == "downloading":
            state["active"] = True
            idx = min(state["idx"], total_phases - 1)
            total_phase = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            if total_phase and not phase_sizes[idx]:
                phase_sizes[idx] = float(total_phase)
            downloaded[idx] = float(data.get("downloaded_bytes") or 0)
            now = time.monotonic()

            if all(s and s > 0 for s in phase_sizes):
                total_bytes: Optional[float] = float(sum(s for s in phase_sizes if s))
            else:
                known = [s for s in phase_sizes if s and s > 0]
                if known:
                    avg = sum(known) / len(known)
                    total_bytes = float(sum(s if s and s > 0 else avg for s in phase_sizes))
                else:
                    total_bytes = None

            done = sum(downloaded)
            job.speed = None
            job.eta = None
            if total_bytes and total_bytes > 0:
                samples.append((now, done))
                while len(samples) > 2 and now - samples[0][0] > 5.0:
                    samples.popleft()
                speed: Optional[float] = None
                if len(samples) >= 2:
                    dt = samples[-1][0] - samples[0][0]
                    db = samples[-1][1] - samples[0][1]
                    if dt >= 0.1 and db > 0:
                        speed = db / dt
                if speed is None:
                    elapsed = now - state["start"]
                    if elapsed >= 0.5 and done > 0:
                        speed = done / elapsed
                if speed is None:
                    stream_speed = data.get("speed")
                    if isinstance(stream_speed, (int, float)) and stream_speed > 0:
                        speed = float(stream_speed)
                job.speed = speed if speed and speed > 0 else None
                if job.speed:
                    job.eta = int(round(max(0.0, total_bytes - done) / job.speed))
            else:
                speed_val = data.get("speed")
                job.speed = (
                    float(speed_val)
                    if isinstance(speed_val, (int, float)) and speed_val > 0
                    else None
                )
                eta_val = data.get("eta")
                job.eta = (
                    int(eta_val)
                    if isinstance(eta_val, (int, float)) and eta_val >= 0
                    else None
                )

            fraction = current_fraction()
            if fraction is None:
                return
            if fraction > job.progress:
                job.progress = fraction
                state["last_emit"] = now
                if progress_cb:
                    progress_cb(job.progress)
            elif job.progress > 0 and now - state["last_emit"] >= 0.4:
                state["last_emit"] = now
                if progress_cb:
                    progress_cb(job.progress)
        elif status == "finished":
            job.speed = None
            job.eta = None
            if state["active"]:
                state["active"] = False
                idx = min(state["idx"], total_phases - 1)
                if phase_sizes[idx]:
                    downloaded[idx] = max(downloaded[idx], phase_sizes[idx])
                state["idx"] = min(idx + 1, total_phases - 1)
                samples.clear()
                fraction = current_fraction()
                if fraction is not None and fraction > job.progress:
                    job.progress = fraction
                    if progress_cb:
                        progress_cb(fraction)

    def run(inject_subtitles: bool) -> None:
        reset_run()
        params = _build_download_params(
            job,
            option,
            cookies_file,
            inject_subtitles,
            ffmpeg_path,
            hook,
        )
        with yt_dlp.YoutubeDL(params) as ydl:
            info = ydl.extract_info(job.video.url, download=False)
            if total_phases > 1 and isinstance(info, dict):
                by_id = {
                    str(f.get("format_id")): f
                    for f in (info.get("formats") or [])
                    if isinstance(f, dict)
                }
                duration = info.get("duration")
                for i, format_id in enumerate(selector_ids):
                    fmt = by_id.get(format_id)
                    if fmt:
                        phase_sizes[i] = _format_size(fmt, duration)
            state["start"] = time.monotonic()
            samples.clear()
            if isinstance(info, dict):
                ydl.process_ie_result(info, download=True)
            else:
                ydl.download([job.video.url])

    log = get_logger()
    use_subtitles = prefer_subtitles
    retries_left = _MAX_RESUME_RETRIES
    try:
        while True:
            try:
                run(use_subtitles)
                break
            except yt_dlp.utils.DownloadError as exc:
                if job.cancel_event.is_set():
                    raise DownloadCanceled() from exc
                message = str(exc)
                # A subtitle error must not fail the video download.
                subtitle_error = use_subtitles and (
                    "Unable to download video subtitles" in message
                    or "Invalid data found when processing input" in message
                    or "unable to embed subtitle" in message.lower()
                )
                if subtitle_error:
                    use_subtitles = False
                    _cleanup_partial(job, keep_partial=True)
                    continue
                if retries_left > 0 and _is_retryable(message):
                    # The download link may be expired or rate limited.
                    # Keep the .part file and fetch a new link from YouTube.
                    retries_left -= 1
                    log.warning(
                        "Download interrupted, resuming (%s retries left): %s",
                        retries_left,
                        message,
                    )
                    _cleanup_partial(job, keep_partial=True)
                    if job.cancel_event.wait(_RESUME_RETRY_DELAY):
                        raise DownloadCanceled() from exc
                    continue
                raise
    except BaseException as exc:
        keep = not (job.cancel_event.is_set() or isinstance(exc, DownloadCanceled))
        _cleanup_partial(job, keep_partial=keep)
        if job.cancel_event.is_set() or isinstance(exc, DownloadCanceled):
            raise DownloadCanceled() from exc
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        message = str(exc).strip()
        if message.startswith("ERROR:"):
            message = message[len("ERROR:"):].strip()
        raise DownloadError(message or exc.__class__.__name__) from exc

    # yt-dlp writes the real container extension. Keep the job path in sync
    # in case it is different from the chosen container.
    if not os.path.isfile(job.file_path):
        directory = os.path.dirname(os.path.abspath(job.file_path))
        stem = os.path.splitext(os.path.basename(job.file_path))[0]
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            names = []
        for name in names:
            if not name.startswith(stem + "."):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext in subtitle_exts or ext in (".part", ".ytdl", ".temp"):
                continue
            candidate = os.path.join(directory, name)
            if os.path.isfile(candidate):
                job.file_path = candidate
                break

    job.speed = None
    job.eta = None
    if progress_cb:
        progress_cb(1.0)
    return job.file_path
