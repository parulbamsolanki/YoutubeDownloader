<div align="center">
  <img src="assets/logo.png" alt="YoutubeDownloader Logo" width="110" />
  <h1>YoutubeDownloader</h1>
  <p><strong>A fast, modern, cross-platform YouTube video, playlist, channel, and audio downloader for Windows Desktop and Android.</strong></p>
  <p>
    <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+" />
    <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20Android-0078D6" alt="Windows and Android" />
    <img src="https://img.shields.io/badge/Mobile-KivyMD%20%7C%20arm64--v8a-3DDC84?logo=android&logoColor=white" alt="Android KivyMD" />
    <img src="https://img.shields.io/badge/Powered%20by-yt--dlp-red" alt="yt-dlp" />
    <img src="https://img.shields.io/badge/Version-0.1.11-blue" alt="Version 0.1.11" />
  </p>
</div>

---

## Table of Contents

- [Overview](#overview)
- [Screenshots](#screenshots)
- [Downloads (Releases)](#downloads-releases)
- [Key Features](#key-features)
- [Supported Inputs & Formats](#supported-inputs--formats)
- [Getting Started (Run from Source)](#getting-started-run-from-source)
- [Building Binaries](#building-binaries)
- [Project Structure](#project-structure)
- [International Unicode Support](#international-unicode-support)
- [Troubleshooting](#troubleshooting)
- [Disclaimer](#disclaimer)

---

## Overview

**YoutubeDownloader** shares a single clean Python core (`core/`) across two native-feeling interfaces:

- **Desktop App (`desktop_tk/`)** — Built with Tkinter and CustomTkinter for Windows (packaged as a standalone `.exe` with PyInstaller).
- **Android Mobile App (`mobile_kivy/`)** — Built with Kivy and KivyMD with a bundled OpenSSL-free FFmpeg binary, automatic Android MediaStore export to the phone `Downloads` folder, and native system-font Unicode rendering.

---

## Screenshots

<div align="center">

| Animated Splash | Light Theme Queue | Overflow Menu | Dark Blue Theme |
| :---: | :---: | :---: | :---: |
| <img src="assets/screenshots/mobile_splash.png" alt="Animated Splash Screen" width="190" /> | <img src="assets/screenshots/mobile_home.png" alt="Mobile Home Light Theme" width="190" /> | <img src="assets/screenshots/mobile_menu.png" alt="Overflow Menu" width="190" /> | <img src="assets/screenshots/mobile_dark.png" alt="Mobile Home Dark Blue Theme" width="190" /> |

</div>

---

## Downloads (Releases)

Get ready-to-run binaries from the [**Latest Release**](https://github.com/parulbamsolanki/YoutubeDownloader/releases/latest):

| Platform | File | Requirements |
|---|---|---|
| **Windows Desktop** | `YoutubeDownloader.exe` | Windows 10/11 (64-bit), no Python required |
| **Android Mobile** | `ytdlpdownloader-0.1.11-arm64-v8a-debug.apk` | Android 7.0+ (API 24+), `arm64-v8a` |

> **Android install note:** Enable **Install unknown apps** for your browser or file manager when opening the `.apk`.
>
> **Windows SmartScreen note:** For unsigned executables, Windows may display *"Windows protected your PC"*. Click **More info → Run anyway**.

---

## Key Features

| Feature | Windows Desktop | Android Mobile |
|---|:---:|:---:|
| Single video, playlist, channel & `?search` queries | Yes | Yes |
| Multi-line batch input | Yes | Yes |
| Format & quality picker (MP4, WebM, MKV, M4A, MP3, OGG) | Yes | MP4 & M4A |
| Byte-weighted progress bars with speed & ETA | Yes | Yes |
| Automatic resume on network errors (`403` / `429` / `5xx`) | Yes | Yes |
| Persistent download queue (saved across restarts) | Yes | Yes |
| Built-in `FFmpeg` support (merge HD video + audio) | Auto-detect / Download | Bundled |
| Subtitle fetching & embedding (`vtt`/`srt`) | Yes | Optional |
| Audio metadata & cover art tagging | Yes | Yes |
| `cookies.txt` support for restricted videos | Yes | Yes |
| 6 color themes & download presets | Yes | Yes |
| Global Unicode script font rendering | System fonts | Android Noto Sans |
| Export directly to public `Downloads` folder + **Open** | Direct | MediaStore API |
| Animated launch splash screen (auto-opens app) | Instant | Yes |
| Compact 3-dot overflow menu (`Cookies`, `Settings`, `Open Downloads`, `Close`) | Toolbar | Yes |

### Available Themes
`Light` · `Dark Blue` · `Midnight` · `Emerald` · `Sunset` · `Graphite`

---

## Supported Inputs & Formats

### Input Examples
- **Video URL:** `https://www.youtube.com/watch?v=VIDEO_ID` or `https://youtu.be/VIDEO_ID`
- **Playlist URL:** `https://www.youtube.com/playlist?list=PLAYLIST_ID`
- **Channel / Handle:** `https://www.youtube.com/@ChannelName`
- **Search query:** `?lofi hip hop study beats`

### Filename Template Tokens
Customize output filenames in **Settings → File name template**:

| Token | Meaning |
|---|---|
| `$title` | Video title |
| `$author` | Channel name |
| `$id` | Video ID |
| `$num` | Playlist index number |
| `$date` | Upload date |
| `$ext` | File extension |

---

## Getting Started (Run from Source)

### Prerequisites
- Python **3.12+** (64-bit recommended)
- Optional on desktop: **FFmpeg** on `PATH` (for merging HD video + audio, MP3/OGG conversion, and subtitles). The desktop app can also download FFmpeg automatically if missing.

### 1. Clone and install dependencies

```bash
git clone https://github.com/parulbamsolanki/YoutubeDownloader.git
cd YoutubeDownloader

python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Run the Desktop App

```bash
python -m desktop_tk
```

### 3. Run the Mobile App Preview (Desktop)

```bash
python -m mobile_kivy
```

> On Windows machines without OpenGL 2.0 support, set `KIVY_GL_BACKEND=angle_sdl2` before launching.

---

## Building Binaries

### Windows Standalone EXE (PyInstaller)

```bash
pyinstaller --noconfirm YoutubeDownloader.spec
```

The executable is generated at `dist/YoutubeDownloader.exe`.

### Android APK (Buildozer on Linux / WSL)

Buildozer requires Linux or WSL (Ubuntu 22.04+ recommended):

```bash
bash mobile_kivy/build_android.sh
```

The APK is generated inside `mobile_kivy/apk_src/bin/`.

Key Android build highlights:
- `mobile_kivy/recipes/ffmpeg/` builds FFmpeg **without OpenSSL**, avoiding symbol conflicts with Python's OpenSSL 3 library.
- At runtime on Android, FFmpeg subprocesses use an isolated `LD_LIBRARY_PATH` containing only FFmpeg's own `.so` dependencies so Android system libraries always resolve BoringSSL cleanly.
- Finished downloads are exported via **Android MediaStore** (`MediaStore$Downloads`) directly to `/storage/emulated/0/Download`.

---

## Project Structure

```text
YoutubeDownloader/
├── assets/
│   ├── logo.ico                  # Windows application icon
│   ├── logo.png                  # App logo
│   └── screenshots/              # README preview images
├── core/                         # Shared backend logic
│   ├── downloader.py             # yt-dlp execution, progress, resume, subtitles
│   ├── ffmpeg.py                 # FFmpeg discovery, probe, isolated env hook
│   ├── log.py                    # Logging & yt-dlp logger bridge
│   ├── models.py                 # Data models (VideoInfo, DownloadJob, etc.)
│   ├── naming.py                 # Filename templates & collision handling
│   ├── options.py                # Format parsing & smart selection
│   ├── presets.py                # Download presets
│   ├── queue.py                  # Multi-threaded download queue manager
│   ├── queue_store.py            # Queue persistence (JSON)
│   ├── resolver.py               # URL classification & metadata lookup
│   ├── settings.py               # Settings load/save
│   ├── strings.py                # Shared UI strings
│   ├── tagger.py                 # Audio metadata & cover art tagging
│   ├── ui_theme.py               # Shared color palettes & formatters
│   ├── unicode_fonts.py          # Global Unicode script font resolver
│   └── updater.py                # yt-dlp update checker
├── desktop_tk/                   # Tkinter / CustomTkinter desktop UI
│   ├── app.py
│   ├── download_list.py
│   ├── hidden.py
│   ├── strings.py
│   ├── theme.py
│   └── dialogs/                  # Single, multiple, settings & cookies dialogs
├── mobile_kivy/                  # KivyMD Android app
│   ├── app.py
│   ├── main.py
│   ├── buildozer.spec
│   ├── build_android.sh
│   ├── data/                     # Launcher icon & presplash image
│   └── recipes/ffmpeg/           # Local p4a FFmpeg recipe (no OpenSSL)
├── scripts/
│   ├── entry.py                  # PyInstaller entry point
│   └── make_logo.py              # Generates logo & presplash assets
├── YoutubeDownloader.spec        # PyInstaller build specification
├── requirements.txt
└── .gitignore
```

---

## International Unicode Support

The mobile app includes `core/unicode_fonts.py`, which automatically detects non-Latin script runs and renders them using the **Noto Sans fonts already installed on the Android device** (zero extra APK bloat):

- **South Asian / Indic:** Devanagari (Hindi, Marathi, Nepali, Sanskrit), Bengali, Gurmukhi (Punjabi), Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam, Sinhala
- **Middle Eastern:** Arabic (Arabic, Persian, Urdu, Pashto), Hebrew, Syriac, Thaana
- **East & Southeast Asian:** Chinese (Han), Japanese (Hiragana, Katakana, Kanji), Korean (Hangul), Bopomofo, Thai, Lao, Khmer, Myanmar, Tibetan
- **Other world scripts:** Georgian, Armenian, Ethiopic, Cherokee, Mongolian, NKo, Tifinagh, Javanese, Balinese, Sundanese, and more
- **Latin, Extended Latin, Cyrillic, and Greek** use Roboto directly

Mixed-script titles (for example Hindi + English + Japanese) render cleanly in the same label.

---

## Troubleshooting

- **HD MP4 missing on desktop:** Install FFmpeg or allow the app to download it, then restart the app.
- **Age-restricted / private videos:** Export a Netscape-format `cookies.txt` file and set it under **Cookies** in the app menu.
- **Android `Open` button:** Completed files are saved to the phone's `Downloads` folder. If no default player is registered for a file type, the app opens a chooser or falls back to the `Downloads` folder.
- **Android download stopped in background:** Keep the app open while downloading large files; Android may pause background apps to save battery.

---

## Disclaimer

This project is provided for personal, educational, and authorized use only. Please respect copyright laws and YouTube's Terms of Service.
