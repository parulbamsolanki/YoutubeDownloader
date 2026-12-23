"""Unicode script detection and system font lookup for Kivy.

Kivy's default Roboto font covers Latin, Extended Latin (Vietnamese, etc.),
Cyrillic, and Greek, but renders Indic (Hindi/Devanagari, Tamil, Bengali, ...),
Arabic, Hebrew, Thai, CJK, Korean, and other scripts as empty boxes.

Android already ships Noto Sans fonts for virtually all world scripts under
``/system/fonts`` (indexed by ``/system/etc/fonts.xml``). Windows and Linux
desktops also ship broad Unicode fonts. This module resolves those fonts per
script with zero APK bloat and formats text with Kivy ``[font=...]`` markup so
mixed-script titles (for example Hindi + English + Japanese) render cleanly.
"""

from __future__ import annotations

import os
import sys
import xml.etree.ElementTree as ET
from typing import Optional

# Ordered table of (start_codepoint, end_codepoint, script_tag).
# Covers major modern and regional writing systems worldwide.
# Cyrillic, Greek, and Latin are omitted because Roboto already includes them.
_SCRIPT_RANGES: tuple[tuple[int, int, str], ...] = (
    # Greek/Cyrillic already in Roboto; Armenian, Hebrew, Arabic, Syriac, Thaana
    (0x0530, 0x058F, "Armn"),  # Armenian
    (0x0590, 0x05FF, "Hebr"),  # Hebrew
    (0x0600, 0x06FF, "Arab"),  # Arabic (Arabic, Persian, Urdu, Pashto, ...)
    (0x0700, 0x074F, "Syrc"),  # Syriac
    (0x0750, 0x077F, "Arab"),  # Arabic Supplement
    (0x0780, 0x07BF, "Thaa"),  # Thaana (Dhivehi)
    (0x07C0, 0x07FF, "Nkoo"),  # NKo
    (0x0800, 0x083F, "Samr"),  # Samaritan
    (0x0840, 0x085F, "Mand"),  # Mandaic
    (0x0860, 0x08FF, "Arab"),  # Syriac Supp / Arabic Extended-B / Extended-A
    # South Asian / Indic scripts
    (0x0900, 0x097F, "Deva"),  # Devanagari (Hindi, Marathi, Nepali, Sanskrit)
    (0x0980, 0x09FF, "Beng"),  # Bengali / Assamese
    (0x0A00, 0x0A7F, "Guru"),  # Gurmukhi (Punjabi)
    (0x0A80, 0x0AFF, "Gujr"),  # Gujarati
    (0x0B00, 0x0B7F, "Orya"),  # Odia (Oriya)
    (0x0B80, 0x0BFF, "Taml"),  # Tamil
    (0x0C00, 0x0C7F, "Telu"),  # Telugu
    (0x0C80, 0x0CFF, "Knda"),  # Kannada
    (0x0D00, 0x0D7F, "Mlym"),  # Malayalam
    (0x0D80, 0x0DFF, "Sinh"),  # Sinhala
    # Southeast Asian scripts
    (0x0E00, 0x0E7F, "Thai"),  # Thai
    (0x0E80, 0x0EFF, "Laoo"),  # Lao
    (0x0F00, 0x0FFF, "Tibt"),  # Tibetan
    (0x1000, 0x109F, "Mymr"),  # Myanmar (Burmese)
    # Georgian
    (0x10A0, 0x10FF, "Geor"),  # Georgian
    # Korean Hangul Jamo
    (0x1100, 0x11FF, "Hang"),
    # African scripts
    (0x1200, 0x139F, "Ethi"),  # Ethiopic (Amharic, Tigrinya, ...)
    # Cherokee & Canadian Aboriginal Syllabics
    (0x13A0, 0x13FF, "Cher"),  # Cherokee
    (0x1400, 0x167F, "Cans"),  # Unified Canadian Aboriginal Syllabics
    # Historic European / Runic / Ogham
    (0x1680, 0x169F, "Ogam"),
    (0x16A0, 0x16FF, "Runr"),
    # Philippine scripts
    (0x1700, 0x171F, "Tglg"),  # Tagalog / Baybayin
    # Khmer & Mongolian
    (0x1780, 0x17FF, "Khmr"),  # Khmer
    (0x1800, 0x18AF, "Mong"),  # Mongolian
    (0x18B0, 0x18FF, "Cans"),  # UCAS Extended
    # Tai / Cham / Limbu / Lepcha / Ol Chiki / Javanese / Balinese / Sundanese
    (0x1900, 0x194F, "Limb"),
    (0x1950, 0x197F, "Tale"),
    (0x1980, 0x19DF, "Talu"),
    (0x1A00, 0x1A1F, "Bugi"),
    (0x1A20, 0x1AAF, "Lana"),
    (0x1B00, 0x1B7F, "Bali"),
    (0x1B80, 0x1BBF, "Sund"),
    (0x1BC0, 0x1BFF, "Batk"),
    (0x1C00, 0x1C4F, "Lepc"),
    (0x1C50, 0x1C7F, "Olck"),  # Ol Chiki (Santali)
    (0x1C90, 0x1CBF, "Geor"),  # Georgian Extended
    (0x1CC0, 0x1CCF, "Sund"),
    (0x1CD0, 0x1CFF, "Deva"),  # Vedic Extensions
    # Georgian / Armenian / Ethiopic extended
    (0x2D00, 0x2D2F, "Geor"),
    (0x2D30, 0x2D7F, "Tfng"),  # Tifinagh
    (0x2D80, 0x2DDF, "Ethi"),
    # Coptic / Glagolitic
    (0x2C00, 0x2C5F, "Glag"),
    (0x2C80, 0x2CFF, "Copt"),
    # CJK Radicals, Ideographic, Symbols, Hiragana, Katakana, Bopomofo, Hangul
    (0x2E80, 0x303F, "Hani"),
    (0x3040, 0x30FF, "Jpan"),  # Hiragana & Katakana
    (0x3100, 0x312F, "Bopo"),  # Bopomofo
    (0x3130, 0x318F, "Hang"),  # Hangul Compatibility Jamo
    (0x3190, 0x31FF, "Hani"),  # Kanbun / Bopomofo Ext / Katakana Phonetic
    (0x3200, 0x33FF, "Hani"),  # Enclosed CJK / Compatibility
    (0x3400, 0x4DBF, "Hani"),  # CJK Unified Ideographs Ext A
    (0x4E00, 0x9FFF, "Hani"),  # CJK Unified Ideographs
    (0xA000, 0xA4CF, "Yiii"),  # Yi
    (0xA500, 0xA63F, "Vaii"),  # Vai
    (0xA6A0, 0xA6FF, "Bamu"),  # Bamum
    (0xA8E0, 0xA8FF, "Deva"),  # Devanagari Extended
    (0xA900, 0xA92F, "Kali"),  # Kayah Li
    (0xA930, 0xA95F, "Rjng"),  # Rejang
    (0xA960, 0xA97F, "Hang"),  # Hangul Jamo Extended-A
    (0xA980, 0xA9DF, "Java"),  # Javanese
    (0xA9E0, 0xA9FF, "Mymr"),  # Myanmar Extended-B
    (0xAA00, 0xAA5F, "Cham"),  # Cham
    (0xAA60, 0xAA7F, "Mymr"),  # Myanmar Extended-A
    (0xAA80, 0xAADF, "Tavt"),  # Tai Viet
    (0xAAE0, 0xAAFF, "Mtei"),  # Meetei Mayek Extensions
    (0xAB00, 0xAB2F, "Ethi"),
    (0xAB70, 0xABBF, "Cher"),  # Cherokee Supplement
    (0xABC0, 0xABFF, "Mtei"),  # Meetei Mayek (Manipuri)
    (0xAC00, 0xD7AF, "Hang"),  # Hangul Syllables
    (0xD7B0, 0xD7FF, "Hang"),  # Hangul Jamo Extended-B
    (0xF900, 0xFAFF, "Hani"),  # CJK Compatibility Ideographs
    (0xFB1D, 0xFB4F, "Hebr"),  # Hebrew Presentation Forms
    (0xFB50, 0xFDFF, "Arab"),  # Arabic Presentation Forms-A
    (0xFE70, 0xFEFF, "Arab"),  # Arabic Presentation Forms-B
    (0xFF00, 0xFFEF, "Hani"),  # Halfwidth and Fullwidth Forms
    # Supplementary Multilingual Plane (selected modern scripts)
    (0x10480, 0x104AF, "Osma"),  # Osmanya
    (0x104B0, 0x104FF, "Osge"),  # Osage
    (0x11B00, 0x11B5F, "Deva"),  # Devanagari Extended-A
    (0x1E900, 0x1E95F, "Adlm"),  # Adlam
    (0x20000, 0x2CEAF, "Hani"),  # CJK Unified Ideographs Ext B–E
    (0x2CEB0, 0x2EBEF, "Hani"),  # CJK Unified Ideographs Ext F
    (0x30000, 0x3134F, "Hani"),  # CJK Unified Ideographs Ext G
)

# Map Android fonts.xml `lang` attributes (lowercased) to our script tags.
_ANDROID_LANG_TO_SCRIPT: dict[str, tuple[str, ...]] = {
    "hi": ("Deva",),
    "mr": ("Deva",),
    "ne": ("Deva",),
    "sa": ("Deva",),
    "und-deva": ("Deva",),
    "bn": ("Beng",),
    "as": ("Beng",),
    "und-beng": ("Beng",),
    "pa": ("Guru",),
    "und-guru": ("Guru",),
    "gu": ("Gujr",),
    "und-gujr": ("Gujr",),
    "or": ("Orya",),
    "und-orya": ("Orya",),
    "ta": ("Taml",),
    "und-taml": ("Taml",),
    "te": ("Telu",),
    "und-telu": ("Telu",),
    "kn": ("Knda",),
    "und-knda": ("Knda",),
    "ml": ("Mlym",),
    "und-mlym": ("Mlym",),
    "si": ("Sinh",),
    "und-sinh": ("Sinh",),
    "ar": ("Arab",),
    "fa": ("Arab",),
    "ur": ("Arab",),
    "ps": ("Arab",),
    "und-arab": ("Arab",),
    "he": ("Hebr",),
    "iw": ("Hebr",),
    "und-hebr": ("Hebr",),
    "und-syrc": ("Syrc",),
    "dv": ("Thaa",),
    "und-thaa": ("Thaa",),
    "th": ("Thai",),
    "und-thai": ("Thai",),
    "lo": ("Laoo",),
    "und-laoo": ("Laoo",),
    "km": ("Khmr",),
    "und-khmr": ("Khmr",),
    "my": ("Mymr",),
    "und-mymr": ("Mymr",),
    "bo": ("Tibt",),
    "und-tibt": ("Tibt",),
    "ka": ("Geor",),
    "und-geor": ("Geor",),
    "hy": ("Armn",),
    "und-armn": ("Armn",),
    "am": ("Ethi",),
    "ti": ("Ethi",),
    "und-ethi": ("Ethi",),
    "chr": ("Cher",),
    "und-cher": ("Cher",),
    "und-cans": ("Cans",),
    "und-nkoo": ("Nkoo",),
    "und-tfng": ("Tfng",),
    "und-vaii": ("Vaii",),
    "und-bamu": ("Bamu",),
    "und-mong": ("Mong",),
    "mn": ("Mong",),
    "und-cham": ("Cham",),
    "und-bali": ("Bali",),
    "und-java": ("Java",),
    "und-sund": ("Sund",),
    "und-batk": ("Batk",),
    "und-lepc": ("Lepc",),
    "und-olck": ("Olck",),
    "und-mtei": ("Mtei",),
    "und-yiii": ("Yiii",),
    "und-tglg": ("Tglg",),
    "und-osma": ("Osma",),
    "und-osge": ("Osge",),
    "und-adlm": ("Adlm",),
    "und-copt": ("Copt",),
    "und-glag": ("Glag",),
    "und-runr": ("Runr",),
    "und-ogam": ("Ogam",),
    "und-samr": ("Samr",),
    "und-mand": ("Mand",),
    "und-limb": ("Limb",),
    "und-tale": ("Tale",),
    "und-talu": ("Talu",),
    "und-bugi": ("Bugi",),
    "und-lana": ("Lana",),
    "und-kali": ("Kali",),
    "und-rjng": ("Rjng",),
    "und-tavt": ("Tavt",),
    "zh-hans": ("Hani", "Bopo"),
    "zh-hant": ("Hani", "Bopo"),
    "zh": ("Hani", "Bopo"),
    "ja": ("Jpan", "Hani"),
    "ko": ("Hang",),
}

# Fallback filenames for Android (covers AOSP, Pixel, Samsung, Xiaomi, etc.).
_ANDROID_FALLBACK_FILES: dict[str, tuple[str, ...]] = {
    "Deva": (
        "NotoSansDevanagari-Regular.ttf",
        "NotoSansDevanagariUI-Regular.ttf",
        "NotoSansDevanagari-VF.ttf",
        "SamsungOneUI-Regular.ttf",
    ),
    "Beng": ("NotoSansBengali-Regular.ttf", "NotoSansBengaliUI-Regular.ttf", "NotoSansBengali-VF.ttf"),
    "Guru": ("NotoSansGurmukhi-Regular.ttf", "NotoSansGurmukhiUI-Regular.ttf", "NotoSansGurmukhi-VF.ttf"),
    "Gujr": ("NotoSansGujarati-Regular.ttf", "NotoSansGujaratiUI-Regular.ttf", "NotoSansGujarati-VF.ttf"),
    "Orya": ("NotoSansOriya-Regular.ttf", "NotoSansOriyaUI-Regular.ttf", "NotoSansOriya-VF.ttf"),
    "Taml": ("NotoSansTamil-Regular.ttf", "NotoSansTamilUI-Regular.ttf", "NotoSansTamil-VF.ttf"),
    "Telu": ("NotoSansTelugu-Regular.ttf", "NotoSansTeluguUI-Regular.ttf", "NotoSansTelugu-VF.ttf"),
    "Knda": ("NotoSansKannada-Regular.ttf", "NotoSansKannadaUI-Regular.ttf", "NotoSansKannada-VF.ttf"),
    "Mlym": ("NotoSansMalayalam-Regular.ttf", "NotoSansMalayalamUI-Regular.ttf", "NotoSansMalayalam-VF.ttf"),
    "Sinh": ("NotoSansSinhala-Regular.ttf", "NotoSansSinhalaUI-Regular.ttf", "NotoSansSinhala-VF.ttf"),
    "Arab": ("NotoSansArabic-Regular.ttf", "NotoSansArabicUI-Regular.ttf", "NotoNaskhArabic-Regular.ttf", "NotoNaskhArabicUI-Regular.ttf", "NotoSansArabic-VF.ttf"),
    "Hebr": ("NotoSansHebrew-Regular.ttf", "NotoSansHebrew-VF.ttf"),
    "Syrc": ("NotoSansSyriacEastern-Regular.ttf", "NotoSansSyriac-Regular.ttf"),
    "Thaa": ("NotoSansThaana-Regular.ttf", "NotoSansThaana-VF.ttf"),
    "Thai": ("NotoSansThai-Regular.ttf", "NotoSansThaiUI-Regular.ttf", "NotoSansThai-VF.ttf"),
    "Laoo": ("NotoSansLao-Regular.ttf", "NotoSansLaoUI-Regular.ttf", "NotoSansLao-VF.ttf"),
    "Khmr": ("NotoSansKhmer-Regular.ttf", "NotoSansKhmerUI-Regular.ttf", "NotoSansKhmer-VF.ttf"),
    "Mymr": ("NotoSansMyanmar-Regular.ttf", "NotoSansMyanmarUI-Regular.ttf", "NotoSansMyanmar-VF.ttf"),
    "Tibt": ("NotoSansTibetan-Regular.ttf", "NotoSansTibetan-VF.ttf"),
    "Geor": ("NotoSansGeorgian-Regular.ttf", "NotoSansGeorgian-VF.ttf"),
    "Armn": ("NotoSansArmenian-Regular.ttf", "NotoSansArmenian-VF.ttf"),
    "Ethi": ("NotoSansEthiopic-Regular.ttf", "NotoSansEthiopic-VF.ttf"),
    "Cher": ("NotoSansCherokee-Regular.ttf", "NotoSansCherokee-VF.ttf"),
    "Cans": ("NotoSansCanadianAboriginal-Regular.ttf", "NotoSansCanadianAboriginal-VF.ttf"),
    "Nkoo": ("NotoSansNKo-Regular.ttf",),
    "Tfng": ("NotoSansTifinagh-Regular.ttf",),
    "Vaii": ("NotoSansVai-Regular.ttf",),
    "Bamu": ("NotoSansBamum-Regular.ttf",),
    "Mong": ("NotoSansMongolian-Regular.ttf",),
    "Cham": ("NotoSansCham-Regular.ttf",),
    "Bali": ("NotoSansBalinese-Regular.ttf",),
    "Java": ("NotoSansJavanese-Regular.ttf",),
    "Sund": ("NotoSansSundanese-Regular.ttf",),
    "Batk": ("NotoSansBatak-Regular.ttf",),
    "Lepc": ("NotoSansLepcha-Regular.ttf",),
    "Olck": ("NotoSansOlChiki-Regular.ttf",),
    "Mtei": ("NotoSansMeeteiMayek-Regular.ttf",),
    "Yiii": ("NotoSansYi-Regular.ttf",),
    "Tglg": ("NotoSansTagalog-Regular.ttf",),
    "Osma": ("NotoSansOsmanya-Regular.ttf",),
    "Osge": ("NotoSansOsage-Regular.ttf",),
    "Adlm": ("NotoSansAdlam-Regular.ttf",),
    "Copt": ("NotoSansCoptic-Regular.ttf",),
    "Glag": ("NotoSansGlagolitic-Regular.ttf",),
    "Runr": ("NotoSansRunic-Regular.ttf",),
    "Ogam": ("NotoSansOgham-Regular.ttf",),
    "Hani": ("NotoSansCJK-Regular.ttc", "NotoSansSC-Regular.otf", "NotoSansTC-Regular.otf", "DroidSansFallback.ttf"),
    "Jpan": ("NotoSansCJK-Regular.ttc", "NotoSansJP-Regular.otf", "DroidSansFallback.ttf"),
    "Bopo": ("NotoSansCJK-Regular.ttc", "NotoSansTC-Regular.otf", "DroidSansFallback.ttf"),
    "Hang": ("NotoSansCJK-Regular.ttc", "NotoSansKR-Regular.otf", "DroidSansFallback.ttf"),
}

_ANDROID_BOLD_SUFFIXES = (
    ("-Regular.", "-Bold."),
    ("-VF.", "-VF."),
)

_ANDROID_FONT_DIRS = ("/system/fonts", "/product/fonts", "/system_ext/fonts")
_ANDROID_FONTS_XML = (
    "/system/etc/fonts.xml",
    "/system/etc/font_fallback.xml",
    "/product/etc/fonts_customization.xml",
)

# Windows font fallbacks: (regular_files, bold_files)
_WINDOWS_FONTS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "Deva": (("Nirmala.ttf", "mangal.ttf"), ("NirmalaB.ttf", "mangalb.ttf")),
    "Beng": (("Nirmala.ttf", "vrinda.ttf"), ("NirmalaB.ttf", "vrindab.ttf")),
    "Guru": (("Nirmala.ttf", "raavi.ttf"), ("NirmalaB.ttf", "raavib.ttf")),
    "Gujr": (("Nirmala.ttf", "shruti.ttf"), ("NirmalaB.ttf", "shrutib.ttf")),
    "Orya": (("Nirmala.ttf", "kalinga.ttf"), ("NirmalaB.ttf", "kalingab.ttf")),
    "Taml": (("Nirmala.ttf", "latha.ttf"), ("NirmalaB.ttf", "lathab.ttf")),
    "Telu": (("Nirmala.ttf", "gautami.ttf"), ("NirmalaB.ttf", "gautamib.ttf")),
    "Knda": (("Nirmala.ttf", "tunga.ttf"), ("NirmalaB.ttf", "tungab.ttf")),
    "Mlym": (("Nirmala.ttf", "kartika.ttf"), ("NirmalaB.ttf", "kartikab.ttf")),
    "Sinh": (("Nirmala.ttf", "iskpota.ttf"), ("NirmalaB.ttf", "iskpotab.ttf")),
    "Arab": (("segoeui.ttf", "arial.ttf", "tahoma.ttf"), ("segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf")),
    "Hebr": (("segoeui.ttf", "arial.ttf", "tahoma.ttf"), ("segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf")),
    "Syrc": (("seguisym.ttf", "arial.ttf"), ("seguisym.ttf", "arialbd.ttf")),
    "Thaa": (("mvboli.ttf",), ("mvboli.ttf",)),
    "Thai": (("LeelawUI.ttf", "tahoma.ttf"), ("LeelaUIb.ttf", "tahomabd.ttf")),
    "Laoo": (("LeelawUI.ttf", "dokchamp.ttf"), ("LeelaUIb.ttf", "dokchamp.ttf")),
    "Khmr": (("LeelawUI.ttf", "daunpenh.ttf"), ("LeelaUIb.ttf", "daunpenh.ttf")),
    "Mymr": (("mmrtext.ttf",), ("mmrtextb.ttf",)),
    "Tibt": (("himalaya.ttf",), ("himalaya.ttf",)),
    "Geor": (("sylfaen.ttf", "segoeui.ttf"), ("sylfaen.ttf", "segoeuib.ttf")),
    "Armn": (("sylfaen.ttf", "segoeui.ttf"), ("sylfaen.ttf", "segoeuib.ttf")),
    "Ethi": (("ebrima.ttf", "nyala.ttf"), ("ebrimabd.ttf", "nyala.ttf")),
    "Cher": (("gadugi.ttf", "plantc.ttf"), ("gadugib.ttf", "plantc.ttf")),
    "Cans": (("gadugi.ttf", "euphemia.ttf"), ("gadugib.ttf", "euphemia.ttf")),
    "Mong": (("monbaiti.ttf",), ("monbaiti.ttf",)),
    "Nkoo": (("ebrima.ttf",), ("ebrimabd.ttf",)),
    "Tfng": (("ebrima.ttf",), ("ebrimabd.ttf",)),
    "Vaii": (("ebrima.ttf",), ("ebrimabd.ttf",)),
    "Adlm": (("ebrima.ttf",), ("ebrimabd.ttf",)),
    "Java": (("javatext.ttf",), ("javatext.ttf",)),
    "Olck": (("Nirmala.ttf",), ("NirmalaB.ttf",)),
    "Hani": (("msyh.ttc", "msjh.ttc", "YuGothR.ttc", "msgothic.ttc"), ("msyhbd.ttc", "msjhbd.ttc", "YuGothB.ttc")),
    "Jpan": (("YuGothR.ttc", "meiryo.ttc", "msgothic.ttc", "msyh.ttc"), ("YuGothB.ttc", "meiryob.ttc", "msyhbd.ttc")),
    "Bopo": (("msjh.ttc", "msyh.ttc"), ("msjhbd.ttc", "msyhbd.ttc")),
    "Hang": (("malgun.ttf", "batang.ttc"), ("malgunbd.ttf", "batang.ttc")),
}

_font_cache: Optional[dict[tuple[str, bool], str]] = None


def _is_android() -> bool:
    return "ANDROID_ARGUMENT" in os.environ or "ANDROID_ROOT" in os.environ


def detect_script(ch: str) -> Optional[str]:
    """Return the script tag for a character, or None if Roboto/default handles it."""
    cp = ord(ch)
    if cp < 0x0530:
        return None
    for start, end, script in _SCRIPT_RANGES:
        if start <= cp <= end:
            return script
        if cp < start:
            return None
    return None


def _is_sticky_char(ch: str) -> bool:
    """Characters that stay inside the active script run for proper shaping."""
    if ch in (" ", "\u00a0", "\u200c", "\u200d", "\u200e", "\u200f", "\u0640"):
        return True
    cp = ord(ch)
    return 0x0300 <= cp <= 0x036F or 0xFE00 <= cp <= 0xFE0F


def split_script_runs(text: str) -> list[tuple[Optional[str], str]]:
    """Split text into contiguous ``(script, chunk)`` runs.

    ``script`` is ``None`` for default Roboto text (Latin, digits, Cyrillic,
    Greek, punctuation). Spaces and joiners between characters of the same
    non-Latin script remain in that run so HarfBuzz shapes words and conjuncts
    correctly.
    """
    if not text:
        return []
    runs: list[tuple[Optional[str], list[str]]] = []
    cur_script: Optional[str] = None
    pending_sticky: list[str] = []

    def push(script: Optional[str], ch: str) -> None:
        if runs and runs[-1][0] == script:
            runs[-1][1].append(ch)
        else:
            runs.append((script, [ch]))

    for ch in text:
        script = detect_script(ch)
        if script is not None:
            if pending_sticky:
                # Attach intervening spaces/joiners to the run when continuing
                # the same script; otherwise let them stay with the previous run.
                target = script if cur_script == script else cur_script
                for s_ch in pending_sticky:
                    push(target, s_ch)
                pending_sticky.clear()
            push(script, ch)
            cur_script = script
        elif _is_sticky_char(ch):
            if cur_script is not None:
                pending_sticky.append(ch)
            else:
                push(None, ch)
        else:
            if pending_sticky:
                for s_ch in pending_sticky:
                    push(None, s_ch)
                pending_sticky.clear()
            push(None, ch)
            cur_script = None

    if pending_sticky:
        for s_ch in pending_sticky:
            push(None, s_ch)

    return [(script, "".join(chars)) for script, chars in runs]


def _resolve_android_file(filename: str) -> Optional[str]:
    filename = (filename or "").strip()
    if not filename:
        return None
    lower = filename.lower()
    if any(bad in lower for bad in ("emoji", "clock", "color")):
        return None
    if os.path.isabs(filename):
        return filename if os.path.isfile(filename) else None
    for folder in _ANDROID_FONT_DIRS:
        candidate = os.path.join(folder, filename)
        if os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
            return candidate
    return None


def _pick_best_candidate(candidates: list[tuple[int, str, str]], want_bold: bool) -> Optional[str]:
    """Choose the best font path from ``(weight, style, path)`` entries."""
    if not candidates:
        return None
    target_weight = 700 if want_bold else 400

    def score(item: tuple[int, str, str]) -> tuple[int, int, int, int]:
        weight, style, path = item
        name = os.path.basename(path).lower()
        is_italic = 1 if style == "italic" else 0
        is_vf = 1 if "-vf." in name else 0
        is_ttc = 1 if name.endswith(".ttc") else 0
        return (is_italic, abs(weight - target_weight), is_vf, is_ttc)

    return min(candidates, key=score)[2]


def _build_android_cache() -> dict[tuple[str, bool], str]:
    by_script: dict[str, list[tuple[int, str, str]]] = {}

    for xml_path in _ANDROID_FONTS_XML:
        if not os.path.isfile(xml_path):
            continue
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
        except Exception:
            continue
        for family in root.iter("family"):
            lang_attr = (family.get("lang") or "").strip().lower()
            if not lang_attr:
                continue
            scripts: list[str] = []
            for part in lang_attr.replace(",", " ").split():
                token = part.strip()
                mapped = _ANDROID_LANG_TO_SCRIPT.get(token)
                if not mapped and "-" in token:
                    mapped = _ANDROID_LANG_TO_SCRIPT.get(token.split("-", 1)[0])
                if mapped:
                    for s in mapped:
                        if s not in scripts:
                            scripts.append(s)
            if not scripts:
                continue
            for font_el in family.findall("font"):
                fname = (font_el.text or "").strip()
                path = _resolve_android_file(fname)
                if not path:
                    continue
                try:
                    weight = int(font_el.get("weight") or "400")
                except ValueError:
                    weight = 400
                style = (font_el.get("style") or "normal").lower()
                for s in scripts:
                    by_script.setdefault(s, []).append((weight, style, path))

    cache: dict[tuple[str, bool], str] = {}
    for script, entries in by_script.items():
        for bold in (False, True):
            chosen = _pick_best_candidate(entries, bold)
            if chosen:
                cache[(script, bold)] = chosen

    # Fill any gaps using the well-known fallback filenames.
    for script, filenames in _ANDROID_FALLBACK_FILES.items():
        if (script, False) not in cache:
            for fname in filenames:
                path = _resolve_android_file(fname)
                if path:
                    cache[(script, False)] = path
                    break
        if (script, True) not in cache:
            base = cache.get((script, False))
            if base:
                base_name = os.path.basename(base)
                bold_path: Optional[str] = None
                for old, new in _ANDROID_BOLD_SUFFIXES:
                    if old in base_name:
                        cand = _resolve_android_file(base_name.replace(old, new))
                        if cand:
                            bold_path = cand
                            break
                cache[(script, True)] = bold_path or base

    return cache


def _build_windows_cache() -> dict[tuple[str, bool], str]:
    fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    cache: dict[tuple[str, bool], str] = {}
    if not os.path.isdir(fonts_dir):
        return cache
    for script, (regulars, bolds) in _WINDOWS_FONTS.items():
        for bold, names in ((False, regulars), (True, bolds)):
            for fname in names:
                path = os.path.join(fonts_dir, fname)
                if os.path.isfile(path) and os.path.getsize(path) > 0:
                    cache[(script, bold)] = path.replace("\\", "/")
                    break
        if (script, True) not in cache and (script, False) in cache:
            cache[(script, True)] = cache[(script, False)]
    return cache


def _build_linux_cache() -> dict[tuple[str, bool], str]:
    cache: dict[tuple[str, bool], str] = {}
    search_roots = ("/usr/share/fonts", "/usr/local/share/fonts")
    found_files: dict[str, str] = {}
    for root in search_roots:
        if not os.path.isdir(root):
            continue
        for dirpath, _dirs, files in os.walk(root):
            for fname in files:
                if fname.lower().endswith((".ttf", ".otf", ".ttc")):
                    found_files.setdefault(fname, os.path.join(dirpath, fname))
    for script, names in _ANDROID_FALLBACK_FILES.items():
        for fname in names:
            if fname in found_files:
                cache[(script, False)] = found_files[fname]
                cache[(script, True)] = found_files[fname]
                break
    return cache


def _get_cache() -> dict[tuple[str, bool], str]:
    global _font_cache
    if _font_cache is not None:
        return _font_cache
    if _is_android():
        _font_cache = _build_android_cache()
    elif sys.platform.startswith("win"):
        _font_cache = _build_windows_cache()
    else:
        _font_cache = _build_linux_cache()
    return _font_cache


def find_script_font(script: str, bold: bool = False) -> Optional[str]:
    """Return a system font file path supporting ``script``, or None."""
    cache = _get_cache()
    return cache.get((script, bold)) or cache.get((script, False))


def primary_script_font(text: str, bold: bool = False) -> Optional[str]:
    """Return a font path for the first non-default script found in ``text``.

    Used for widgets like ``TextInput`` that do not support inline markup.
    """
    if not text:
        return None
    for ch in text:
        script = detect_script(ch)
        if script is not None:
            font = find_script_font(script, bold=bold)
            if font:
                return font
    return None


def _escape_markup(text: str) -> str:
    """Escape characters special to Kivy label markup without importing Kivy."""
    return text.replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")


def format_kivy_markup(text: str, bold: bool = False) -> str:
    """Format text with Kivy ``[font=...]`` tags for all non-Latin script runs.

    Plain ASCII/Latin/Cyrillic/Greek strings without markup characters are
    returned unchanged. Mixed-script strings (such as Hindi + English + CJK)
    wrap only the non-default script runs so every character renders with a
    font that supports it.
    """
    if not text:
        return ""
    runs = split_script_runs(text)
    if not runs:
        return ""
    has_special_font = False
    parts: list[str] = []
    for script, chunk in runs:
        escaped = _escape_markup(chunk)
        font_path = find_script_font(script, bold=bold) if script else None
        if font_path:
            has_special_font = True
            parts.append(f"[font={font_path}]{escaped}[/font]")
        else:
            parts.append(escaped)
    if not has_special_font and "[" not in text and "]" not in text and "&" not in text:
        return text
    return "".join(parts)


def available_script_fonts() -> dict[str, str]:
    """Return the resolved regular font path for each detected script."""
    return {script: path for (script, bold), path in sorted(_get_cache().items()) if not bold}
