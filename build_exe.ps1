$ErrorActionPreference = "Stop"

Write-Host "=== ClipSave_desktop: сборка EXE ===" -ForegroundColor Cyan

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "Создаю виртуальное окружение .venv..." -ForegroundColor Yellow
    py -3 -m venv .venv
}

Write-Host "Обновляю pip..." -ForegroundColor Yellow
.\.venv\Scripts\python.exe -m pip install --upgrade pip

Write-Host "Устанавливаю зависимости..." -ForegroundColor Yellow
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host "Собираю ClipSave_desktop.exe..." -ForegroundColor Yellow
.\.venv\Scripts\python.exe -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name ClipSave_desktop `
    main.py

Write-Host "" 
Write-Host "Готово." -ForegroundColor Green
Write-Host "EXE лежит здесь: dist\ClipSave_desktop.exe" -ForegroundColor Green
Write-Host "Рядом с EXE при первом запуске будут созданы settings.json и download_rules.json." -ForegroundColor Green
Write-Host "yt-dlp.exe приложение скачает само, если его нет." -ForegroundColor Green
