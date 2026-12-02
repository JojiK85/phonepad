"""Sync PhonePad static web UI assets into the Android APK assets folder."""

from __future__ import annotations

from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
STATIC_SRC = ROOT / "static"
ANDROID_WEB_DST = ROOT / "android" / "app" / "src" / "main" / "assets" / "web"
ANDROID_ICON_DST = ROOT / "android" / "app" / "src" / "main" / "res" / "mipmap-xxxhdpi" / "ic_launcher.png"


def sync() -> None:
    web_static_dst = ANDROID_WEB_DST / "static"
    web_static_dst.mkdir(parents=True, exist_ok=True)

    for rel in ("index.html", "manifest.json"):
        shutil.copy2(STATIC_SRC / rel, ANDROID_WEB_DST / rel)

    for rel in ("style.css", "app.js", "icon-192.png", "icon-512.png"):
        shutil.copy2(STATIC_SRC / rel, web_static_dst / rel)

    ANDROID_ICON_DST.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(STATIC_SRC / "icon-512.png", ANDROID_ICON_DST)
    print(f"Synced web assets -> {ANDROID_WEB_DST}")


if __name__ == "__main__":
    sync()
