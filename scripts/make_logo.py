"""Draw the app logo and presplash.

Writes assets/logo.png, assets/logo.ico, and mobile_kivy/data/presplash.png.
Run:  .venv/Scripts/python.exe scripts/make_logo.py
"""

from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
SIZE = 512


def _gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGB", (size, size))
    pixels = image.load()
    for y in range(size):
        t = y / (size - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(size):
            pixels[x, y] = color
    return image


def make_logo(size: int = SIZE) -> Image.Image:
    # Rounded square with a blue-to-cyan diagonal gradient.
    gradient = _gradient(size, (28, 78, 216), (0, 168, 232))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=int(size * 0.22), fill=255
    )
    logo = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    logo.paste(gradient, (0, 0), mask)

    draw = ImageDraw.Draw(logo)
    white = (255, 255, 255, 255)

    # Play triangle inside a ring, top center.
    cx, cy = size // 2, int(size * 0.35)
    r = int(size * 0.15)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=white, width=int(size * 0.035))
    tri = [
        (cx - int(r * 0.35), cy - int(r * 0.5)),
        (cx - int(r * 0.35), cy + int(r * 0.5)),
        (cx + int(r * 0.55), cy),
    ]
    draw.polygon(tri, fill=white)

    # Down arrow.
    arrow_w = int(size * 0.09)
    top_y = int(size * 0.55)
    tip_y = int(size * 0.80)
    draw.rectangle(
        (cx - arrow_w // 2, top_y, cx + arrow_w // 2, int(size * 0.72)), fill=white
    )
    head = int(size * 0.15)
    draw.polygon(
        [(cx - head, int(size * 0.68)), (cx + head, int(size * 0.68)), (cx, tip_y)],
        fill=white,
    )

    # Tray on the bottom.
    tray_y = int(size * 0.84)
    tray_w = int(size * 0.34)
    stroke = int(size * 0.035)
    draw.line(
        [(cx - tray_w, tray_y - int(size * 0.11)), (cx - tray_w, tray_y),
         (cx + tray_w, tray_y), (cx + tray_w, tray_y - int(size * 0.11))],
        fill=white,
        width=stroke,
        joint="curve",
    )
    return logo


def make_presplash(width: int = 1080, height: int = 1920) -> Image.Image:
    """Portrait Android presplash image: gradient, logo, app name, tagline."""
    bg = Image.new("RGB", (width, height))
    pixels = bg.load()
    for y in range(height):
        t = y / (height - 1)
        color = (int(28 + (0 - 28) * t), int(78 + (168 - 78) * t), int(216 + (232 - 216) * t))
        for x in range(width):
            pixels[x, y] = color
    image = bg

    logo = make_logo(512)
    lx = (width - 512) // 2
    ly = int(height * 0.34)
    image.paste(logo, (lx, ly), logo)

    draw = ImageDraw.Draw(image)
    white = (255, 255, 255)
    try:
        title_font = ImageFont.load_default(size=84)
        sub_font = ImageFont.load_default(size=36)
    except TypeError:
        title_font = ImageFont.load_default()
        sub_font = ImageFont.load_default()

    def centered(text: str, font, y: int) -> None:
        box = draw.textbbox((0, 0), text, font=font)
        w = box[2] - box[0]
        draw.text(((width - w) // 2, y), text, fill=white, font=font)

    centered("YoutubeDownloader", title_font, int(height * 0.61))
    centered("Video, playlist, and audio downloads", sub_font, int(height * 0.68))
    return image


def main() -> None:
    os.makedirs(ASSETS, exist_ok=True)
    logo = make_logo()
    png_path = os.path.join(ASSETS, "logo.png")
    logo.save(png_path)
    ico_path = os.path.join(ASSETS, "logo.ico")
    logo.save(ico_path, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Wrote", png_path)
    print("Wrote", ico_path)

    mobile_data = os.path.join(ROOT, "mobile_kivy", "data")
    os.makedirs(mobile_data, exist_ok=True)
    splash_path = os.path.join(mobile_data, "presplash.png")
    make_presplash().save(splash_path)
    print("Wrote", splash_path)


if __name__ == "__main__":
    main()
