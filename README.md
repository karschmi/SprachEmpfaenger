# MuteFlow

Push-to-talk dictation for Windows: hold the hotkey, speak, and the transcript is typed
into whatever window has focus. Speech-to-text runs locally via faster-whisper, so
nothing leaves the machine.

Press `ctrl+<` to start and stop recording. The tray icon shows the state (grey idle,
blue selecting or loading, orange starting, red recording, yellow transcribing, purple
error); left-click it for settings, right-click to quit.

Transcription runs on the GPU (CUDA, `float16`) when an NVIDIA card is available, and
falls back to the CPU (`int8`) with a warning in the log if CUDA can't be loaded.

## Microphone

The app picks one microphone when it starts, when you change the mic in settings, and
when you rescan. Each hotkey press opens only that microphone. If it can't be opened, the
tray shows an error with the reason and nothing is recorded. There is no fallback to
another device, so check the log if a press fails.

Candidates come from `MIC_DEVICE_NAMES` in `mute_flow\config.py`, in order. A mic chosen
in the settings window overrides that order and is saved in `settings.json`. The
settings window only lists WASAPI devices.

Bluetooth headsets are unreliable as recording mics: the device can disappear when
Windows switches the headset to hands-free mode, and the press then fails. Choosing the
built-in Microphone Array avoids this, at the cost of mic quality.

## Running it

Three ways in, all equivalent:

- **`dist\MuteFlow\MuteFlow.exe`** - the standalone build. No Python needed; right-click
  it and "Send to > Desktop" or pin it to the Start menu.
- **`MuteFlow.bat`** - runs the source checkout through the venv, no console window.
- **`.venv\Scripts\python -m mute_flow.main`** - a terminal, for when you want to watch
  the log as it happens.

The first two have no console, so their output goes to `mute_flow.log` next to the
executable.

## Building the .exe

```
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python -m PyInstaller --noconfirm --clean MuteFlow.spec
```

The result is `dist\MuteFlow\MuteFlow.exe`, inside `dist\MuteFlow\`, a self-contained folder of a few hundred MB - the whole
thing has to move together, `MuteFlow.exe` alone will not run. `settings.json` and the
log live next to the .exe, so the build keeps its own settings separate from the
checkout's.

`MuteFlow.spec` also copies the CUDA runtime DLLs from the `nvidia-cublas-cu12` and
`nvidia-cudnn-cu12` packages (listed in `requirements.txt`) into the build. Without them
the .exe silently runs on the CPU. Check the log for `Loading faster-whisper model
'small' (cuda/float16)`.

Rebuilding fails with "Access is denied" if `MuteFlow.exe` is still running from `dist\`.
Quit it from the tray first.

The Whisper weights are *not* bundled; they are downloaded once into the shared
Hugging Face cache (`%USERPROFILE%\.cache\huggingface`) and reused by both the build and
the checkout. First run on a fresh machine therefore needs a network connection.
