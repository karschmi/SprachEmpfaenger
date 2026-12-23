# SprachEmpfänger

Short name **SE**, which is what the executable, the build files and the Python package
are called; the full name is what the user sees. Paths and folders use the ASCII
spelling `SprachEmpfaenger` - the umlaut belongs in the interface, not in a path.

The project was called MuteFlow, then briefly Fernschreibapparat. An install under
either name hands its settings and its downloaded weights over once, on first start.

Push-to-talk dictation for Windows: hold the hotkey, speak, and the transcript is typed
into whatever window has focus. Speech-to-text runs locally via faster-whisper, so
nothing leaves the machine.

Press `ctrl+<` to start and stop recording. The tray icon shows the state (green ready,
red recording, yellow transcribing, gold downloading a model, grey starting, dark red
error); left-click it for settings, right-click to quit.

The interface is German; the code, comments and log are English.

## Shipping it to someone else

`build.ps1` produces `installer\Output\SE-Setup.exe` - a ~70 MB installer that needs
no Python, no admin rights and no UAC prompt.

```powershell
winget install JRSoftware.InnoSetup   # once per build machine
.\build.ps1                           # -SkipDeps to skip pip, -SkipInstaller to stop at dist\
```

It installs per-user into `%LOCALAPPDATA%\Programs\SprachEmpfaenger`, offers a desktop shortcut
and an optional "start with Windows" entry (unticked), and registers an uninstaller that
asks whether to delete the downloaded models too.

The installer is **unsigned**, so on first run Windows SmartScreen shows *"Der Computer
wurde durch Windows geschützt"*. The way through is **Weitere Informationen → Trotzdem
ausführen**. Avoiding that needs a code-signing certificate.

## Models

Whisper weights are *not* bundled. The model chosen in the settings window is downloaded
on the first hotkey press into `%LOCALAPPDATA%\SprachEmpfaenger\models`, with a progress card and
the percentage in the tray tooltip. That first press therefore needs a network
connection; afterwards the app is fully offline.

The **Modell** tab lists a curated catalogue (`se/models.py`) with each model's
download size, what it is good for, and whether it is already on disk, plus the total
space used and a delete button. Switching models takes effect on the next press - no
restart. English-only models are hidden unless the dictation language is English, since
they transliterate German into nonsense rather than failing honestly.

`small` is the default: the best accuracy that stays usable on a CPU.

## Language

The **Modell** tab picks the dictation language (Deutsch / Englisch), stored as
`language` in `settings.json`. `config.WHISPER_LANGUAGE` is only the fallback for when
nothing is stored. There is no auto-detect: Whisper can guess the language, but only by
running a pass over the audio before the real one, which it pays for on every utterance.

## CPU and GPU

The shipped build is **CPU-only** (`config.PREFER_GPU = False`), which keeps the installer
small and works on any machine. For a GPU build on an NVIDIA box: install the two
`nvidia-*` packages commented at the bottom of `requirements.txt`, set `PREFER_GPU = True`,
and re-enable the CUDA DLL copy marked in `SE.spec`. Without those DLLs the .exe
silently runs on the CPU.

## Microphone

The app picks one microphone when it starts, when you change the mic in settings, and
when you rescan. Each hotkey press opens only that microphone. If it can't be opened, the
tray shows an error with the reason and nothing is recorded. There is no fallback to
another device, so check the log if a press fails.

Candidates come from `MIC_DEVICE_NAMES` in `se\config.py`, in order. A mic chosen
in the settings window overrides that order and is saved in `settings.json`. The
settings window only lists WASAPI devices.

Bluetooth headsets are unreliable as recording mics: the device can disappear when
Windows switches the headset to hands-free mode, and the press then fails. Choosing the
built-in Microphone Array avoids this, at the cost of mic quality.

## Where things are kept

| | Installed build | Source checkout |
|---|---|---|
| `settings.json`, `se.log` | `%LOCALAPPDATA%\SprachEmpfaenger` | repo root |
| Whisper weights | `%LOCALAPPDATA%\SprachEmpfaenger\models` | `models\` in the repo |

The frozen app cannot keep anything next to its .exe: an installed program directory is
not reliably writable. A checkout and an install therefore never share settings, which
also means testing a build does not disturb your own configuration. An older build's
`settings.json` sitting beside the .exe is migrated once on first start.

## Running from source

- **`SE.bat`** - runs the source checkout through the venv, no console window.
- **`.venv\Scripts\python -m se.main`** - a terminal, for when you want to watch
  the log as it happens.

The first has no console, so its output goes to `se.log` in the repo root.

## Vision Q&A

`ctrl+alt+<` screenshots a screen region and asks Mistral about it by voice, with typed
or spoken follow-ups. It is **off** in the shipped build (`config.VISION_ENABLED`): it
needs a personal API key and bills to whoever owns it. Set the flag to `True` and put
`mistral_api_key` in `settings.json` (or `MISTRAL_API_KEY` in the environment) to use it
in a checkout.

## Building the .exe by hand

```
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python -m PyInstaller --noconfirm --clean SE.spec
```

The result is `dist\SE\`, a self-contained folder of about 270 MB - the whole thing
has to move together, `SE.exe` alone will not run. Onedir rather than onefile on
purpose: a onefile build re-extracts all of it to a temp directory on every launch.

Rebuilding fails with "Access is denied" if `SE.exe` is still running. Quit it from
the tray first; `build.ps1` checks for this and says so before doing any work.
