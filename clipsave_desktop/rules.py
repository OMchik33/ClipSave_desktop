from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .app_paths import RULES_PATH, APP_DIR


DEFAULT_RULES: dict[str, Any] = {
    "version": 1,
    "description": "Внешние правила выбора форматов для ClipSave Desktop. Файл можно редактировать без пересборки EXE.",
    "placeholders": {
        "vf": "Фильтр ограничения качества. Например: [width<=2160][height<=2160]",
    },
    "youtube": {
        "video_attempts": [
            {
                "label": "Лучшее возможное качество",
                "format": "bv*{vf}+ba/b{vf}/bestvideo+bestaudio/best",
            },
            {
                "label": "H.264 + M4A, стабильный вариант",
                "format": "bv*[vcodec^=avc1]{vf}+ba[ext=m4a]/b[ext=mp4]{vf}",
            },
            {
                "label": "Готовый MP4",
                "format": "b[ext=mp4]{vf}/bv*+ba/b",
            },
            {
                "label": "Формат 18, аварийный fallback 360p",
                "format": "18",
            },
        ],
        "audio_attempts": [
            {
                "label": "Лучшее аудио",
                "format": "bestaudio/best",
            },
            {
                "label": "M4A",
                "format": "ba[ext=m4a]/ba/b",
            },
        ],
    },
    "default": {
        "video_attempts": [
            {
                "label": "Лучшее видео",
                "format": "bv*{vf}+ba/b{vf}/bestvideo+bestaudio/best",
            },
            {
                "label": "Готовый MP4",
                "format": "b[ext=mp4]{vf}/bv*+ba/b",
            },
            {
                "label": "Любой лучший формат",
                "format": "best",
            },
        ],
        "audio_attempts": [
            {
                "label": "Лучшее аудио",
                "format": "bestaudio/best",
            }
        ],
    },
}


@dataclass(frozen=True, slots=True)
class FormatAttempt:
    label: str
    format_selector: str


def ensure_rules_file() -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    if not RULES_PATH.exists():
        RULES_PATH.write_text(
            json.dumps(DEFAULT_RULES, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def load_rules() -> dict[str, Any]:
    ensure_rules_file()
    try:
        data = json.loads(RULES_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("download_rules.json должен содержать JSON-объект")
        return data
    except Exception as exc:
        broken = RULES_PATH.with_suffix(".broken.json")
        try:
            RULES_PATH.replace(broken)
        except Exception:
            pass
        ensure_rules_file()
        raise RuntimeError(
            f"Файл правил был повреждён и переименован в {broken.name}. Создан новый шаблон. Ошибка: {exc}"
        ) from exc


def limit_video_formats(selector: str, limit: int) -> str:
    selector = selector.replace("{vf}", "")
    if limit <= 0:
        return selector
    # Each alternative is a video stream, optionally paired with audio.
    # Keep both orientations and retain codec restrictions from the rules file.
    candidates = []
    for alternative in selector.split("/"):
        video, plus, audio = alternative.partition("+")
        for dimension in ("height", "width"):
            candidates.append(f"{video}[{dimension}<={limit}]{plus}{audio}")
    return "/".join(candidates)


def is_youtube_url(url: str) -> bool:
    low = url.lower()
    return "youtube.com" in low or "youtu.be" in low


def _section_for_url(rules: dict[str, Any], url: str) -> dict[str, Any]:
    if is_youtube_url(url):
        return rules.get("youtube") or rules.get("default") or {}
    return rules.get("default") or {}


def get_attempts(url: str, mode: str, max_height: int) -> list[FormatAttempt]:
    rules = load_rules()
    section = _section_for_url(rules, url)
    key = "audio_attempts" if mode == "audio" else "video_attempts"
    raw_attempts = section.get(key) or []

    attempts: list[FormatAttempt] = []
    seen: set[str] = set()
    for item in raw_attempts:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "Без названия").strip()
        fmt = str(item.get("format") or "").strip()
        if not fmt:
            continue
        if mode == "video":
            fmt = limit_video_formats(fmt, max_height)
        if fmt in seen:
            continue
        seen.add(fmt)
        attempts.append(FormatAttempt(label=label, format_selector=fmt))

    if attempts:
        return attempts

    fallback = "bestaudio/best" if mode == "audio" else "bv*+ba/b/best"
    return [FormatAttempt(label="Внутренний fallback", format_selector=limit_video_formats(fallback, max_height) if mode == "video" else fallback)]
