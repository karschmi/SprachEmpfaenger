# SprachEmpfänger

Short name **SE** - the Python package (`se/`) and the launchers. Paths and folders use
the ASCII spelling `SprachEmpfaenger`; the umlaut belongs in the interface, not in a path.

Push-to-talk dictation for Windows: hold the hotkey, speak, and the transcript is typed
into whatever window has focus. Speech-to-text runs locally via faster-whisper, so
nothing leaves the machine.

Press `ctrl+<` to start and stop recording. The tray icon shows the state (green ready,
red recording, yellow transcribing, gold downloading a model, grey starting, dark red
error); left-click it for settings, right-click to quit.

The interface is German; the code and log are English.

## Shipping it to someone else

`build.ps1` produces two files in `dist\`:

- `SprachEmpfaenger-v<version>.zip` - the app bundled with a copy of the signed Python
  interpreter it runs on, so the target machine needs no Python.
- `Installieren.cmd` - a small installer the recipient runs.

```powershell
.\build.ps1          # -SkipDeps to skip pip, -SkipZip to stop at dist\SprachEmpfaenger\
```

Upload **both** files to a GitHub release, tagged `v<version>` to match `VERSION`:

```powershell
gh release create v1.2.0 "dist\SprachEmpfaenger-v1.2.0.zip" "dist\Installieren.cmd" --title "SprachEmpfaenger v1.2.0"
```

The recipient downloads both into one folder and double-clicks `Installieren.cmd`. It asks
for a target folder (default `%LOCALAPPDATA%\Programs`), extracts there with `tar`, and
creates a Desktop and Start-menu shortcut. The app then starts from the shortcut.

### Why no .exe

Windows 11 Smart App Control blocks unsigned executables, so an unsigned `.exe` makes
every recipient click through a warning. This bundle ships no executable of its own: it
runs on `pythonw.exe`, which is signed by the Python Software Foundation and trusted out
of the box. `Installieren.cmd` is a script, not a PE, so it is not gated either, and `tar`
extraction leaves no Mark-of-the-Web on the files - unlike the Explorer unzip, which
scans every one of the ~5000 files and takes many minutes.

The target folder must be writable, so **not** `C:\Program Files` (protected without
admin). A normal folder on any drive with free space works.

## Models

Whisper weights are *not* bundled. The model chosen in the settings window is downloaded
on the first hotkey press into `models\` next to the app, with a progress card and the
percentage in the tray tooltip. That first press needs a network connection; afterwards
the app is fully offline.

The **Modell** tab lists a curated catalogue (`se/models.py`) with each model's download
size, what it is good for, and whether it is already on disk, plus the total space used
and a delete button. Switching models takes effect on the next press - no restart.
English-only models are hidden unless the dictation language is English, since they
transliterate German into nonsense rather than failing honestly.

`medium` is the default: the best accuracy that stays usable on a CPU.

## Language

The **Modell** tab picks the dictation language (Deutsch / Englisch), stored as `language`
in `settings.json`. `config.WHISPER_LANGUAGE` is only the fallback for when nothing is
stored. There is no auto-detect: Whisper can guess the language, but only by running a
pass over the audio before the real one, which it pays for on every utterance.

## CPU and GPU

The shipped build is **CPU-only** (`config.PREFER_GPU = False`), which keeps the bundle
small and works on any machine. For a GPU build on an NVIDIA box: install the two
`nvidia-*` packages commented at the bottom of `requirements.txt`, set `PREFER_GPU = True`,
and rebuild - `se/transcribe.py` finds the CUDA DLLs in `site-packages` at startup.

## Microphone

The app picks one microphone when it starts, when you change the mic in settings, and when
you rescan. Each hotkey press opens only that microphone. If it can't be opened, the tray
shows an error with the reason and nothing is recorded. There is no fallback to another
device, so check the log if a press fails.

Candidates come from `MIC_DEVICE_NAMES` in `se\config.py`, in order. A mic chosen in the
settings window overrides that order and is saved in `settings.json`. The settings window
only lists WASAPI devices.

Bluetooth headsets are unreliable as recording mics: the device can disappear when Windows
switches the headset to hands-free mode, and the press then fails. Choosing the built-in
Microphone Array avoids this, at the cost of mic quality.

## Where things are kept

The app is portable: it reads and writes everything next to itself - `settings.json`,
`se.log`, and the Whisper weights in `models\`, all inside the installed folder. A source
checkout uses the repo root the same way, so a checkout and an install never share
settings, and testing a build does not disturb your own configuration. The installed
folder must therefore sit somewhere writable, which is why the installer avoids
`C:\Program Files`.

## Running from source

- **`SE.bat`** - runs the source checkout through the venv, no console window; output goes
  to `se.log` in the repo root.
- **`.venv\Scripts\python -m se.main`** - a terminal, for when you want to watch the log as
  it happens.

## Building the bundle by hand

```
.venv\Scripts\python -m pip install -r requirements.txt
.\build.ps1
```

`build.ps1` copies the venv's base Python install, overlays the dependencies, adds `se\`,
`assets\`, `app.py` and `VERSION`, prunes build-only files, writes `SprachEmpfaenger.cmd`
(the in-bundle launcher), and packs `dist\SprachEmpfaenger\` into the zip. The whole folder
moves together; individual files are not independently runnable.
