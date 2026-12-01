# -*- mode: python ; coding: utf-8 -*-
import os
import sys

# Resolve system dependencies from Windows and this Python installation only.
# Other applications can expose an incompatible icuuc.dll on PATH.
windows_dir = os.environ.get('SystemRoot', r'C:\Windows')
os.environ['PATH'] = os.pathsep.join([
    os.path.join(windows_dir, 'System32'),
    windows_dir,
    sys.base_prefix,
    os.path.join(sys.base_prefix, 'Scripts'),
])


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ClipSave_desktop',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
