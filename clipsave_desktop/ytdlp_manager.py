from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .app_paths import APP_DIR, DENO_DIR, DENO_EXE_PATH, FFMPEG_BIN_DIR, FFMPEG_EXE_PATH, FFPROBE_EXE_PATH, YTDLP_EXE_PATH

GITHUB_API_LATEST = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
YTDLP_EXE_LATEST_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
FFMPEG_ZIP_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
DENO_ZIP_URL = "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip"
PROGRESS_PREFIX = "__CLIPSAVE_PROGRESS__:"


def _emit_percent(progress: Callable[[str], None] | None, percent: int, label: str = "") -> None:
    if not progress:
        return
    percent = max(0, min(100, int(percent)))
    safe_label = label.replace("\n", " ").strip()
    progress(f"{PROGRESS_PREFIX}{percent}:{safe_label}")


def _download_url_to_file(url: str, target: Path, timeout: int, progress: Callable[[str], None] | None, label: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "ClipSave_desktop"})
    with urllib.request.urlopen(req, timeout=timeout) as response, target.open("wb") as out:
        total_raw = response.headers.get("Content-Length")
        try:
            total = int(total_raw) if total_raw else 0
        except ValueError:
            total = 0

        downloaded = 0
        last_percent = -1
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
            downloaded += len(chunk)
            if total > 0:
                percent = int(downloaded * 100 / total)
                if percent != last_percent:
                    last_percent = percent
                    _emit_percent(progress, percent, label)
        if total > 0:
            _emit_percent(progress, 100, label)


@dataclass(frozen=True, slots=True)
class YtDlpStatus:
    exists: bool
    local_version: str | None
    latest_version: str | None
    update_available: bool
    error: str | None = None


@dataclass(frozen=True, slots=True)
class FfmpegStatus:
    exists: bool
    location: str | None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class DenoStatus:
    exists: bool
    location: str | None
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
        _download_url_to_file(YTDLP_EXE_LATEST_URL, tmp_path, 60, progress, "Скачивание yt-dlp.exe")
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
        FFMPEG_EXE_PATH,
    ]
    for path in local_files:
        if path.exists():
            return str(path.parent)

    found = shutil.which("ffmpeg")
    if found:
        return str(Path(found).parent)
    return None


def check_ffmpeg_status() -> FfmpegStatus:
    location = find_ffmpeg_location()
    return FfmpegStatus(exists=bool(location), location=location)


def download_ffmpeg(progress: Callable[[str], None] | None = None) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    FFMPEG_BIN_DIR.mkdir(parents=True, exist_ok=True)
    if progress:
        progress("Скачиваю FFmpeg release essentials для Windows...")

    req = urllib.request.Request(
        FFMPEG_ZIP_URL,
        headers={"User-Agent": "ClipSave_desktop"},
    )
    fd, tmp_name = tempfile.mkstemp(prefix="ffmpeg-", suffix=".zip", dir=str(APP_DIR))
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        _download_url_to_file(FFMPEG_ZIP_URL, tmp_path, 180, progress, "Скачивание ffmpeg")

        if tmp_path.stat().st_size < 10 * 1024 * 1024:
            raise RuntimeError("Скачанный архив FFmpeg подозрительно маленький. Установка отменена.")

        ffmpeg_member: str | None = None
        ffprobe_member: str | None = None
        with zipfile.ZipFile(tmp_path) as archive:
            for name in archive.namelist():
                normalized = name.replace("\\", "/").lower()
                if normalized.endswith("/bin/ffmpeg.exe"):
                    ffmpeg_member = name
                elif normalized.endswith("/bin/ffprobe.exe"):
                    ffprobe_member = name

            if not ffmpeg_member:
                raise RuntimeError("В архиве не найден ffmpeg.exe.")

            _extract_zip_member(archive, ffmpeg_member, FFMPEG_EXE_PATH)
            if ffprobe_member:
                _extract_zip_member(archive, ffprobe_member, FFPROBE_EXE_PATH)

        if progress:
            progress("ffmpeg.exe готов.")
            if FFPROBE_EXE_PATH.exists():
                progress("ffprobe.exe готов.")
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass


def find_deno_path() -> str | None:
    local_files = [
        APP_DIR / "deno.exe",
        DENO_EXE_PATH,
    ]
    for path in local_files:
        if path.exists():
            return str(path)

    found = shutil.which("deno")
    if found:
        return str(Path(found))
    return None


def check_deno_status() -> DenoStatus:
    path = find_deno_path()
    return DenoStatus(exists=bool(path), location=path)


def download_deno(progress: Callable[[str], None] | None = None) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    DENO_DIR.mkdir(parents=True, exist_ok=True)
    if progress:
        progress("Скачиваю Deno runtime для Windows...")

    req = urllib.request.Request(
        DENO_ZIP_URL,
        headers={"User-Agent": "ClipSave_desktop"},
    )
    fd, tmp_name = tempfile.mkstemp(prefix="deno-", suffix=".zip", dir=str(APP_DIR))
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        _download_url_to_file(DENO_ZIP_URL, tmp_path, 120, progress, "Скачивание deno.exe")

        if tmp_path.stat().st_size < 5 * 1024 * 1024:
            raise RuntimeError("Скачанный архив Deno подозрительно маленький. Установка отменена.")

        with zipfile.ZipFile(tmp_path) as archive:
            deno_member: str | None = None
            for name in archive.namelist():
                normalized = name.replace("\\", "/").lower()
                if normalized.endswith("deno.exe"):
                    deno_member = name
                    break

            if not deno_member:
                raise RuntimeError("В архиве не найден deno.exe.")

            _extract_zip_member(archive, deno_member, DENO_EXE_PATH)

        if progress:
            progress("deno.exe готов.")
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass


def _extract_zip_member(archive: zipfile.ZipFile, member: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=target.stem + "-", suffix=target.suffix, dir=str(target.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with archive.open(member) as source, tmp_path.open("wb") as out:
            shutil.copyfileobj(source, out)
        tmp_path.replace(target)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
