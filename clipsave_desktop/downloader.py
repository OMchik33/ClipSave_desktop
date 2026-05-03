from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .app_paths import APP_DIR, COOKIES_PATH, YTDLP_EXE_PATH
from .rules import FormatAttempt, get_attempts
from .ytdlp_manager import find_deno_path, find_ffmpeg_location


class DownloadError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class DownloadRequest:
    url: str
    mode: str
    download_dir: Path
    max_height: int
    use_cookies: bool = True


def _creation_flags() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _base_command(request: DownloadRequest) -> list[str]:
    if not YTDLP_EXE_PATH.exists():
        raise DownloadError("Не найден yt-dlp.exe рядом с приложением.")

    request.download_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(YTDLP_EXE_PATH),
        "--newline",
        "--no-playlist",
        "--restrict-filenames",
        "--windows-filenames",
        "--paths",
        str(request.download_dir),
        "--output",
        "%(title).180s [%(id)s].%(ext)s",
    ]

    if request.use_cookies and COOKIES_PATH.exists():
        cmd += ["--cookies", str(COOKIES_PATH)]

    ffmpeg_location = find_ffmpeg_location()
    if ffmpeg_location:
        cmd += ["--ffmpeg-location", ffmpeg_location]

    deno_path = find_deno_path()
    if deno_path:
        cmd += ["--js-runtimes", f"deno:{deno_path}"]

    return cmd


def _run_command(
    cmd: list[str],
    progress: Callable[[str], None],
) -> tuple[int, str]:
    process = subprocess.Popen(
        cmd,
        cwd=str(APP_DIR),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=1,
        creationflags=_creation_flags(),
    )

    output_lines: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        clean = line.rstrip("\r\n")
        output_lines.append(clean)
        if clean:
            progress(clean)

    return process.wait(), "\n".join(output_lines)


def _run_with_attempts(
    request: DownloadRequest,
    attempts: list[FormatAttempt],
    progress: Callable[[str], None],
) -> None:
    last_output = ""
    for attempt in attempts:
        progress(f"Пробую формат: {attempt.label}")
        cmd = _base_command(request) + ["--format", attempt.format_selector]

        if request.mode == "audio":
            cmd += ["--extract-audio", "--audio-format", "mp3", "--audio-quality", "0"]

        cmd.append(request.url)
        code, output = _run_command(cmd, progress)
        last_output = output
        if code == 0:
            progress("Готово.")
            return

        progress(f"Попытка не удалась: {attempt.label}")

    raise DownloadError(_short_error(last_output) or "Все попытки скачивания завершились ошибкой.")


def _short_error(output: str) -> str:
    patterns = [
        r"ERROR:\s*(.+)",
        r"Unsupported URL:\s*(.+)",
    ]
    for pattern in patterns:
        matches = re.findall(pattern, output, flags=re.IGNORECASE)
        if matches:
            return matches[-1].strip()
    tail = "\n".join(output.splitlines()[-8:]).strip()
    return tail


def download_media(request: DownloadRequest, progress: Callable[[str], None]) -> None:
    if request.mode not in {"video", "audio", "thumbnail"}:
        raise DownloadError(f"Неизвестный режим: {request.mode}")

    if request.mode == "thumbnail":
        cmd = _base_command(request) + [
            "--skip-download",
            "--write-thumbnail",
            "--convert-thumbnails",
            "jpg",
            request.url,
        ]
        code, output = _run_command(cmd, progress)
        if code != 0:
            raise DownloadError(_short_error(output) or "Не удалось скачать обложку.")
        progress("Обложка скачана.")
        return

    attempts = get_attempts(request.url, request.mode, request.max_height)
    _run_with_attempts(request, attempts, progress)


def analyze_url(url: str, use_cookies: bool, progress: Callable[[str], None]) -> None:
    cmd = [
        str(YTDLP_EXE_PATH),
        "--no-playlist",
        "--print",
        "title",
        "--print",
        "duration_string",
        "--print",
        "webpage_url",
    ]
    if use_cookies and COOKIES_PATH.exists():
        cmd += ["--cookies", str(COOKIES_PATH)]

    deno_path = find_deno_path()
    if deno_path:
        cmd += ["--js-runtimes", f"deno:{deno_path}"]

    cmd.append(url)

    code, output = _run_command(cmd, progress)
    if code != 0:
        raise DownloadError(_short_error(output) or "Не удалось проанализировать ссылку.")
