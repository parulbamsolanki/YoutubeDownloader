# Mobile App (KivyMD / Android)

Mobile frontend sharing the `core/` package with the desktop app.

## Desktop Preview

```bash
pip install -r requirements.txt
python -m mobile_kivy
```

On Windows systems without OpenGL 2.0 support, set `KIVY_GL_BACKEND=angle_sdl2`.

## Key Features

- Animated splash screen that launches directly into the app
- Compact header with overflow menu (`Cookies`, `Settings`, `Open Downloads`, `Close`)
- Single video, playlist, channel, and `?search` downloads
- Background thumbnail loading
- Download queue saved and restored across restarts
- Automatic export to `/storage/emulated/0/Download` via Android MediaStore
- Bundled FFmpeg (built without OpenSSL via `recipes/ffmpeg/`) with isolated `LD_LIBRARY_PATH`
- Global Unicode script support using Android system fonts

## Build Android APK (Linux / WSL)

Buildozer requires Linux or WSL:

```bash
bash mobile_kivy/build_android.sh
```

The generated APK is written to `mobile_kivy/apk_src/bin/`.
