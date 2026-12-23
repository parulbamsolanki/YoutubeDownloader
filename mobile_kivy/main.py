"""Entry point for the mobile app (also used by buildozer)."""

from __future__ import annotations

import os
import sys


def _bootstrap_windows_dlls() -> None:
    """Make Kivy's Windows DLLs visible when deps are installed with --target."""
    if sys.platform != "win32":
        return
    try:
        import site

        roots = list(site.getsitepackages())
        user_site = site.getusersitepackages()
        if user_site:
            roots.append(user_site)
        roots.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/.venv/Lib/site-packages")
        for root in roots:
            for name in ("sdl2", "glew", "angle"):
                path = os.path.join(root, "share", name, "bin")
                if os.path.isdir(path):
                    try:
                        os.add_dll_directory(path)
                    except OSError:
                        pass
                    os.environ["PATH"] = path + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


_bootstrap_windows_dlls()
os.environ.setdefault("KIVY_NO_ARGS", "1")

try:
    from mobile_kivy.app import main
except ImportError:
    from app import main


if __name__ == "__main__":
    main()
