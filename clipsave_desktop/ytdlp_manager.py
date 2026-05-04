from __future__ import annotations

import json
import os
import re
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
DENO_GITHUB_API_LATEST = "https://api.github.com/repos/denoland/deno/releases/latest"
FFMPEG_RELEASE_VERSION_URL = "https://www.gyan.dev/ffmpeg/builds/release-version"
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


def _creation_flags() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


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


def _read_text_url(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "ClipSave_desktop"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace").strip()


def _get_github_latest_tag(api_url: str, timeout: int = 15) -> str | None:
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "ClipSave_desktop",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    tag = str(data.get("tag_name") or "").strip()
    return tag or None


def _normalize_version(version: str | None) -> str | None:
    if not version:
        return None
    value = version.strip()
    if value.lower().startswith("v"):
        value = value[1:]
    return value or None


def _versions_match(local_version: str | None, latest_version: str | None) -> bool:
    local = _normalize_version(local_version)
    latest = _normalize_version(latest_version)
    if not local or not latest:
        return False
    return local == latest or local.startswith(latest)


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
    local_version: str | None
    latest_version: str | None
    update_available: bool
    error: str | None = None


@dataclass(frozen=True, slots=True)
class DenoStatus:
    exists: bool
    location: str | None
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
            creationflags=_creation_flags(),
        )
        if completed.returncode == 0:
            return completed.stdout.strip().splitlines()[0].strip()
    except Exception:
        return None
    return None


def get_latest_version(timeout: int = 15) -> str | None:
    return _get_github_latest_tag(GITHUB_API_LATEST, timeout)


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

    update_available = exists and not _versions_match(local_version, latest_version)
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

    fd, tmp_name = tempfile.mkstemp(prefix="yt-dlp-", suffix=".exe", dir=str(APP_DIR))
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        _download_url_to_file(YTDLP_EXE_LATEST_URL, tmp_path, 60, progress, "Скачивание yt-dlp.exe")
        if tmp_path.stat().st_size < 1024 * 1024:
            raise RuntimeError("Скачанный yt-dlp.exe подозрительно маленький. Обновление отменено.")
        tmp_path.replace(YTDLP_EXE_PATH)
        if progress:
            version = _run_version()
            progress(f"yt-dlp.exe готов. Версия: {version or 'не удалось определить'}")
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


def _ffmpeg_exe_for_status() -> Path | None:
    local_files = [
        APP_DIR / "ffmpeg.exe",
        FFMPEG_EXE_PATH,
    ]
    for path in local_files:
        if path.exists():
            return path

    found = shutil.which("ffmpeg")
    if found:
        return Path(found)
    return None


def _run_ffmpeg_version() -> str | None:
    ffmpeg_path = _ffmpeg_exe_for_status()
    if not ffmpeg_path:
        return None
    try:
        completed = subprocess.run(
            [str(ffmpeg_path), "-version"],
            cwd=str(APP_DIR),
            text=True,
            capture_output=True,
            timeout=15,
            creationflags=_creation_flags(),
        )
        if completed.returncode != 0:
            return None
        first_line = completed.stdout.strip().splitlines()[0].strip()
        match = re.search(r"ffmpeg version\s+([^\s]+)", first_line, flags=re.IGNORECASE)
        if not match:
            return first_line or None
        version = match.group(1).strip()
        version = version.removeprefix("n") if version.startswith("n") and version[1:2].isdigit() else version
        version = version.split("-")[0].strip()
        return version or None
    except Exception:
        return None


def get_latest_ffmpeg_version(timeout: int = 15) -> str | None:
    return _read_text_url(FFMPEG_RELEASE_VERSION_URL, timeout)


def check_ffmpeg_status() -> FfmpegStatus:
    location = find_ffmpeg_location()
    exists = bool(location)
    local_version = _run_ffmpeg_version()
    try:
        latest_version = get_latest_ffmpeg_version()
    except Exception as exc:
        return FfmpegStatus(
            exists=exists,
            location=location,
            local_version=local_version,
            latest_version=None,
            update_available=False,
            error=str(exc),
        )

    update_available = exists and not _versions_match(local_version, latest_version)
    return FfmpegStatus(
        exists=exists,
        location=location,
        local_version=local_version,
        latest_version=latest_version,
        update_available=update_available,
    )


def _find_7zip_exe() -> Path | None:
    for name in ("7z", "7z.exe", "7zz", "7zz.exe"):
        found = shutil.which(name)
        if found:
            return Path(found)

    candidates = []
    for env_name in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(env_name)
        if root:
            candidates.append(Path(root) / "7-Zip" / "7z.exe")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Programs" / "7-Zip" / "7z.exe")

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _extract_archive_with_7zip(archive_path: Path, extract_dir: Path, progress: Callable[[str], None] | None = None) -> None:
    seven_zip = _find_7zip_exe()
    if not seven_zip:
        raise RuntimeError(
            "Стандартная распаковка архива FFmpeg не сработала, а 7-Zip не найден. "
            "Установи 7-Zip или добавь 7z.exe в PATH, затем повтори установку FFmpeg."
        )

    if progress:
        progress(f"Стандартная распаковка не сработала. Пробую распаковать через 7-Zip: {seven_zip}")

    completed = subprocess.run(
        [str(seven_zip), "x", str(archive_path), f"-o{extract_dir}", "-y"],
        cwd=str(APP_DIR),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=180,
        creationflags=_creation_flags(),
    )
    if completed.returncode != 0:
        raise RuntimeError("7-Zip не смог распаковать архив FFmpeg.\n" + completed.stdout.strip())


def _copy_extracted_tool(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=target.stem + "-", suffix=target.suffix, dir=str(target.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(source, tmp_path)
        tmp_path.replace(target)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass


def _install_ffmpeg_from_extracted_dir(extract_dir: Path) -> None:
    ffmpeg_source: Path | None = None
    ffprobe_source: Path | None = None

    for path in extract_dir.rglob("*.exe"):
        name = path.name.lower()
        if name == "ffmpeg.exe":
            ffmpeg_source = path
        elif name == "ffprobe.exe":
            ffprobe_source = path

    if not ffmpeg_source:
        raise RuntimeError("В архиве не найден ffmpeg.exe.")

    _copy_extracted_tool(ffmpeg_source, FFMPEG_EXE_PATH)
    if ffprobe_source:
        _copy_extracted_tool(ffprobe_source, FFPROBE_EXE_PATH)


def download_ffmpeg(progress: Callable[[str], None] | None = None) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    FFMPEG_BIN_DIR.mkdir(parents=True, exist_ok=True)
    if progress:
        progress("Скачиваю FFmpeg release essentials для Windows...")

    fd, tmp_name = tempfile.mkstemp(prefix="ffmpeg-", suffix=".zip", dir=str(APP_DIR))
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        _download_url_to_file(FFMPEG_ZIP_URL, tmp_path, 180, progress, "Скачивание ffmpeg")

        if tmp_path.stat().st_size < 10 * 1024 * 1024:
            raise RuntimeError("Скачанный архив FFmpeg подозрительно маленький. Установка отменена.")

        with tempfile.TemporaryDirectory(prefix="ffmpeg-extract-", dir=str(APP_DIR)) as extract_name:
            extract_dir = Path(extract_name)
            try:
                with zipfile.ZipFile(tmp_path) as archive:
                    archive.extractall(extract_dir)
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as exc:
                if progress:
                    progress(f"Стандартная распаковка ZIP не сработала: {exc}")
                _extract_archive_with_7zip(tmp_path, extract_dir, progress)

            _install_ffmpeg_from_extracted_dir(extract_dir)

        if progress:
            version = _run_ffmpeg_version()
            progress(f"ffmpeg.exe готов. Версия: {version or 'не удалось определить'}")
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


def _run_deno_version() -> str | None:
    path = find_deno_path()
    if not path:
        return None
    try:
        completed = subprocess.run(
            [path, "--version"],
            cwd=str(APP_DIR),
            text=True,
            capture_output=True,
            timeout=15,
            creationflags=_creation_flags(),
        )
        if completed.returncode != 0:
            return None
        first_line = completed.stdout.strip().splitlines()[0].strip()
        match = re.search(r"deno\s+([^\s]+)", first_line, flags=re.IGNORECASE)
        if match:
            return match.group(1).strip()
        return first_line or None
    except Exception:
        return None


def get_latest_deno_version(timeout: int = 15) -> str | None:
    return _get_github_latest_tag(DENO_GITHUB_API_LATEST, timeout)


def check_deno_status() -> DenoStatus:
    path = find_deno_path()
    exists = bool(path)
    local_version = _run_deno_version()
    try:
        latest_version = get_latest_deno_version()
    except Exception as exc:
        return DenoStatus(
            exists=exists,
            location=path,
            local_version=local_version,
            latest_version=None,
            update_available=False,
            error=str(exc),
        )

    update_available = exists and not _versions_match(local_version, latest_version)
    return DenoStatus(
        exists=exists,
        location=path,
        local_version=local_version,
        latest_version=latest_version,
        update_available=update_available,
    )


def download_deno(progress: Callable[[str], None] | None = None) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    DENO_DIR.mkdir(parents=True, exist_ok=True)
    if progress:
        progress("Скачиваю Deno runtime для Windows...")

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
            version = _run_deno_version()
            progress(f"deno.exe готов. Версия: {version or 'не удалось определить'}")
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
