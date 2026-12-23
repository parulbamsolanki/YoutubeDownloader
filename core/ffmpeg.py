from __future__ import annotations

import io
import os
import platform
import shutil
import subprocess
import sys
import zipfile
from typing import Callable, Optional

FFMPEG_VERSION = "8.1"
FFMPEG_URL_TEMPLATE = "https://github.com/Tyrrrz/FFmpegBin/releases/download/{version}/ffmpeg-{os}-{arch}.zip"

# On Android, p4a sets LD_LIBRARY_PATH to nativeLibraryDir, which contains
# Python's OpenSSL 3 libcrypto.so/libssl.so. System libraries loaded by FFmpeg
# (via libmediandk.so / libcamera2ndk.so) expect Android's BoringSSL symbols
# such as OpenSSL_add_all_algorithms. When set, FFmpeg subprocesses use this
# isolated LD_LIBRARY_PATH (containing only FFmpeg's own .so dependencies).
_ffmpeg_ld_library_path: Optional[str] = None
_ytdlp_hook_installed = False


class FFmpegError(Exception):
    pass


def set_ffmpeg_ld_library_path(path: Optional[str]) -> None:
    """Override LD_LIBRARY_PATH for FFmpeg subprocesses (None = inherit)."""
    global _ffmpeg_ld_library_path
    _ffmpeg_ld_library_path = path


def ffmpeg_ld_library_path() -> Optional[str]:
    """Return the configured isolated LD_LIBRARY_PATH for FFmpeg, if any."""
    return _ffmpeg_ld_library_path


def _apply_ffmpeg_env(env: dict[str, str]) -> dict[str, str]:
    if _ffmpeg_ld_library_path:
        env["LD_LIBRARY_PATH"] = _ffmpeg_ld_library_path
    else:
        env.pop("LD_LIBRARY_PATH", None)
    env.pop("LD_PRELOAD", None)
    return env


def ffmpeg_env() -> Optional[dict[str, str]]:
    """Return a sanitized env dict for FFmpeg subprocesses, or None to inherit."""
    if _ffmpeg_ld_library_path is None:
        return None
    return _apply_ffmpeg_env(os.environ.copy())


def _is_ffmpeg_command(args: object) -> bool:
    if not isinstance(args, (list, tuple)) or not args:
        return False
    exe = os.path.basename(str(args[0])).lower()
    return exe in ("ffmpeg", "ffmpeg.exe", "ffprobe", "ffprobe.exe", "libffmpegbin.so")


def install_ytdlp_ffmpeg_env_hook() -> None:
    """Ensure yt-dlp spawns FFmpeg with the isolated LD_LIBRARY_PATH on Android."""
    global _ytdlp_hook_installed
    if _ytdlp_hook_installed or _ffmpeg_ld_library_path is None:
        return
    from yt_dlp.utils import Popen

    orig_init = Popen.__init__

    def patched_init(self, args, *remaining, env=None, **kwargs):
        if _ffmpeg_ld_library_path is not None and _is_ffmpeg_command(args):
            target_env = os.environ.copy() if env is None else dict(env)
            env = _apply_ffmpeg_env(target_env)
        return orig_init(self, args, *remaining, env=env, **kwargs)

    Popen.__init__ = patched_init
    _ytdlp_hook_installed = True


def ffmpeg_filename() -> str:
    return "ffmpeg.exe" if os.name == "nt" else "ffmpeg"


def find_ffmpeg(custom_path: Optional[str] = None) -> Optional[str]:
    """Find FFmpeg: custom path, app folder, current folder, then PATH."""
    if custom_path and os.path.isfile(custom_path):
        return custom_path

    exe = ffmpeg_filename()
    candidates = [
        os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), exe),
        os.getcwd(),
    ]
    for directory in candidates:
        candidate = os.path.join(directory, exe)
        if os.path.isfile(candidate):
            return candidate

    return shutil.which(exe.replace(".exe", "") if os.name == "nt" else exe)


def ffmpeg_probe(path: Optional[str]) -> tuple[bool, str]:
    """Run the FFmpeg binary at path. Returns (ok, reason)."""
    if not path:
        return False, "No FFmpeg path"
    if not os.path.isfile(path):
        return False, f"File not found: {path}"
    try:
        result = subprocess.run(
            [path, "-version"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=15,
            env=ffmpeg_env(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"{path}: {exc}"
    if result.returncode == 0:
        return True, ""
    lines = (result.stdout or "").strip().splitlines()
    tail = " | ".join(lines[-2:]) if lines else ""
    return False, f"{path}: exit {result.returncode} {tail}".strip()


def ffmpeg_works(path: Optional[str]) -> bool:
    """True when the FFmpeg binary at path starts and exits with code 0."""
    return ffmpeg_probe(path)[0]


def _os_moniker() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "osx"
    if sys.platform.startswith("linux"):
        return "linux"
    raise FFmpegError("Unsupported operating system.")


def _arch_moniker() -> str:
    machine = platform.machine().lower()
    if machine in ("amd64", "x86_64"):
        return "x64"
    if machine in ("x86", "i386", "i686"):
        return "x86"
    if machine in ("arm64", "aarch64"):
        return "arm64"
    raise FFmpegError(f"Unsupported architecture: {machine}.")


def ffmpeg_download_url() -> str:
    return FFMPEG_URL_TEMPLATE.format(version=FFMPEG_VERSION, os=_os_moniker(), arch=_arch_moniker())


def download_ffmpeg(
    dest_dir: str,
    progress: Optional[Callable[[float], None]] = None,
) -> str:
    import requests

    url = ffmpeg_download_url()
    response = requests.get(url, stream=True, timeout=60)
    response.raise_for_status()
    total = int(response.headers.get("content-length") or 0)
    data = bytearray()
    for chunk in response.iter_content(chunk_size=1024 * 256):
        if not chunk:
            continue
        data.extend(chunk)
        if total and progress:
            progress(min(1.0, len(data) / total))

    exe_name = ffmpeg_filename()
    os.makedirs(dest_dir, exist_ok=True)
    target = os.path.join(dest_dir, exe_name)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        matches = [n for n in archive.namelist() if os.path.basename(n) == exe_name]
        if not matches:
            raise FFmpegError(f"{exe_name} not found in the downloaded archive.")
        with archive.open(matches[0]) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
    if os.name != "nt":
        os.chmod(target, os.stat(target).st_mode | 0o111)
    if progress:
        progress(1.0)
    return target
