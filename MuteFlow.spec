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

# The CUDA runtime that faster-whisper needs for GPU transcription comes from the pip
# packages nvidia-cublas-cu12 and nvidia-cudnn-cu12. They are plain DLL folders, not
# packages PyInstaller traces, so copy their DLLs into the bundle root where the frozen
# app can load them. Without this the .exe silently falls back to CPU.
import glob
import os
import site

for site_dir in site.getsitepackages():
    if site_dir.endswith("site-packages"):
        for bin_dir in glob.glob(os.path.join(site_dir, "nvidia", "*", "bin")):
            for dll in glob.glob(os.path.join(bin_dir, "*.dll")):
                binaries.append((dll, "."))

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
