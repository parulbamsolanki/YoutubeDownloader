"""Stop child console windows from opening on Windows."""

from __future__ import annotations

import os
import subprocess
import sys

_PATCHED = False


def creation_flags() -> int:
    """Return the hidden-window flag for subprocess calls on Windows."""
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def hide_console_windows() -> None:
    """Make every subprocess (yt-dlp, FFmpeg, explorer) start without a console window.

    On Windows, a GUI app with no console opens a new console window for each
    child process. We add CREATE_NO_WINDOW to every Popen call.
    """
    global _PATCHED
    if _PATCHED or os.name != "nt":
        return
    _PATCHED = True

    flag = creation_flags()
    original = subprocess.Popen.__init__

    def patched_init(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | flag
        original(self, *args, **kwargs)

    subprocess.Popen.__init__ = patched_init  # type: ignore[method-assign]

    # os.system and os.popen also open a console window; route them to Popen.
    def patched_system(command: str) -> int:
        return subprocess.call(command, shell=True)

    os.system = patched_system  # type: ignore[assignment]

    if sys.platform == "win32":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0
        # Keep a reference for any code that wants to pass it explicitly.
        subprocess._hidden_startupinfo = startupinfo  # type: ignore[attr-defined]
