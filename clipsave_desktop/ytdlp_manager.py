from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .app_paths import APP_DIR, YTDLP_EXE_PATH

GITHUB_API_LATEST = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
YTDLP_EXE_LATEST_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"


@dataclass(frozen=True, slots=True)
class YtDlpStatus:
    exists: bool
    local_version: str | None
    latest_version: str | None
    update_available: bool
    error: str | None = None


def _run_version() -> str | None:
    if not YTDLP_EXE_PATH.exists():
        return None
    try:
        completed = subprocess.run(
            [str(YTDLP_EXE_PATH), "--version"],
            cwd=str(APP_DIR),
            text=True,
            capture_output=True,
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if completed.returncode == 0:
            return completed.stdout.strip().splitlines()[0].strip()
    except Exception:
        return None
    return None


def get_latest_version(timeout: int = 15) -> str | None:
    req = urllib.request.Request(
        GITHUB_API_LATEST,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "ClipSave_desktop",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    tag = str(data.get("tag_name") or "").strip()
    return tag or None


def check_status() -> YtDlpStatus:
    exists = YTDLP_EXE_PATH.exists()
    local_version = _run_version()
    try:
        latest_version = get_latest_version()
    except Exception as exc:
        return YtDlpStatus(
            exists=exists,
            local_version=local_version,
            latest_version=None,
            update_available=False,
            error=str(exc),
        )

    update_available = bool(local_version and latest_version and local_version != latest_version)
    return YtDlpStatus(
        exists=exists,
        local_version=local_version,
        latest_version=latest_version,
        update_available=update_available,
    )


def download_ytdlp(progress: Callable[[str], None] | None = None) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    if progress:
        progress("Скачиваю yt-dlp.exe с официального GitHub-релиза...")

    req = urllib.request.Request(
        YTDLP_EXE_LATEST_URL,
        headers={"User-Agent": "ClipSave_desktop"},
    )
    fd, tmp_name = tempfile.mkstemp(prefix="yt-dlp-", suffix=".exe", dir=str(APP_DIR))
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        with urllib.request.urlopen(req, timeout=60) as response, tmp_path.open("wb") as out:
            shutil.copyfileobj(response, out)
        if tmp_path.stat().st_size < 1024 * 1024:
            raise RuntimeError("Скачанный yt-dlp.exe подозрительно маленький. Обновление отменено.")
        tmp_path.replace(YTDLP_EXE_PATH)
        if progress:
            progress("yt-dlp.exe готов.")
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass


def find_ffmpeg_location() -> str | None:
    local_files = [
        APP_DIR / "ffmpeg.exe",
        APP_DIR / "ffmpeg" / "bin" / "ffmpeg.exe",
    ]
    for path in local_files:
        if path.exists():
            if path.name.lower() == "ffmpeg.exe":
                return str(path.parent)
            return str(path)

    found = shutil.which("ffmpeg")
    if found:
        return str(Path(found).parent)
    return None
