# How the app is built

Python 3 on the Windows desktop: one process, no server, no database.

## The frameworks

| Job | Library | Why this one |
|---|---|---|
| Speech-to-text | **faster-whisper** (CTranslate2) | Whisper quality at CPU-usable speed, fully offline |
| Voice-activity filter | **onnxruntime** | Runs the Silero VAD behind `vad_filter` |
| Model download, disk usage, delete | **huggingface-hub** | The weights come from the Hub; same library measures and removes them |
| Microphone capture | **sounddevice** (PortAudio) | One chosen WASAPI endpoint, not just "the default device" |
| Resampling | **PyAV** (FFmpeg) | Whatever the mic delivers becomes 16 kHz mono |
| Global hotkey | **keyboard** | A hook that fires while another app has focus |
| Pasting | **pyperclip** + keyboard | Clipboard plus `Strg+V` reaches *every* control |
| Tray icon | **pystray** + **Pillow** | Drawn per state in code, so there are no image files to sync |
| Settings window | **tkinter / ttk** | Ships with Python; enough for six tabs |
| Freezing | **PyInstaller** (onedir) | One folder that needs no Python installed |
| Installer | **Inno Setup** | Per-user install, no UAC prompt, one `.exe` |

## The path a sentence takes

```
keyboard hook -> se/main.py -> se/audio.py -> se/transcribe.py -> se/inject.py
   hotkey          state        microphone      faster-whisper      clipboard + Strg+V
```

`se/main.py` holds the state machine - `loading → selecting → idle → recording →
transcribing`, plus `error` - which is what the tray colour and tooltip render.

## Threads

Tk owns the main thread; a widget touched from anywhere else crashes the process. The
tray and the keyboard hook each run their own and can only set an event that a poll on
the Tk thread picks up. Every record/transcribe cycle gets a short-lived worker. One lock
guards the state, another the device list - refreshing devices mid-recording would pull
the stream out from under it.

## The modules

| File | What it owns |
|---|---|
| `app.py` | Launcher for the windowed builds; redirects stdout to `se.log` |
| `se/main.py` | The wiring and the state machine |
| `se/audio.py` | Opening one WASAPI mic, capture, resample |
| `se/transcribe.py` | Model load and decode |
| `se/inject.py` | Paste, then restore the clipboard |
| `se/hotkeys.py` | Register, capture, validate, prettify the combination |
| `se/tray.py` | The drawn icon, one colour per state |
| `se/gui.py` | The settings window |
| `se/theme.py` | The 1-bit Finder look, on top of ttk's `clam` |
| `se/models.py` | The model catalogue: offer, download, measure, delete |
| `se/settings.py` / `se/config.py` | What the user changed / the committed defaults |
| `se/vocabulary.py` | Own words, passed to Whisper as `hotwords` |
| `se/paths.py` | Where files live, frozen vs. source |
| `se/version.py` / `se/update.py` | Reads `VERSION` / asks GitHub for the newest release |

Settings win over config; `config.py` is never written at runtime. Data lives in
`%LOCALAPPDATA%\SprachEmpfaenger` when installed and in the repo root from source - a
frozen app cannot write next to its `.exe`, so a checkout and an install never share
settings.

## The build

`SE.spec` is mostly there for what PyInstaller's analysis cannot see: backends picked
through `importlib` (`pystray._win32`, `PIL._tkinter_finder`), native libraries beside
Python code (CTranslate2, onnxruntime, FFmpeg, PortAudio, the bundled VAD), and packages
detected by `.dist-info` (`hf_xet`). Onedir, because onefile re-extracts a few hundred MB
on every launch.

CPU-only build (`config.PREFER_GPU = False`); a GPU variant needs the two `nvidia-*`
packages from `requirements.txt`, `PREFER_GPU = True` and the DLL copy in `SE.spec` -
~700 MB more installer. See [shipping.md](shipping.md) for build and release.
