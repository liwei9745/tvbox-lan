#!/usr/bin/env python3
"""Regenerate all raster TVBox-LAN logo / Android launcher / banner assets.

TRUE SOURCE: admin/assets/img/logo-static.svg (1024x1024).
logo-1024.png is rendered from that SVG in a 1024x1024 viewport with NO scaling.
Do NOT create smaller PNGs by screenshotting a 512px viewport without scaling the SVG:
that is what caused the old 512 PNG to contain only the top-left 1/4 of the logo.
"""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
MASTER = ROOT / "admin" / "assets" / "img" / "logo-1024.png"
RES = ROOT / "apps" / "tvbox-lan-android" / "app" / "src" / "main" / "res"


def master():
    im = Image.open(MASTER).convert("RGBA")
    assert im.size == (1024, 1024), im.size
    return im


def resize(im, size):
    return im.resize((size, size), Image.Resampling.LANCZOS)


def main():
    m = master()
    # 1) shared web logo PNGs
    for s in (16, 32, 64, 128, 256, 512):
        resize(m, s).save(ROOT / "admin" / "assets" / "img" / f"logo-{s}.png", optimize=True)
    # favicon / desktop icons
    resize(m, 64).save(ROOT / "admin" / "assets" / "img" / "favicon.ico", format="ICO", sizes=[(16,16),(32,32),(48,48),(64,64)])
    resize(m, 512).save(ROOT / "apps" / "tvbox-lan-desktop" / "assets" / "icon.png", optimize=True)
    resize(m, 256).save(ROOT / "apps" / "tvbox-lan-desktop" / "assets" / "icon.ico", format="ICO", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
    # 2) legacy Android launcher icons
    legacy = {"mdpi":48, "hdpi":72, "xhdpi":96, "xxhdpi":144, "xxxhdpi":192}
    for d, s in legacy.items():
        resize(m, s).save(RES / f"mipmap-{d}" / "ic_launcher.png", optimize=True)
        resize(m, s).save(RES / f"mipmap-{d}" / "ic_launcher_round.png", optimize=True)
    # 3) adaptive icon foreground (108dp canvas; logo occupies 72dp -> safe zone)
    fg = {"mdpi":108, "hdpi":162, "xhdpi":216, "xxhdpi":324, "xxxhdpi":432}
    for d, s in fg.items():
        canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        sz = s * 2 // 3
        logo = resize(m, sz)
        canvas.alpha_composite(logo, ((s - sz)//2, (s - sz)//2))
        canvas.save(RES / f"mipmap-{d}" / "ic_launcher_foreground.png", optimize=True)
    # 4) Android TV banner: REPLACE the old top-left crop with the full logo
    bp = RES / "drawable-xhdpi" / "tv_banner.png"
    banner = Image.open(bp).convert("RGBA")
    bg = banner.getpixel((10, 10))
    d = ImageDraw.Draw(banner)
    d.rectangle((18, 38, 121, 141), fill=bg)
    banner.alpha_composite(resize(m, 104), (18, 38))
    banner.convert("RGB").save(bp, optimize=True)
    print("logo assets regenerated from 1024 full SVG master")


if __name__ == "__main__":
    main()
