$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    py -3 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Failed to create build environment" }
}
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Failed to install dependencies" }
.\.venv\Scripts\python.exe -c "from PySide6 import QtCore, QtGui, QtWidgets; print(QtCore.qVersion())"
if ($LASTEXITCODE -ne 0) { throw "Qt import check failed" }
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean ClipSave_desktop.spec
if ($LASTEXITCODE -ne 0) { throw "EXE build failed" }
$previousPlatform = $env:QT_QPA_PLATFORM
$env:QT_QPA_PLATFORM = "windows"
try {
    $test = Start-Process -FilePath (Join-Path $PSScriptRoot 'dist\ClipSave_desktop.exe') -ArgumentList '--self-test' -WindowStyle Hidden -PassThru
    if (-not $test.WaitForExit(30000)) { $test.Kill(); throw "EXE startup test timed out" }
    if ($test.ExitCode -ne 0) { throw "EXE startup test failed" }
} finally {
    $env:QT_QPA_PLATFORM = $previousPlatform
}
Write-Host "Build and startup test passed: dist\ClipSave_desktop.exe"
