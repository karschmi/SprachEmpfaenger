# MuteFlow

Push-to-talk dictation for Windows: hold the hotkey, speak, and the transcript is typed
into whatever window has focus. Speech-to-text runs locally via faster-whisper, so
nothing leaves the machine.

Press `ctrl+<` to start and stop recording. The tray icon shows the state (grey idle,
red recording, yellow transcribing); left-click it for settings, right-click to quit.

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
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python -m PyInstaller --noconfirm --clean MuteFlow.spec
```

The result is `dist\MuteFlow\`, a self-contained folder of a few hundred MB - the whole
thing has to move together, `MuteFlow.exe` alone will not run. `settings.json` and the
log live next to the .exe, so the build keeps its own settings separate from the
checkout's.

The Whisper weights are *not* bundled; they are downloaded once into the shared
Hugging Face cache (`%USERPROFILE%\.cache\huggingface`) and reused by both the build and
the checkout. First run on a fresh machine therefore needs a network connection.
