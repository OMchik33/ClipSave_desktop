$ErrorActionPreference = "Stop"

Write-Host "=== ClipSave_desktop: build EXE ===" -ForegroundColor Cyan

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment .venv..." -ForegroundColor Yellow
    py -3 -m venv .venv
}

Write-Host "Upgrading pip..." -ForegroundColor Yellow
.\.venv\Scripts\python.exe -m pip install --upgrade pip

Write-Host "Installing dependencies..." -ForegroundColor Yellow
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host "Building ClipSave_desktop.exe..." -ForegroundColor Yellow
.\.venv\Scripts\python.exe -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name ClipSave_desktop `
    main.py

Write-Host ""
Write-Host "Done." -ForegroundColor Green
Write-Host "EXE path: dist\ClipSave_desktop.exe" -ForegroundColor Green
Write-Host "On first launch, settings.json and download_rules.json will be created near the EXE." -ForegroundColor Green
Write-Host "If yt-dlp.exe is missing, the app will offer to download it automatically." -ForegroundColor Green
