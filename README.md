# ClipSave_desktop

Локальная GUI-версия ClipSave для Windows 11.

Это отдельное приложение, а не переделка серверной версии ClipSave.

## Что умеет

- скачивать видео через внешний `yt-dlp.exe`;
- скачивать MP3;
- скачивать обложку;
- использовать `cookies.txt`, который лежит рядом с EXE;
- хранить настройки в `settings.json` рядом с EXE;
- хранить правила выбора форматов в `download_rules.json` рядом с EXE;
- если `download_rules.json` отсутствует — создать его из внутреннего шаблона;
- если `yt-dlp.exe` отсутствует — предложить скачать его автоматически;
- если `yt-dlp.exe` уже есть — проверить новую версию и предложить обновить;
- если `ffmpeg.exe` отсутствует — предложить скачать его автоматически;
- если `deno.exe` отсутствует — предложить скачать его автоматически;
- передавать `deno.exe` в `yt-dlp` через `--js-runtimes` для YouTube.

## Важные файлы рядом с EXE

После сборки рядом с `ClipSave_desktop.exe` могут лежать:

```text
ClipSave_desktop.exe
yt-dlp.exe
cookies.txt
settings.json
download_rules.json
ffmpeg\bin\ffmpeg.exe
ffmpeg\bin\ffprobe.exe
deno\deno.exe
```

`yt-dlp.exe` приложение умеет скачать само.

`cookies.txt` нужно положить вручную, если сайт требует авторизацию или подтверждение возраста.

`ffmpeg.exe` можно положить вручную, но приложение также умеет скачать его автоматически. Файл будет сохранён в папку `ffmpeg\bin` рядом с EXE. Он нужен для склейки видео+аудио и для MP3.

`deno.exe` можно положить вручную, но приложение также умеет скачать его автоматически. Файл будет сохранён в папку `deno` рядом с EXE. Он нужен `yt-dlp` для корректной работы с YouTube JavaScript-задачами.

## Установка для разработки

Открой PowerShell в папке проекта и выполни:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Или просто:

```powershell
.\run_dev.ps1
```

## Сборка EXE

Открой PowerShell в папке проекта и выполни:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\build_exe.ps1
```

Готовый файл будет здесь:

```text
dist\ClipSave_desktop.exe
```

## Как редактировать правила форматов

Файл:

```text
download_rules.json
```

Если его нет, приложение создаст шаблон при запуске.

Пример блока:

```json
{
  "label": "H.264 + M4A, стабильный вариант",
  "format": "bv*[vcodec^=avc1]{vf}+ba[ext=m4a]/b[ext=mp4]{vf}"
}
```

`{vf}` — это место, куда приложение подставляет ограничение качества.

Например при выборе `1080p` будет подставлен фильтр примерно такого вида:

```text
[width<=2160][height<=2160]
```

## Что не перенесено из серверной ClipSave

В desktop-версии специально нет:

- FastAPI;
- Angie;
- systemd;
- пользователей;
- админки;
- инвайтов;
- сессий;
- серверной очистки файлов;
- токенов скачивания;
- веб-интерфейса.

Это локальное приложение для одного пользователя.
