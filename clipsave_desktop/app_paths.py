from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "ClipSave Desktop"
PROJECT_NAME = "ClipSave_desktop"


def app_dir() -> Path:
    """Return folder where the EXE lives, or the project root in development mode."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def resource_dir() -> Path:
    """Return folder with internal resources in dev mode or PyInstaller unpack dir."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base)
    return Path(__file__).resolve().parents[1]


APP_DIR = app_dir()
SETTINGS_PATH = APP_DIR / "settings.json"
RULES_PATH = APP_DIR / "download_rules.json"
COOKIES_PATH = APP_DIR / "cookies.txt"
YTDLP_EXE_PATH = APP_DIR / "yt-dlp.exe"
LOG_DIR = APP_DIR / "logs"
