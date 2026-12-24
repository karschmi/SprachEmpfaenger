# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the standalone build: pyinstaller SE.spec

Onedir rather than onefile on purpose. The bundle is a few hundred MB of CTranslate2 and
onnxruntime binaries, and a onefile build re-extracts all of it into a temp directory on
every launch - seconds of delay before the tray icon even appears, every single time.
Onedir starts in about as long as `python -m se.main` does.
"""

from PyInstaller.utils.hooks import collect_all, copy_metadata

datas = []
binaries = []
# pystray and PIL pick their backend through importlib at runtime, so the analysis never
# sees these imports.
hiddenimports = ["pystray._win32", "PIL._tkinter_finder"]

# Packages that ship native libraries or data files alongside their Python code:
# CTranslate2's inference DLLs, onnxruntime's capi, PyAV's FFmpeg libs, PortAudio,
# faster-whisper's bundled Silero VAD models, and huggingface_hub, which the settings
# window uses directly to download, measure and delete models.
for package in (
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "av",
    "tokenizers",
    "sounddevice",
    "huggingface_hub",
    "hf_xet",
):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hiddenimports

# hf_xet is the fast download backend. huggingface_hub detects it with
# importlib.metadata.version("hf_xet"), which reads the .dist-info directory rather than
# importing the module - and PyInstaller does not bundle dist-info unless asked. Without
# this the bundle ships hf_xet's 9 MB .pyd and then logs "hf_xet is not installed" and
# falls back to plain HTTP, so the user waits longer for a file we already paid to carry.
datas += copy_metadata("hf_xet")

# The window icon Tk puts in the taskbar, which is a separate thing from the .exe icon
# below: without it the settings window shows Tk's default feather.
datas += [("assets/se.ico", "assets")]
datas += [("VERSION", ".")]

# This is the CPU-only build (see config.PREFER_GPU). The CUDA runtime from the pip
# packages nvidia-cublas-cu12 / nvidia-cudnn-cu12 is deliberately *not* bundled: it adds
# roughly 700 MB to the installer for an acceleration that only an NVIDIA machine can
# use. For a GPU build, install those two packages and copy their DLLs into the bundle
# root here - PyInstaller does not trace them, as they are plain DLL folders:
#
#     import glob, os, site
#     for site_dir in site.getsitepackages():
#         for bin_dir in glob.glob(os.path.join(site_dir, "nvidia", "*", "bin")):
#             binaries += [(dll, ".") for dll in glob.glob(os.path.join(bin_dir, "*.dll"))]

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # nvidia: see above. torch/transformers: huggingface_hub mentions them in optional
    # code paths we never take, and collect_all would otherwise drag in gigabytes.
    excludes=[
        "pytest", "IPython", "matplotlib",
        "nvidia", "torch", "transformers", "datasets", "tensorflow", "jax",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SE",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # tray app; prints go to se.log next to the .exe
    disable_windowed_traceback=False,
    icon="assets/se.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="SE",
)
