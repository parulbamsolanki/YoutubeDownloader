from __future__ import annotations

import base64
import os
import threading
import time
from typing import Optional

from .models import VideoInfo

COMMENT_TEMPLATE = (
    "Downloaded using YoutubeDownloader (Python port)\n"
    "Video: {title}\n"
    "Video URL: {url}\n"
    "Channel: {author}"
)

_mb_lock = threading.Lock()
_mb_last = 0.0


def _fetch_bytes(url: str) -> Optional[bytes]:
    try:
        import requests

        response = requests.get(url, timeout=15, headers={"User-Agent": "YoutubeDownloader/0.1.0"})
        if response.ok and response.content:
            return response.content
    except Exception:
        pass
    return None


def _musicbrainz_lookup(video: VideoInfo) -> Optional[dict[str, str]]:
    """Find a recording whose title and artist both match the video title."""
    global _mb_last
    try:
        import requests

        with _mb_lock:
            wait = 0.25 - (time.monotonic() - _mb_last)
            if wait > 0:
                time.sleep(wait)
            _mb_last = time.monotonic()

        response = requests.get(
            "https://musicbrainz.org/ws/2/recording/",
            params={
                "version": "2",
                "fmt": "json",
                "dismax": "true",
                "limit": "100",
                "query": video.title,
            },
            headers={"User-Agent": "YoutubeDownloader/0.1.0 (https://github.com/Tyrrrz/YoutubeDownloader)"},
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
    except Exception:
        return None

    title_lower = video.title.lower()
    author_lower = (video.author or "").lower()
    for rec in data.get("recordings") or []:
        credits = rec.get("artist-credit") or []
        if not credits:
            continue
        credit = credits[0] or {}
        artist = (credit.get("name") or "").strip()
        rec_title = (rec.get("title") or "").strip()
        if not artist or not rec_title:
            continue
        if rec_title.lower() in title_lower and (
            artist.lower() in title_lower or artist.lower() in author_lower
        ):
            releases = rec.get("releases") or []
            album = ((releases[0] or {}).get("title") or "").strip() if releases else ""
            artist_sort = ((credit.get("artist") or {}).get("sort-name") or "").strip()
            return {"artist": artist, "title": rec_title, "album": album, "artist_sort": artist_sort}
    return None


def _tag_id3(audio, video: VideoInfo, comment: str) -> None:
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    tags["TIT2"] = video.title
    if video.author:
        tags["TPE1"] = video.author
    tags["COMM"] = comment
    if video.description:
        tags["TIT3"] = video.description


def _tag_mp4(audio, video: VideoInfo, comment: str) -> None:
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    tags["\xa9nam"] = video.title
    if video.author:
        tags["\xa9ART"] = video.author
    tags["\xa9cmt"] = comment
    if video.description:
        tags["desc"] = video.description


def _tag_vorbis(audio, video: VideoInfo, comment: str) -> None:
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    tags["title"] = video.title
    if video.author:
        tags["artist"] = video.author
    tags["comment"] = comment


def inject_tags(file_path: str, video: VideoInfo, use_musicbrainz: bool = True) -> None:
    """Write title, author, comment, cover art, and optional MusicBrainz data."""
    try:
        import mutagen
    except Exception:
        return
    audio = mutagen.File(file_path)
    if audio is None:
        return

    comment = COMMENT_TEMPLATE.format(title=video.title, url=video.url, author=video.author)
    lowered = file_path.lower()
    try:
        if lowered.endswith(".mp3"):
            _tag_id3(audio, video, comment)
        elif lowered.endswith(".m4a") or lowered.endswith(".mp4"):
            _tag_mp4(audio, video, comment)
        else:
            _tag_vorbis(audio, video, comment)
    except Exception:
        pass

    if use_musicbrainz:
        match = _musicbrainz_lookup(video)
        if match:
            try:
                if lowered.endswith(".mp3"):
                    audio.tags["TIT2"] = match["title"]
                    audio.tags["TPE1"] = match["artist"]
                    if match["album"]:
                        audio.tags["TALB"] = match["album"]
                    if match["artist_sort"]:
                        audio.tags["TSOP"] = match["artist_sort"]
                elif lowered.endswith((".m4a", ".mp4")):
                    audio.tags["\xa9nam"] = match["title"]
                    audio.tags["\xa9ART"] = match["artist"]
                    if match["album"]:
                        audio.tags["\xa9alb"] = match["album"]
                else:
                    audio.tags["title"] = match["title"]
                    audio.tags["artist"] = match["artist"]
                    if match["album"]:
                        audio.tags["album"] = match["album"]
            except Exception:
                pass

    cover = _fetch_bytes(video.thumbnail_url) if video.thumbnail_url else None
    if cover:
        try:
            if lowered.endswith(".mp3"):
                from mutagen.id3 import APIC

                audio.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))
            elif lowered.endswith((".m4a", ".mp4")):
                from mutagen.mp4 import MP4Cover

                audio.tags["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
            elif hasattr(audio, "add_picture"):
                from mutagen.flac import Picture

                picture = Picture()
                picture.type = 3
                picture.mime = "image/jpeg"
                picture.data = cover
                audio.add_picture(picture)
            else:
                from mutagen.flac import Picture

                picture = Picture()
                picture.type = 3
                picture.mime = "image/jpeg"
                picture.data = cover
                audio.tags["metadata_block_picture"] = [
                    base64.b64encode(picture.write()).decode("ascii")
                ]
        except Exception:
            pass

    try:
        audio.save()
    except Exception:
        pass
