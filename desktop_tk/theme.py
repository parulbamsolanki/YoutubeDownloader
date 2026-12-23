"""Shared look for the customtkinter UI: themes, fonts, logo, window icon.

Call ``apply_theme(name)`` before you build widgets. It sets the colors below
and the customtkinter appearance mode (light or dark). The palette data is in
``core/ui_theme.py`` so the mobile app can use the same colors.
"""

from __future__ import annotations

import os
import sys
import tkinter as tk
from typing import Optional

import customtkinter as ctk

from core.ui_theme import (
    DEFAULT_THEME,
    THEME_ORDER,
    THEMES,
    theme_by_label,
    theme_label,
)

if getattr(sys, "frozen", False):
    # One-file exe: bundled files are unpacked to sys._MEIPASS at runtime.
    APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(APP_DIR, "assets")
LOGO_PNG = os.path.join(ASSETS_DIR, "logo.png")
LOGO_ICO = os.path.join(ASSETS_DIR, "logo.ico")

FONT_FAMILY = "Segoe UI"

# Current palette values (set by apply_theme). Defaults = light theme.
BG = "#f2f5fa"
CARD = "#ffffff"
CARD_ALT = "#f7f9fc"
BORDER = "#d7dde8"
TEXT = "#1b2430"
MUTED = "#6b7686"
PLACEHOLDER = "#9aa4b2"
ACCENT = "#1c64e6"
ACCENT_HOVER = "#1552c2"
BTN_DARK = "#334155"
BTN_DARK_HOVER = "#1e293b"
BTN_DARK_TEXT = "#ffffff"
FIELD = "#fbfcfe"
DROPDOWN_HOVER = "#e4ebf7"
BAR_BG = "#dde4ee"
LIST_BG = "#ffffff"
LIST_SELECTED_BG = "#d9e8f7"
EMPTY_ICON = "#b7c2d3"

_ICON_PHOTO: Optional[tk.PhotoImage] = None


def apply_theme(name: str = DEFAULT_THEME) -> None:
    """Set the palette and customtkinter appearance mode for ``name``."""
    global BG, CARD, CARD_ALT, BORDER, TEXT, MUTED, PLACEHOLDER, ACCENT, ACCENT_HOVER
    global BTN_DARK, BTN_DARK_HOVER, BTN_DARK_TEXT, FIELD, DROPDOWN_HOVER
    global BAR_BG, LIST_BG, LIST_SELECTED_BG, EMPTY_ICON

    data = THEMES.get(name, THEMES[DEFAULT_THEME])
    BG = data["BG"]
    CARD = data["CARD"]
    CARD_ALT = data["CARD_ALT"]
    BORDER = data["BORDER"]
    TEXT = data["TEXT"]
    MUTED = data["MUTED"]
    PLACEHOLDER = data["PLACEHOLDER"]
    ACCENT = data["ACCENT"]
    ACCENT_HOVER = data["ACCENT_HOVER"]
    BTN_DARK = data["BTN_DARK"]
    BTN_DARK_HOVER = data["BTN_DARK_HOVER"]
    BTN_DARK_TEXT = data["BTN_DARK_TEXT"]
    FIELD = data["FIELD"]
    DROPDOWN_HOVER = data["DROPDOWN_HOVER"]
    BAR_BG = data["BAR_BG"]
    LIST_BG = data["LIST_BG"]
    LIST_SELECTED_BG = data["LIST_SELECTED_BG"]
    EMPTY_ICON = data["EMPTY_ICON"]

    ctk.set_appearance_mode(data["APPEARANCE"])
    ctk.set_default_color_theme("blue")


def set_window_icon(window) -> None:
    """Set the app logo as the window icon (title bar and taskbar)."""
    global _ICON_PHOTO
    try:
        if os.name == "nt" and os.path.isfile(LOGO_ICO):
            window.iconbitmap(LOGO_ICO)
            return
        if os.path.isfile(LOGO_PNG):
            if _ICON_PHOTO is None:
                _ICON_PHOTO = tk.PhotoImage(file=LOGO_PNG)
            window.iconphoto(True, _ICON_PHOTO)
    except Exception:
        pass


def logo_ctk_image(size: int = 36) -> Optional[ctk.CTkImage]:
    """Return the logo as a CTkImage, or None if the file is missing."""
    if not os.path.isfile(LOGO_PNG):
        return None
    try:
        from PIL import Image

        image = Image.open(LOGO_PNG)
        return ctk.CTkImage(light_image=image, dark_image=image, size=(size, size))
    except Exception:
        return None
