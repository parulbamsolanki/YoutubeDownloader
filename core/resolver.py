from __future__ import annotations

import re
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, urlparse

from .log import ytdlp_logger
from .models import QueryKind, QueryResult, VideoInfo

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_PLAYLIST_ID_RE = re.compile(r"^(PL|UU|OL|LL|LM|WL|FL|RD)[A-Za-z0-9_-]+$")
_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
_HANDLE_RE = re.compile(r"^@[\w.\-]+$", re.UNICODE)


class ResolveError(Exception):
    """Raised when a query cannot be resolved."""


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def is_youtube_url(query: str) -> bool:
    query = query.strip()
    if "://" not in query:
        return False
    return _host(query) in YOUTUBE_HOSTS


def parse_video_id(query: str) -> Optional[str]:
    query = query.strip()
    if not query:
        return None

    if _VIDEO_ID_RE.fullmatch(query):
        return query

    url = query if "://" in query else f"https://{query}"
    host = _host(url)
    if host not in YOUTUBE_HOSTS:
        return None
    parsed = urlparse(url)
    path_parts = [p for p in parsed.path.split("/") if p]

    if host.endswith("youtu.be"):
        return path_parts[0] if path_parts and _VIDEO_ID_RE.fullmatch(path_parts[0]) else None

    if path_parts:
        if path_parts[0] == "watch":
            value = parse_qs(parsed.query).get("v", [None])[0]
            return value if value and _VIDEO_ID_RE.fullmatch(value) else None
        if path_parts[0] in ("shorts", "live", "embed", "v") and len(path_parts) >= 2:
            value = path_parts[1]
            return value if _VIDEO_ID_RE.fullmatch(value) else None
    return None


def parse_playlist_id(query: str) -> Optional[str]:
    query = query.strip()
    if not query:
        return None

    if _PLAYLIST_ID_RE.fullmatch(query):
        return query

    url = query if "://" in query else f"https://{query}"
    host = _host(url)
    if host not in YOUTUBE_HOSTS:
        return None
    parsed = urlparse(url)
    value = parse_qs(parsed.query).get("list", [None])[0]
    if value and _PLAYLIST_ID_RE.fullmatch(value):
        return value
    return None


def parse_channel(query: str):
    """Return a channel URL for channel inputs, else None."""
    query = query.strip()
    if not query:
        return None

    if _CHANNEL_ID_RE.fullmatch(query):
        return f"https://www.youtube.com/channel/{query}"
    if _HANDLE_RE.fullmatch(query):
        return f"https://www.youtube.com/{query}"

    url = query if "://" in query else f"https://{query}"
    host = _host(url)
    if host not in YOUTUBE_HOSTS:
        return None
    parsed = urlparse(url)
    path_parts = [p for p in parsed.path.split("/") if p]
    if not path_parts:
        return None
    if path_parts[0] == "channel" and len(path_parts) >= 2 and path_parts[1].startswith("UC"):
        return f"https://www.youtube.com/channel/{path_parts[1]}"
    if path_parts[0] in ("c", "user") and len(path_parts) >= 2:
        return f"https://www.youtube.com/{path_parts[0]}/{path_parts[1]}"
    if path_parts[0].startswith("@"):
        return f"https://www.youtube.com/{path_parts[0]}"
    return None


def classify_query(query: str) -> tuple[QueryKind, str]:
    """Classify an input query and return (kind, target).

    target is a search text, a video URL, a playlist URL, or a channel URL.
    """
    query = query.strip()
    if query.startswith("?"):
        return QueryKind.SEARCH, query[1:].strip()

    playlist_id = parse_playlist_id(query)
    if playlist_id:
        return QueryKind.PLAYLIST, f"https://www.youtube.com/playlist?list={playlist_id}"

    video_id = parse_video_id(query)
    if video_id:
        return QueryKind.VIDEO, f"https://www.youtube.com/watch?v={video_id}"

    channel_url = parse_channel(query)
    if channel_url:
        return QueryKind.CHANNEL, channel_url

    return QueryKind.SEARCH, query


def _best_thumbnail(data: dict[str, Any]) -> Optional[str]:
    thumbnails = data.get("thumbnails") or []
    best = None
    best_width = -1
    for thumb in thumbnails:
        if not isinstance(thumb, dict) or not thumb.get("url"):
            continue
        width = thumb.get("width") or 0
        if width > best_width:
            best_width = width
            best = thumb["url"]
    return best or data.get("thumbnail") or None


def video_from_entry(entry: dict[str, Any]) -> Optional[VideoInfo]:
    """Convert a yt-dlp entry dict into a VideoInfo."""
    if not isinstance(entry, dict):
        return None
    video_id = entry.get("id")
    if not video_id:
        return None
    video_id = str(video_id)
    url = entry.get("webpage_url") or entry.get("url") or ""
    if not url or not str(url).startswith("http"):
        url = f"https://www.youtube.com/watch?v={video_id}"
    title = entry.get("title") or video_id
    author = entry.get("uploader") or entry.get("channel") or entry.get("creator") or ""
    duration = entry.get("duration")
    thumbnail = _best_thumbnail(entry) or f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
    return VideoInfo(
        id=video_id,
        title=str(title),
        author=str(author),
        duration=float(duration) if duration is not None else None,
        thumbnail_url=thumbnail,
        url=str(url),
        upload_date=str(entry.get("upload_date") or "") or None,
        description=str(entry.get("description") or ""),
    )


class QueryResolver:
    """Resolve a URL, ID, or search text into a list of videos."""

    def __init__(
        self,
        ydl_factory: Optional[Callable[[dict[str, Any]], Any]] = None,
        cookies_file: Optional[str] = None,
        search_limit: int = 20,
        channel_limit: int = 50,
    ):
        self._ydl_factory = ydl_factory or self._default_ydl
        self.cookies_file = cookies_file
        self.search_limit = search_limit
        self.channel_limit = channel_limit

    @staticmethod
    def _default_ydl(params: dict[str, Any]):
        import yt_dlp

        return yt_dlp.YoutubeDL(params)

    def _params(self, flat: bool, playlist: bool, limit: Optional[int] = None) -> dict[str, Any]:
        params: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": not playlist,
            "extract_flat": "in_playlist" if flat else False,
            "socket_timeout": 20,
            "logger": ytdlp_logger(),
        }
        if limit:
            params["playlistend"] = limit
        if self.cookies_file and _file_exists(self.cookies_file):
            params["cookiefile"] = self.cookies_file
        return params

    def _extract(self, url: str, flat: bool, playlist: bool, limit: Optional[int] = None) -> dict[str, Any]:
        try:
            with self._ydl_factory(self._params(flat, playlist, limit)) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:  # yt-dlp raises DownloadError and others
            raise ResolveError(_clean_error(exc)) from exc
        if not isinstance(info, dict):
            raise ResolveError("Nothing found for this query.")
        return info

    def _resolve_video(self, url: str) -> QueryResult:
        info = self._extract(url, flat=False, playlist=False)
        if info.get("entries"):
            # A URL with a list was given, but it resolved to a playlist.
            entries = [video_from_entry(e) for e in info["entries"] if e]
            videos = [v for v in entries if v]
        else:
            video = video_from_entry(info)
            videos = [video] if video else []
        if not videos:
            raise ResolveError("Nothing found for this query.")
        return QueryResult(QueryKind.VIDEO, videos[0].title, videos)

    def _resolve_playlist(self, url: str) -> QueryResult:
        info = self._extract(url, flat=True, playlist=True)
        entries = info.get("entries") or []
        videos = [v for v in (video_from_entry(e) for e in entries if e) if v]
        title = info.get("title") or "Playlist"
        return QueryResult(QueryKind.PLAYLIST, f"Playlist: {title}", videos)

    def _resolve_channel(self, url: str) -> QueryResult:
        info = self._extract(url, flat=True, playlist=True, limit=self.channel_limit)
        entries = info.get("entries") or []
        videos = [v for v in (video_from_entry(e) for e in entries if e) if v]
        title = info.get("channel") or info.get("uploader") or info.get("title") or "Channel"
        return QueryResult(QueryKind.CHANNEL, f"Channel: {title}", videos)

    def _resolve_search(self, text: str) -> QueryResult:
        text = text.strip()
        if not text:
            return QueryResult(QueryKind.SEARCH, "Search: ", [])
        url = f"ytsearch{self.search_limit}:{text}"
        info = self._extract(url, flat=True, playlist=True)
        entries = info.get("entries") or []
        videos = [v for v in (video_from_entry(e) for e in entries if e) if v]
        return QueryResult(QueryKind.SEARCH, f"Search: {text}", videos)

    def resolve(self, query: str) -> QueryResult:
        query = (query or "").strip()
        if not query:
            raise ResolveError("Query is empty.")
        kind, target = classify_query(query)
        if kind == QueryKind.VIDEO:
            return self._resolve_video(target)
        if kind == QueryKind.PLAYLIST:
            return self._resolve_playlist(target)
        if kind == QueryKind.CHANNEL:
            return self._resolve_channel(target)
        return self._resolve_search(target)


def _file_exists(path: str) -> bool:
    import os

    return os.path.isfile(path)


def _clean_error(exc: Exception) -> str:
    message = str(exc).strip()
    message = re.sub(r"^ERROR:\s*", "", message)
    return message or exc.__class__.__name__
