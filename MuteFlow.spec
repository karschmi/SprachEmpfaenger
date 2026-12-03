# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the standalone build: pyinstaller MuteFlow.spec

Onedir rather than onefile on purpose. The bundle is a few hundred MB of CTranslate2 and
onnxruntime binaries, and a onefile build re-extracts all of it into a temp directory on
every launch - seconds of delay before the tray icon even appears, every single time.
Onedir starts in about as long as `python -m mute_flow.main` does.
"""

from PyInstaller.utils.hooks import collect_all

datas = []
binaries = []
# pystray and PIL pick their backend through importlib at runtime, so the analysis never
# sees these imports.
hiddenimports = ["pystray._win32", "PIL._tkinter_finder"]

# Packages that ship native libraries or data files alongside their Python code:
# CTranslate2's inference DLLs, onnxruntime's capi, PyAV's FFmpeg libs, PortAudio, and
# faster-whisper's bundled Silero VAD models. collect_all grabs all three kinds at once.
for package in (
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "av",
    "tokenizers",
    "sounddevice",
):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hiddenimports

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "IPython", "matplotlib"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MuteFlow",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # tray app; prints go to mute_flow.log next to the .exe
    disable_windowed_traceback=False,
    icon="assets/mute_flow.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="MuteFlow",
)
