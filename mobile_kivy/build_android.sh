#!/usr/bin/env bash
# Build a debug APK. Run this on Linux or WSL, not in Git Bash on Windows.
# Requirements: buildozer, cython, openjdk-17, Android SDK/NDK (buildozer
# downloads the SDK/NDK on the first build).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/mobile_kivy/apk_src"

# Keep .buildozer and bin (build cache) for faster rebuilds.
mkdir -p "$SRC/core" "$SRC/assets" "$SRC/data" "$SRC/recipes"
rm -f "$SRC"/*.py "$SRC"/core/*.py
rm -rf "$SRC/recipes"

cp "$ROOT/mobile_kivy/main.py" "$SRC/main.py"
cp "$ROOT/mobile_kivy/app.py" "$SRC/app.py"
cp "$ROOT/mobile_kivy/buildozer.spec" "$SRC/buildozer.spec"
cp -r "$ROOT/mobile_kivy/recipes" "$SRC/recipes"
cp "$ROOT"/core/*.py "$SRC/core/"

# Force a rebuild of FFmpeg and the dist if the cached build was linked
# against OpenSSL (old recipe). The local recipe builds FFmpeg without it.
FF_DIR="$SRC/.buildozer/android/platform/build-arm64-v8a/build/other_builds/ffmpeg-sdl2"
DIST_DIR="$SRC/.buildozer/android/platform/build-arm64-v8a/dists/ytdlpdownloader"
FF_LIBS="$(find "$FF_DIR" "$DIST_DIR/libs" -name libffmpegbin.so 2>/dev/null || true)"
if [ -n "$FF_LIBS" ] && echo "$FF_LIBS" | xargs grep -ls "libssl.so" | grep -q .; then
    echo "Removing old OpenSSL-linked FFmpeg build"
    rm -rf "$FF_DIR" "$DIST_DIR"
fi
cp "$ROOT/assets/logo.png" "$SRC/assets/logo.png"
cp "$ROOT/mobile_kivy/data/icon.png" "$SRC/data/icon.png"
cp "$ROOT/mobile_kivy/data/presplash.png" "$SRC/data/presplash.png"

cd "$SRC"
buildozer -v android debug
echo "APK files:"
ls -l "$SRC/bin"/*.apk 2>/dev/null || true
