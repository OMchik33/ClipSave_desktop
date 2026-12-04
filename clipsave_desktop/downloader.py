from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .app_paths import APP_DIR, FFMPEG_EXE_PATH, FFPROBE_EXE_PATH, YTDLP_EXE_PATH
from .rules import FormatAttempt, get_attempts
from .ytdlp_manager import find_deno_path, find_ffmpeg_location


class DownloadError(RuntimeError):
    pass


class FormatsExhausted(DownloadError):
    pass


PROGRESS_PREFIX = "__CLIPSAVE_PROGRESS__:"

# Apply these rules before yt-dlp expands the output filename template.
_TITLE_QUOTES = r"[\"«»“”„‟‘’‚‛＂]"
_TITLE_UNSAFE = (
    r"[<>:/\\|?*\x00-\x1f\x7f-\x9f"
    r"\U0001F000-\U0001FAFF\u2600-\u27BF"
    r"\u2300-\u23FF\u2B00-\u2BFF"
    r"\u200D\uFE0E\uFE0F\U000E0020-\U000E007F"
    r"\u00A9\u00AE\u203C\u2049\u2122\u2139\u3030\u303D\u3297\u3299]"
    r"|[0-9#*]\uFE0F?\u20E3"
)



def _emit_percent(progress: Callable[[str], None], percent: int, label: str = "") -> None:
    percent = max(0, min(100, int(percent)))
    safe_label = label.replace("\n", " ").strip()
    progress(f"{PROGRESS_PREFIX}{percent}:{safe_label}")


@dataclass(frozen=True, slots=True)
class DownloadRequest:
    url: str
    mode: str
    download_dir: Path
    max_height: int
    cookies_file: str = ""
    convert_video_to_mp4: bool = False


def _creation_flags() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _add_common_options(cmd: list[str], cookies_file: str) -> list[str]:
    if cookies_file:
        if not Path(cookies_file).is_file():
            raise DownloadError("Выбранный файл cookies не найден.")
        cmd += ["--cookies", cookies_file]

    ffmpeg_location = find_ffmpeg_location()
    if ffmpeg_location:
        cmd += ["--ffmpeg-location", ffmpeg_location]

    deno_path = find_deno_path()
    if deno_path:
        cmd += ["--js-runtimes", f"deno:{deno_path}"]

    return cmd


def _base_command(request: DownloadRequest) -> list[str]:
    if not YTDLP_EXE_PATH.exists():
        raise DownloadError("Не найден yt-dlp.exe рядом с приложением.")

    request.download_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(YTDLP_EXE_PATH),
        "--encoding", "utf-8",
        "--newline", "--progress",
        "--no-playlist",
        "--no-restrict-filenames",
        "--no-windows-filenames",
        "--replace-in-metadata", "title", _TITLE_QUOTES, "''",
        "--replace-in-metadata", "title", _TITLE_UNSAFE, "",
        "--replace-in-metadata", "title", r"[ .]+$", "",
        "--replace-in-metadata", "title", r"^$", "Без названия",
        "--replace-in-metadata", "title",
        r"(?i)^(CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])(?=\.|$)", r"_\1",
        "--paths",
        str(request.download_dir),
        "--output",
        "%(title)s.%(ext)s",
    ]

    return _add_common_options(cmd, request.cookies_file)


def _parse_ytdlp_download_percent(line: str) -> int | None:
    match = re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%", line)
    if not match:
        return None
    try:
        return int(float(match.group(1)))
    except ValueError:
        return None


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
        encoding="utf-8", errors="replace",
        bufsize=1,
        creationflags=_creation_flags(),
    )

    output_lines: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        clean = line.rstrip("\r\n")
        output_lines.append(clean)
        if clean:
            percent = _parse_ytdlp_download_percent(clean)
            if percent is not None:
                _emit_percent(progress, percent, "Скачивание")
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

        if request.mode == "video" and request.convert_video_to_mp4:
            cmd += ["--no-simulate", "--print", "after_move:__CLIPSAVE_FILE__%(filepath)s"]

        if request.mode == "audio":
            cmd += ["--extract-audio", "--audio-format", "mp3", "--audio-quality", "0"]

        cmd.append(request.url)
        code, output = _run_command(cmd, progress)
        last_output = output
        if code == 0:
            if request.mode == "video" and request.convert_video_to_mp4:
                downloaded_file = _extract_downloaded_file_path(output)
                if downloaded_file:
                    _convert_video_to_mp4(downloaded_file, progress)
                else:
                    progress("Не удалось определить итоговый видеофайл для перекодирования в MP4.")
            progress("Готово.")
            return

        progress(f"Попытка не удалась: {attempt.label}")

    raise FormatsExhausted(_short_error(last_output) or "Все попытки скачивания завершились ошибкой.")



def _ffmpeg_exe_path() -> Path | None:
    if FFMPEG_EXE_PATH.exists():
        return FFMPEG_EXE_PATH

    ffmpeg_location = find_ffmpeg_location()
    if ffmpeg_location:
        candidate = Path(ffmpeg_location) / "ffmpeg.exe"
        if candidate.exists():
            return candidate

    found = shutil.which("ffmpeg")
    if found:
        return Path(found)

    return None


def _ffprobe_exe_path() -> Path | None:
    if FFPROBE_EXE_PATH.exists():
        return FFPROBE_EXE_PATH

    ffmpeg_location = find_ffmpeg_location()
    if ffmpeg_location:
        candidate = Path(ffmpeg_location) / "ffprobe.exe"
        if candidate.exists():
            return candidate

    found = shutil.which("ffprobe")
    if found:
        return Path(found)

    return None


def _extract_quoted_path(line: str) -> str | None:
    quoted = re.findall(r'"(.+?)"', line)
    if quoted:
        return quoted[-1]
    return None


def _extract_downloaded_file_path(output: str) -> Path | None:
    final_path: Path | None = None

    for line in output.splitlines():
        if line.startswith("__CLIPSAVE_FILE__"):
            final_path = Path(line.removeprefix("__CLIPSAVE_FILE__"))
            continue
        if "Merging formats into" in line:
            quoted = _extract_quoted_path(line)
            if quoted:
                final_path = Path(quoted)
                continue

        match = re.search(r"\[download\]\s+Destination:\s+(.+)$", line)
        if match:
            raw_path = match.group(1).strip().strip('"')
            if raw_path:
                final_path = Path(raw_path)

    if final_path and final_path.exists():
        return final_path
    return None


def _probe_codecs(path: Path) -> tuple[str | None, str | None]:
    ffprobe = _ffprobe_exe_path()
    if not ffprobe:
        return None, None

    completed = subprocess.run(
        [
            str(ffprobe),
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name",
            "-of",
            "json",
            str(path),
        ],
        cwd=str(APP_DIR),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_creation_flags(),
    )
    if completed.returncode != 0:
        return None, None

    try:
        data = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return None, None

    video_codec: str | None = None
    audio_codec: str | None = None
    for stream in data.get("streams") or []:
        if not isinstance(stream, dict):
            continue
        codec_type = stream.get("codec_type")
        codec_name = stream.get("codec_name")
        if codec_type == "video" and not video_codec:
            video_codec = str(codec_name or "").lower() or None
        elif codec_type == "audio" and not audio_codec:
            audio_codec = str(codec_name or "").lower() or None

    return video_codec, audio_codec

def _probe_duration_seconds(path: Path) -> float | None:
    ffprobe = _ffprobe_exe_path()
    if not ffprobe:
        return None

    completed = subprocess.run(
        [
            str(ffprobe),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        cwd=str(APP_DIR),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_creation_flags(),
    )
    if completed.returncode != 0:
        return None

    try:
        duration = float(completed.stdout.strip())
    except ValueError:
        return None

    return duration if duration > 0 else None


def _is_compatible_mp4(path: Path) -> bool:
    if path.suffix.lower() != ".mp4":
        return False

    video_codec, audio_codec = _probe_codecs(path)
    if not video_codec:
        return False

    video_ok = video_codec in {"h264", "avc1"}
    audio_ok = audio_codec in {None, "aac"}
    return video_ok and audio_ok


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path

    for index in range(1, 1000):
        candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        if not candidate.exists():
            return candidate

    raise DownloadError(f"Не удалось подобрать свободное имя файла для {path.name}")




def _run_ffmpeg_convert_command(
    cmd: list[str],
    duration_seconds: float | None,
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
    last_percent = -1
    assert process.stdout is not None
    for line in process.stdout:
        clean = line.rstrip("\r\n")
        output_lines.append(clean)
        if not clean:
            continue

        if clean.startswith("out_time_ms=") and duration_seconds:
            raw_value = clean.split("=", 1)[1].strip()
            try:
                out_time = int(raw_value) / 1_000_000
            except ValueError:
                continue
            percent = int((out_time / duration_seconds) * 100)
            percent = max(0, min(100, percent))
            if percent != last_percent:
                last_percent = percent
                _emit_percent(progress, percent, "Перекодирование MP4")
            continue

        if clean.startswith(("frame=", "fps=", "stream_", "bitrate=", "total_size=", "out_time=", "dup_frames=", "drop_frames=", "speed=", "progress=")):
            continue

        progress(clean)

    return process.wait(), "\n".join(output_lines)


def _convert_video_to_mp4(source: Path, progress: Callable[[str], None]) -> Path:
    ffmpeg = _ffmpeg_exe_path()
    if not ffmpeg:
        raise DownloadError("Включено перекодирование в MP4, но ffmpeg.exe не найден.")

    if _is_compatible_mp4(source):
        progress("Итоговый файл уже MP4 H.264/AAC. Перекодирование не требуется.")
        return source

    if source.suffix.lower() == ".mp4":
        target = _unique_path(source.with_name(f"{source.stem}_converted.mp4"))
    else:
        target = _unique_path(source.with_suffix(".mp4"))

    progress("Перекодирую итоговое видео в MP4 формат...")
    _emit_percent(progress, 0, "Перекодирование MP4")
    duration_seconds = _probe_duration_seconds(source)
    cmd = [
        str(ffmpeg),
        "-y",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        "-progress",
        "pipe:1",
        "-nostats",
        str(target),
    ]
    code, output = _run_ffmpeg_convert_command(cmd, duration_seconds, progress)
    if code != 0:
        try:
            if target.exists():
                target.unlink()
        except Exception:
            pass
        raise DownloadError(_short_error(output) or "Не удалось перекодировать видео в MP4.")

    if not target.exists():
        raise DownloadError("FFmpeg завершился без ошибки, но итоговый MP4-файл не найден.")

    _emit_percent(progress, 100, "Перекодирование MP4")

    try:
        source.unlink()
        progress(f"Исходный файл удалён после успешного перекодирования: {source.name}")
    except Exception:
        progress(f"Не удалось удалить исходный файл после перекодирования: {source.name}")

    progress(f"MP4-файл готов: {target}")
    return target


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
    if request.mode not in {"video", "audio", "thumbnail", "subtitles"}:
        raise DownloadError(f"Неизвестный режим: {request.mode}")

    if request.mode == "subtitles":
        base = _base_command(request) + [
            "--skip-download", "--write-subs", "--write-auto-subs", "--sub-format", "srt/vtt/best",
        ]
        for language in ("ru", "ru-orig"):
            cmd = base + ["--sub-langs", language, request.url]
            code, output = _run_command(cmd, progress)
            if code:
                raise DownloadError(_short_error(output))
            if "no subtitles" not in output.lower():
                progress("Русские субтитры скачаны.")
                return
        raise DownloadError("Русские субтитры недоступны.")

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


def title_command(url: str, cookies_file: str) -> list[str]:
    cmd = [str(YTDLP_EXE_PATH), "--no-playlist", "--encoding", "utf-8",
           "--skip-download", "--ignore-no-formats-error", "--print", "%(title)s"]
    return _add_common_options(cmd, cookies_file) + [url]
