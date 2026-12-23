"""Check for a newer yt-dlp release and install it into a local folder.

The app loads this folder before its bundled yt-dlp on the next start.
This works for the packaged exe, which cannot run pip on itself.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import sys
import tempfile
import zipfile
from typing import Optional

from .log import get_logger
from .settings import default_settings_path

PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"


def installed_version() -> Optional[str]:
    """Return the version of the loaded yt-dlp package."""
    try:
        from yt_dlp.version import __version__

        return str(__version__)
    except Exception:
        return None


def latest_version(timeout: float = 10) -> Optional[str]:
    """Return the latest yt-dlp version on PyPI."""
    import requests

    response = requests.get(PYPI_URL, timeout=timeout)
    response.raise_for_status()
    data = response.json()
    version = (data.get("info") or {}).get("version")
    return str(version) if version else None


def _parse(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))[:4]


def is_newer(latest: str, current: str) -> bool:
    """Return True when latest is a higher version than current."""
    a, b = _parse(latest), _parse(current)
    if not a or not b:
        return latest != current
    width = max(len(a), len(b))
    a += (0,) * (width - len(a))
    b += (0,) * (width - len(b))
    return a > b


def check_for_update() -> tuple[Optional[str], Optional[str], bool]:
    """Return (current, latest, update_available). Never raises."""
    current = installed_version()
    try:
        latest = latest_version()
    except Exception:
        return current, None, False
    if not current or not latest:
        return current, latest, False
    return current, latest, is_newer(latest, current)


def update_dir() -> str:
    """Folder that holds a newer yt-dlp package, if one was installed."""
    return os.path.join(os.path.dirname(default_settings_path()), "yt_dlp_update")


def enable_local_update() -> Optional[str]:
    """Put an installed yt-dlp update before the bundled package."""
    directory = update_dir()
    if not os.path.isdir(os.path.join(directory, "yt_dlp")):
        return None
    if directory not in sys.path:
        sys.path.insert(0, directory)
    return directory


def _wheel_url(version: Optional[str] = None) -> tuple[Optional[str], Optional[str]]:
    import requests

    response = requests.get(PYPI_URL, timeout=20)
    response.raise_for_status()
    data = response.json()
    if not version:
        version = str((data.get("info") or {}).get("version") or "")
    if not version:
        return None, None
    for item in data.get("urls") or []:
        name = str(item.get("filename") or "")
        if name.startswith("yt_dlp-") and name.endswith(".whl"):
            return version, str(item.get("url") or "")
    return version, None


def install_update(version: Optional[str] = None) -> tuple[bool, str]:
    """Download and unpack a newer yt-dlp wheel. Return (ok, version_or_error)."""
    log = get_logger()
    try:
        import requests

        version, url = _wheel_url(version)
        if not version or not url:
            return False, "No yt-dlp wheel found on PyPI."
        log.info("Downloading yt-dlp %s update", version)
        response = requests.get(url, timeout=120)
        response.raise_for_status()
        target = update_dir()
        parent = os.path.dirname(target)
        os.makedirs(parent, exist_ok=True)
        temp_dir = tempfile.mkdtemp(prefix="yt_dlp_update_", dir=parent)
        try:
            with zipfile.ZipFile(io.BytesIO(response.content)) as wheel:
                names = wheel.namelist()
                if not any(name.startswith("yt_dlp/") for name in names):
                    return False, "The update file has no yt_dlp package."
                for name in names:
                    # Only take the yt_dlp package; skip metadata and scripts.
                    if not name.startswith("yt_dlp/"):
                        continue
                    wheel.extract(name, temp_dir)
            if os.path.isdir(target):
                shutil.rmtree(target, ignore_errors=True)
            os.replace(temp_dir, target)
            temp_dir = ""
        finally:
            if temp_dir and os.path.isdir(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)
        log.info("Installed yt-dlp %s update", version)
        return True, version
    except Exception as exc:
        log.exception("yt-dlp update failed")
        return False, str(exc)
