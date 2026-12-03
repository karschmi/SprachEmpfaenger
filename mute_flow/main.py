"""Entry point: wires hotkey -> record -> transcribe -> (inject) together.

Thread layout, which the GUI dictates: Tk owns the main thread, pystray and the keyboard
hook each run their own, and every record/transcribe cycle gets a short-lived worker.
"""

import os
import threading

import keyboard

from mute_flow import config, settings
from mute_flow.audio import (
    Recorder,
    device_label,
    device_name,
    find_input_devices,
    list_input_device_names,
    refresh_devices,
    select_input_device,
)
from mute_flow.gui import SettingsWindow
from mute_flow.inject import inject
from mute_flow.transcribe import load_model, transcribe
from mute_flow.tray import TrayIcon

recorder = Recorder()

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


def _finish_recording() -> None:
    try:
        audio = recorder.stop()
        print("[transcribing...]")
        text = transcribe(audio)
        print(f"[transcript] {text!r}")
        inject(text)
    except Exception as e:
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


def main() -> None:
    tray.run_in_background()
    load_model(config.WHISPER_MODEL_SIZE)

    _select_mic()
    keyboard.add_hotkey(config.TOGGLE_HOTKEY, on_toggle)
    print(f"Ready. Press {config.TOGGLE_HOTKEY} to start/stop recording.")
    print("Left-click the tray icon for settings. Ctrl+C to quit.")

    try:
        window.run()  # Tk main loop; keeps the process alive
    except KeyboardInterrupt:
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
