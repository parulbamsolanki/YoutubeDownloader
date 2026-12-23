"""UI-neutral theme palettes and formatting helpers shared by desktop and mobile."""

from __future__ import annotations

from typing import Optional

THEMES: dict[str, dict[str, str]] = {
    "light": {
        "label": "Light Blue (default)",
        "APPEARANCE": "light",
        "BG": "#f2f5fa",
        "CARD": "#ffffff",
        "CARD_ALT": "#f7f9fc",
        "BORDER": "#d7dde8",
        "TEXT": "#1b2430",
        "MUTED": "#6b7686",
        "PLACEHOLDER": "#9aa4b2",
        "ACCENT": "#1c64e6",
        "ACCENT_HOVER": "#1552c2",
        "BTN_DARK": "#334155",
        "BTN_DARK_HOVER": "#1e293b",
        "BTN_DARK_TEXT": "#ffffff",
        "FIELD": "#fbfcfe",
        "DROPDOWN_HOVER": "#e4ebf7",
        "BAR_BG": "#dde4ee",
        "LIST_BG": "#ffffff",
        "LIST_SELECTED_BG": "#d9e8f7",
        "EMPTY_ICON": "#b7c2d3",
    },
    "dark": {
        "label": "Dark Blue",
        "APPEARANCE": "dark",
        "BG": "#151c2b",
        "CARD": "#1f2a3d",
        "CARD_ALT": "#182233",
        "BORDER": "#34445c",
        "TEXT": "#eaf0f8",
        "MUTED": "#9fb0c7",
        "PLACEHOLDER": "#6b7c94",
        "ACCENT": "#3b82f6",
        "ACCENT_HOVER": "#2563eb",
        "BTN_DARK": "#3a4a63",
        "BTN_DARK_HOVER": "#4b5f7d",
        "BTN_DARK_TEXT": "#ffffff",
        "FIELD": "#162033",
        "DROPDOWN_HOVER": "#334155",
        "BAR_BG": "#2b3a52",
        "LIST_BG": "#182233",
        "LIST_SELECTED_BG": "#2c4570",
        "EMPTY_ICON": "#5f7592",
    },
    "midnight": {
        "label": "Midnight Purple",
        "APPEARANCE": "dark",
        "BG": "#140f24",
        "CARD": "#221b3a",
        "CARD_ALT": "#1b152e",
        "BORDER": "#3b3159",
        "TEXT": "#f0ebff",
        "MUTED": "#a79cc4",
        "PLACEHOLDER": "#776b96",
        "ACCENT": "#8b5cf6",
        "ACCENT_HOVER": "#7c4deb",
        "BTN_DARK": "#3d3360",
        "BTN_DARK_HOVER": "#4d4178",
        "BTN_DARK_TEXT": "#ffffff",
        "FIELD": "#1a1430",
        "DROPDOWN_HOVER": "#3a3159",
        "BAR_BG": "#2f264a",
        "LIST_BG": "#1b152e",
        "LIST_SELECTED_BG": "#3c2f68",
        "EMPTY_ICON": "#6a5d8e",
    },
    "emerald": {
        "label": "Forest Green",
        "APPEARANCE": "light",
        "BG": "#edf5ef",
        "CARD": "#ffffff",
        "CARD_ALT": "#f2f8f3",
        "BORDER": "#cfe0d2",
        "TEXT": "#1c2a20",
        "MUTED": "#64756a",
        "PLACEHOLDER": "#93a498",
        "ACCENT": "#1f8a4c",
        "ACCENT_HOVER": "#17703d",
        "BTN_DARK": "#2f4a3a",
        "BTN_DARK_HOVER": "#223629",
        "BTN_DARK_TEXT": "#ffffff",
        "FIELD": "#f7fbf8",
        "DROPDOWN_HOVER": "#dbeade",
        "BAR_BG": "#d5e5d8",
        "LIST_BG": "#ffffff",
        "LIST_SELECTED_BG": "#d3ecd9",
        "EMPTY_ICON": "#a9bfb0",
    },
    "sunset": {
        "label": "Sunset Orange",
        "APPEARANCE": "light",
        "BG": "#fdf3ec",
        "CARD": "#ffffff",
        "CARD_ALT": "#fbf4ee",
        "BORDER": "#f0d9c8",
        "TEXT": "#33231a",
        "MUTED": "#8a7466",
        "PLACEHOLDER": "#b09c8e",
        "ACCENT": "#e0662a",
        "ACCENT_HOVER": "#c2541e",
        "BTN_DARK": "#4a3a32",
        "BTN_DARK_HOVER": "#332823",
        "BTN_DARK_TEXT": "#ffffff",
        "FIELD": "#fffaf6",
        "DROPDOWN_HOVER": "#fbe4d3",
        "BAR_BG": "#f2ded0",
        "LIST_BG": "#ffffff",
        "LIST_SELECTED_BG": "#fad9c2",
        "EMPTY_ICON": "#c9b4a5",
    },
    "graphite": {
        "label": "Graphite Teal",
        "APPEARANCE": "dark",
        "BG": "#11161a",
        "CARD": "#1b2328",
        "CARD_ALT": "#161d22",
        "BORDER": "#324047",
        "TEXT": "#e6f0f2",
        "MUTED": "#94a8ae",
        "PLACEHOLDER": "#667a80",
        "ACCENT": "#17a2a6",
        "ACCENT_HOVER": "#118a8d",
        "BTN_DARK": "#2f3f46",
        "BTN_DARK_HOVER": "#3d5159",
        "BTN_DARK_TEXT": "#ffffff",
        "FIELD": "#141b20",
        "DROPDOWN_HOVER": "#2c3a41",
        "BAR_BG": "#263238",
        "LIST_BG": "#161d22",
        "LIST_SELECTED_BG": "#23454a",
        "EMPTY_ICON": "#5b6f76",
    },
}

DEFAULT_THEME = "light"
THEME_ORDER = list(THEMES.keys())


def theme_label(name: str) -> str:
    return THEMES.get(name, THEMES[DEFAULT_THEME])["label"]


def theme_by_label(label: str) -> str:
    for name, data in THEMES.items():
        if data["label"] == label:
            return name
    return DEFAULT_THEME


def palette(name: str = DEFAULT_THEME) -> dict[str, str]:
    return THEMES.get(name, THEMES[DEFAULT_THEME])


def format_speed(bytes_per_sec) -> str:
    try:
        value = float(bytes_per_sec)
    except (TypeError, ValueError):
        return "—"
    if value <= 0:
        return "—"
    if value >= 1024 * 1024:
        return f"{value / (1024 * 1024):.1f} MB/s"
    if value >= 1024:
        return f"{value / 1024:.0f} KB/s"
    return f"{value:.0f} B/s"


def format_eta(seconds) -> str:
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return "—"
    if total < 0:
        return "—"
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d} left"
    return f"{minutes}:{secs:02d} left"


def format_duration(duration: Optional[float]) -> str:
    if duration is None:
        return "Live"
    try:
        total = int(float(duration))
    except (TypeError, ValueError):
        return "Live"
    hours, rem = divmod(total, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"
