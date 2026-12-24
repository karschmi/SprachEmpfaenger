"""Entry point: wires hotkey -> record -> transcribe -> (inject) together.

Thread layout, which the GUI dictates: Tk owns the main thread, pystray and the keyboard
hook each run their own, and every record/transcribe cycle gets a short-lived worker.
"""

import os
import threading

from se import config, hotkeys, models, settings, version
from se.audio import (
    Recorder,
    device_label,
    device_name,
    find_input_devices,
    list_input_device_names,
    refresh_devices,
    select_input_device,
)
from se.gui import SettingsWindow
from se.inject import inject
from se.transcribe import is_ready, model_size, transcribe
from se.tray import TrayIcon

recorder = Recorder()


def _make_dpi_aware() -> None:
    """Physical pixels everywhere, so Tk lays the window out in real pixels.

    Without this, Windows DPI-virtualizes the process and scales the result up, which
    leaves the whole interface soft on a HiDPI screen. Must run before the Tk root is
    created.
    """
    if os.name != "nt":
        return
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor DPI aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # pre-Win8.1 fallback
        except Exception:
            pass


_make_dpi_aware()

_lock = threading.Lock()
_state = "loading"  # loading | selecting | idle | starting | recording | transcribing | error
_devices_lock = threading.Lock()

# The one mic recordings use, chosen in advance by _select_mic(). A press never probes.
_selected_device: int | None = None
_selected_label = ""
_selection_error = "no microphone selected yet"
_reselect_after_recording = False


def _mic_preferences() -> list[str | None]:
    """The mic chosen in the settings window wins; otherwise the configured order."""
    chosen = settings.get("mic")
    return [chosen] if chosen else config.MIC_DEVICE_NAMES


def _on_mic_change(name: str | None) -> None:
    settings.set_many(mic=name)
    print(f"[mic] {name or 'auto (config preference)'}")
    _reselect()


def _select_mic() -> None:
    """Picks the one mic recordings will use. Never called while a recording is running,
    because refreshing PortAudio would pull the stream out from under it."""
    global _selected_device, _selected_label, _selection_error
    with _lock:
        _set_state("selecting")
    with _devices_lock:
        try:
            device = select_input_device(_mic_preferences())
            _selected_device = device
            _selected_label = device_label(device)
            _selection_error = ""
            print(f"[mic] selected {_selected_label}")
        except Exception as e:
            _selected_device, _selected_label, _selection_error = None, "", str(e)
            print(f"[error] {e}")
    with _lock:
        if _selected_device is None:
            _set_state("error", "no usable mic")
        else:
            _set_state("idle", _selected_label)


def _reselect() -> None:
    """Starts a mic selection in the background, or defers it until the current recording
    cycle finishes."""
    global _reselect_after_recording
    with _lock:
        if _state in ("starting", "recording", "transcribing"):
            _reselect_after_recording = True
            return
    threading.Thread(target=_select_mic, daemon=True).start()


def _resolve(preferences: list[str | None] | None = None) -> list[int | None]:
    """Refreshes the device list and returns the indices to try, in order.

    Refreshing invalidates the selected device index, so the selection is redone in the
    background. Serialised because the GUI can ask for a rescan or a mic test while a
    worker is starting a recording, and refresh_devices() pulls PortAudio out from under
    any open stream.
    """
    with _devices_lock:
        refresh_devices()
        candidates = find_input_devices(preferences or _mic_preferences())
    _reselect()
    return candidates


def _is_busy() -> bool:
    return _state in ("starting", "recording", "transcribing")


def _auto_label() -> str:
    return device_name(_selected_device) if _selected_device is not None else "none"


def _set_state(state: str, detail: str = "") -> None:
    """Call with _lock held."""
    global _state
    _state = state
    tray.set_state(state, detail)


def on_toggle() -> None:
    """Runs on the keyboard listener thread, so it only flips state and hands the slow
    work to a worker - blocking here stalls every key event that comes after it, which
    makes the hotkey feel dead and replays queued presses once the block clears."""
    with _lock:
        if _state in ("idle", "error"):
            _set_state("starting")
            threading.Thread(target=_start_recording, daemon=True).start()
        elif _state == "recording":
            _set_state("transcribing")
            threading.Thread(target=_finish_recording, daemon=True).start()
        else:
            print(f"[busy] ignoring hotkey while {_state}")


def _start_recording() -> None:
    """Opens exactly the selected mic. No fallback: if it fails, the user gets an error."""
    if _selected_device is None:
        print(f"[error] {_selection_error}")
        with _lock:
            _set_state("error", "no usable mic")
        return

    # Device indices are only valid for the snapshot they came from. If anything refreshed
    # the device list since the selection, the index may now point at another device.
    if device_label(_selected_device) != _selected_label:
        print("[error] the mic list changed since selection; selecting again")
        with _lock:
            _set_state("error", "mic changed - rescanning")
        threading.Thread(target=_select_mic, daemon=True).start()
        return

    recorder.device = _selected_device
    try:
        recorder.start()
    except Exception as e:
        print(f"[error] could not open {_selected_label}: {e}")
        with _lock:
            _set_state("error", f"could not open mic: {e}")
        return
    print(f"[recording...] {_selected_label} @ {recorder.capture_rate} Hz")
    with _lock:
        _set_state("recording", _selected_label)


def _on_download_progress(done: int, total: int) -> None:
    """Called from the Hugging Face download threads: tray tooltip + progress card.

    The tray state is set on every callback rather than once at the start, because the
    percentage lives in the tooltip and that is the only feedback a user who never opens
    the settings window gets.
    """
    percent = done * 100 // total if total else 0
    with _lock:
        # Once the bytes are in, the remaining seconds are spent loading the model into
        # memory - saying "downloading 100 %" for those would be a small lie.
        if percent >= 100:
            _set_state("loading")
        else:
            _set_state("downloading", f"{percent} %")
    window.download_progress(done, total)


def _finish_recording() -> None:
    try:
        audio = recorder.stop()
        # First press after an install has no weights yet. Announce the download before
        # transcribe() blocks on it for minutes, or the app looks broken. Only when the
        # weights are genuinely missing: a model that is merely not loaded yet takes
        # seconds, and a progress card for that would just flash.
        size = model_size()
        if not is_ready() and not models.is_installed(size):
            window.download_started(size)
        text = transcribe(audio, on_progress=_on_download_progress)
        window.download_finished()
        print(f"[transcript] {text!r}")
        inject(text)
    except Exception as e:
        window.download_finished(f"Fehlgeschlagen: {e}", error=True)
        print(f"[error] transcription failed: {e}")
        with _lock:
            _set_state("error", str(e))
        return
    global _reselect_after_recording
    with _lock:
        if _reselect_after_recording:
            _reselect_after_recording = False
            threading.Thread(target=_select_mic, daemon=True).start()
        else:
            _set_state("idle")


def _list_mics() -> list[str]:
    # Under the same lock as selection: listing while PortAudio is being re-initialised
    # raises "PortAudio not initialized".
    with _devices_lock:
        return list_input_device_names()


window = SettingsWindow(
    list_mics=_list_mics,
    auto_label=_auto_label,
    on_mic_change=_on_mic_change,
    resolve=_resolve,
    is_busy=_is_busy,
)
tray = TrayIcon(on_quit=lambda: os._exit(0), on_open=window.request_show)


_mutex_handle = None  # keeps the single-instance mutex alive for the process lifetime


def _ensure_single_instance() -> None:
    """Exits silently if another SprachEmpfänger is already running.

    A named mutex, so double-clicking the .exe or SE.bat starts one instance only.
    Windows-only; elsewhere this is a no-op.
    """
    global _mutex_handle
    if os.name != "nt":
        return
    import ctypes

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "Global\\SESingleInstance")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        print("SE is already running; exiting.", flush=True)
        os._exit(0)
    _mutex_handle = handle


def main() -> None:
    _ensure_single_instance()
    tray.run_in_background()

    # The model is deliberately *not* loaded here. It is fetched and loaded on the first
    # hotkey press instead (see transcribe.ensure_model), so a fresh install starts in
    # seconds and the several-hundred-MB download happens where the UI can report it
    # rather than during a silent startup.
    _select_mic()
    hotkeys.register(on_toggle)
    print(f"Ready. Press {hotkeys.current()} to start/stop recording.")
    print(f"Model '{model_size()}' will load on the first press "
          f"({'on disk' if models.is_installed(model_size()) else 'needs downloading'}).")
    print("Left-click the tray icon for settings. Ctrl+C to quit.")
    print(f"Version {version.CURRENT or 'unknown'}.")

    try:
        window.run()  # Tk main loop; keeps the process alive
    except KeyboardInterrupt:
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
