"""Microphone capture to an in-memory buffer."""

import contextlib
import ctypes
import os
import threading

import av
import numpy as np
import sounddevice as sd
from av.audio.resampler import AudioResampler

TARGET_RATE = 16000  # faster-whisper expects 16 kHz mono
SAMPLE_RATE = TARGET_RATE  # kept for the standalone scripts below

# WASAPI gives the lowest latency, but MME/DirectSound resample for us, so they are
# useful fallbacks when WASAPI refuses a device's format. WDM-KS is last: it opens the
# hardware exclusively and fails whenever anything else holds the mic.
_HOSTAPI_PREFERENCE = ("wasapi", "directsound", "mme", "wdm-ks")

_WARMUP_TIMEOUT = 2.0


@contextlib.contextmanager
def _com_guard():
    """Initializes COM on the calling thread for the duration of the block.

    WASAPI needs an initialized COM apartment on every thread that starts or stops
    a stream. PortAudio initializes COM only on the thread that called Pa_Initialize
    (the main thread), so opening a stream from one of the app's worker threads fails
    with "Unanticipated host error [PaErrorCode -9999] ... WdmSyncIoctl GLE = 0x490".
    No-op off Windows.
    """
    if os.name != "nt":
        yield
        return
    hr = ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    try:
        yield
    finally:
        if hr == 0:  # S_OK: this call initialized COM, so it also uninitializes it
            ctypes.windll.ole32.CoUninitialize()


def refresh_devices() -> None:
    """Re-enumerates audio devices.

    PortAudio snapshots the device list when it initialises, so a Bluetooth headset that
    connected (or reconnected - which shuffles the indices) after startup is either
    invisible or sitting behind a stale index. Restarting PortAudio is the only way to
    see the current list. Only safe while no stream is open.
    """
    try:
        sd._terminate()
        sd._initialize()
    except Exception as e:
        print(f"[warn] could not refresh the audio device list: {e}")


def device_label(device: int | None) -> str:
    if device is None:
        return "system default input"
    try:
        info = sd.query_devices(device, "input")
        api = sd.query_hostapis(info["hostapi"])["name"]
        # WDM-KS names are raw resource strings and contain newlines.
        name = " ".join(str(info["name"]).split())
        return f"{name} [{api}]"
    except Exception:
        return f"device {device}"


def device_name(device: int | None) -> str:
    """Device name without the host API suffix, for menus."""
    if device is None:
        return "system default input"
    try:
        return " ".join(str(sd.query_devices(device, "input")["name"]).split())
    except Exception:
        return f"device {device}"


def list_input_device_names() -> list[str]:
    """Distinct input device names, one per physical mic, for the tray menu.

    WASAPI endpoints are used when available: they list each real mic exactly once with a
    readable name, whereas the other host APIs repeat every device, add their own
    "default input" aliases, and keep phantom entries for Bluetooth headsets that are
    paired but not connected. Picking a name still searches every host API, so nothing is
    lost by narrowing the menu.
    """
    devices = sd.query_devices()
    hostapis = sd.query_hostapis()
    preferred = [
        i for i, h in enumerate(hostapis) if "wasapi" in h["name"].lower()
    ]

    names: list[str] = []
    for i, d in enumerate(devices):
        if d["max_input_channels"] <= 0:
            continue
        if preferred and d["hostapi"] not in preferred:
            continue
        name = " ".join(str(d["name"]).split())
        if name not in names:
            names.append(name)
    return names


def _matching_devices(name_substring: str) -> list[int]:
    """Input devices whose name contains name_substring (case-insensitive), best host
    API first.

    One Bluetooth headset shows up once per host API, and which of those endpoints will
    actually open depends on the profile Windows currently has the headset in - so the
    caller gets all of them to try in order rather than a single guess.
    """
    hostapis = sd.query_hostapis()
    needle = name_substring.lower()
    matches = [
        (i, d) for i, d in enumerate(sd.query_devices())
        if d["max_input_channels"] > 0 and needle in d["name"].lower()
    ]

    def rank(match: tuple[int, dict]) -> int:
        api = hostapis[match[1]["hostapi"]]["name"].lower()
        for position, preferred in enumerate(_HOSTAPI_PREFERENCE):
            if preferred in api:
                return position
        return len(_HOSTAPI_PREFERENCE)

    return [i for i, _ in sorted(matches, key=rank)]


def find_input_devices(preferences: str | None | list[str | None]) -> list[int | None]:
    """Expands a mic preference list into the device indices to try, in order.

    Each preference is a name substring or None (the system default). The result always
    ends with None, so a hotkey press still records something if every named mic is gone.
    """
    if not isinstance(preferences, list):
        preferences = [preferences]

    candidates: list[int | None] = []
    unmatched: list[str] = []
    for preference in preferences:
        if preference is None:
            candidates.append(None)
            continue
        matches = _matching_devices(preference)
        if not matches:
            unmatched.append(preference)
        candidates.extend(matches)

    # Only complain when nothing at all matched. The default preference list carries
    # several spellings of the same built-in array ("Microphone Array", "Mikrofonarray")
    # so that one of them hits on any Windows language - warning about the ones that
    # miss would put a scary line in the log on every single start.
    if unmatched and not any(c is not None for c in candidates):
        print(f"[warn] no input device matching {', '.join(repr(u) for u in unmatched)}")

    if None not in candidates:
        candidates.append(None)
    return list(dict.fromkeys(candidates))


def find_input_device(preferences: str | None | list[str | None]) -> int | None:
    """Single best match, or None for the system default."""
    return find_input_devices(preferences)[0]


def _dedup(values: list[int]) -> list[int]:
    return list(dict.fromkeys(values))


def _negotiate_format(device: int | None) -> tuple[int, int]:
    """Finds a (samplerate, channels) pair the device will actually accept.

    A WASAPI endpoint only opens in its own native mix format: asking the 48 kHz mic
    array for 16 kHz raises 'Invalid sample rate', asking it for its advertised 4
    channels raises 'Invalid number of channels', and a Bluetooth headset's native rate
    changes with the profile Windows picked (16 kHz for Hands-Free, higher for LE Audio).
    So take whatever the device offers and resample afterwards.
    """
    info = sd.query_devices(device, "input")
    max_channels = int(info["max_input_channels"])
    rates = _dedup([int(info["default_samplerate"]), TARGET_RATE, 48000, 44100, 32000, 24000, 8000])
    channel_counts = _dedup([c for c in (max_channels, 2, 1) if 0 < c <= max_channels])

    for rate in rates:
        for channels in channel_counts:
            try:
                sd.check_input_settings(
                    device=device, samplerate=rate, channels=channels, dtype="float32"
                )
            except Exception:
                continue
            return rate, channels

    raise RuntimeError(f"no usable input format on {device_label(device)}")


def resample(audio: np.ndarray, from_rate: int, to_rate: int = TARGET_RATE) -> np.ndarray:
    """Resamples mono float32 audio (via PyAV, which faster-whisper already pulls in)."""
    audio = np.ascontiguousarray(audio, dtype=np.float32)
    if from_rate == to_rate or audio.size == 0:
        return audio

    frame = av.AudioFrame.from_ndarray(audio.reshape(1, -1), format="flt", layout="mono")
    frame.sample_rate = from_rate
    resampler = AudioResampler(format="flt", layout="mono", rate=to_rate)
    chunks = [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
    chunks += [f.to_ndarray().reshape(-1) for f in resampler.resample(None)]
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


class Recorder:
    """Accumulates mic input into a buffer between start() and stop().

    Records every input channel the device will give us (mic arrays have several, and the
    real voice signal isn't reliably on channel 0), then stop() picks whichever channel
    had the strongest signal and resamples it to TARGET_RATE.
    """

    def __init__(self, device: int | None = None):
        self.device = device
        self.capture_rate = TARGET_RATE
        self._chunks: list[np.ndarray] = []
        self._stream: sd.InputStream | None = None
        self._first_audio = threading.Event()

    def start(self, warmup_timeout: float = _WARMUP_TIMEOUT) -> None:
        """Opens the stream and waits until audio is genuinely flowing.

        The format is negotiated fresh on every call, since a Bluetooth device changes
        rate and channel count when its profile switches. The warm-up wait matters for
        Bluetooth too: the headset's voice link is only established once something opens
        the mic, and anything said before that lands in the gap.
        """
        self._chunks = []
        self._first_audio.clear()
        with _com_guard():
            self.capture_rate, channels = _negotiate_format(self.device)
            self._stream = sd.InputStream(
                samplerate=self.capture_rate,
                channels=channels,
                dtype="float32",
                device=self.device,
                callback=self._on_audio,
            )
            self._stream.start()
        if not self._first_audio.wait(warmup_timeout):
            print(f"[warn] no audio yet from {device_label(self.device)}; recording anyway.")

    def stop(self) -> np.ndarray:
        if self._stream is not None:
            with _com_guard():
                self._stream.stop()
                self._stream.close()
            self._stream = None
        chunks, self._chunks = self._chunks, []
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        multi_channel = np.concatenate(chunks)
        best_channel = int(np.argmax(np.max(np.abs(multi_channel), axis=0)))
        return resample(multi_channel[:, best_channel], self.capture_rate)

    def _on_audio(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        if status:
            print(f"audio status: {status}")
        self._chunks.append(indata.copy())
        self._first_audio.set()


def select_input_device(preferences: str | None | list[str | None]) -> int | None:
    """Chooses the one device recordings will use: the first candidate that opens.

    Called in advance (startup, mic change, rescan) so a hotkey press never has to probe
    several devices. Raises if no candidate opens.
    """
    refresh_devices()
    failures = []
    for device in find_input_devices(preferences):
        recorder = Recorder(device)
        try:
            recorder.start()
        except Exception as e:
            failures.append(f"  {device_label(device)}: {e}")
            continue
        recorder.stop()
        return device
    raise RuntimeError("could not open any input device:\n" + "\n".join(failures))


def open_best_device(name_substring: str | None) -> "Recorder":
    """Returns a started Recorder on the first candidate device that opens."""
    refresh_devices()
    failures = []
    for device in find_input_devices(name_substring):
        recorder = Recorder(device)
        try:
            recorder.start()
        except Exception as e:
            failures.append(f"  {device_label(device)}: {e}")
            continue
        return recorder

    raise RuntimeError("could not open any input device:\n" + "\n".join(failures))


if __name__ == "__main__":
    import wave
    import time

    from se import config

    recorder = open_best_device(config.MIC_DEVICE_NAMES)
    print(f"Recording 5 seconds from {device_label(recorder.device)} "
          f"@ {recorder.capture_rate} Hz... speak now.")
    time.sleep(5)
    audio = recorder.stop()
    print(f"Captured {len(audio)} samples ({len(audio) / TARGET_RATE:.2f}s), "
          f"peak {float(np.max(np.abs(audio))) if audio.size else 0:.4f}")

    pcm16 = (audio * 32767).astype(np.int16)
    with wave.open("test_recording.wav", "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(TARGET_RATE)
        f.writeframes(pcm16.tobytes())
    print("Saved to test_recording.wav")
