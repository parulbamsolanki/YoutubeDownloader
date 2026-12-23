"""One-click download presets: container, quality, and subtitles together."""

from __future__ import annotations

CUSTOM_PRESET = "custom"

# key -> (label, container, quality value, inject_subtitles)
PRESETS: dict[str, dict] = {
    "custom": {
        "label": "Custom (use the settings below)",
        "container": None,
        "quality": None,
        "subtitles": None,
    },
    "best_mp4_subs": {
        "label": "Best video MP4 with subtitles",
        "container": "mp4",
        "quality": "highest",
        "subtitles": True,
    },
    "mp4_720": {
        "label": "Video MP4 up to 720p",
        "container": "mp4",
        "quality": "720p",
        "subtitles": False,
    },
    "mp3_192": {
        "label": "Audio MP3 192 kbps",
        "container": "mp3",
        "quality": "highest",
        "subtitles": False,
    },
    "m4a_audio": {
        "label": "Audio M4A",
        "container": "m4a",
        "quality": "highest",
        "subtitles": False,
    },
}

PRESET_ORDER = list(PRESETS.keys())


def preset_label(key: str) -> str:
    return PRESETS.get(key, PRESETS[CUSTOM_PRESET])["label"]


def preset_by_label(label: str) -> str:
    for key, data in PRESETS.items():
        if data["label"] == label:
            return key
    return CUSTOM_PRESET
