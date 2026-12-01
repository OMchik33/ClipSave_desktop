from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path

from .app_paths import SETTINGS_PATH, APP_DIR


@dataclass(slots=True)
class AppSettings:
    download_dir: str
    max_height: int = 1080
    cookies_file: str = ""
    convert_video_to_mp4: bool = True
    last_mode: str = "video"


def default_download_dir() -> Path:
    from PySide6.QtCore import QStandardPaths
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation))


def default_settings() -> AppSettings:
    return AppSettings(download_dir=str(default_download_dir()))


def load_settings() -> AppSettings:
    if not SETTINGS_PATH.exists():
        settings = default_settings()
        save_settings(settings)
        return settings

    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        if "cookies_file" not in data and data.get("use_cookies") and (APP_DIR / "cookies.txt").is_file():
            data["cookies_file"] = str(APP_DIR / "cookies.txt")
        defaults = asdict(default_settings())
        defaults.update({key: value for key, value in data.items() if key in defaults})
        return AppSettings(**defaults)
    except Exception:
        broken = SETTINGS_PATH.with_suffix(".broken.json")
        try:
            SETTINGS_PATH.replace(broken)
        except Exception:
            pass
        settings = default_settings()
        save_settings(settings)
        return settings


def save_settings(settings: AppSettings) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(
        json.dumps(asdict(settings), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
