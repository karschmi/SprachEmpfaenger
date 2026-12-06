"""Local speech-to-text via faster-whisper."""

import glob
import os
import site
import sys


def _register_cuda_dlls() -> None:
    """Makes the pip-installed CUDA runtime (nvidia-cublas / nvidia-cudnn) findable on Windows.

    Must run before ctranslate2 is imported, or cublas64_12.dll is not found.
    """
    if not hasattr(os, "add_dll_directory"):
        return
    if getattr(sys, "frozen", False):
        # PyInstaller bundle: MuteFlow.spec copies the CUDA DLLs into the bundle root.
        os.add_dll_directory(sys._MEIPASS)
        return
    for site_dir in site.getsitepackages():
        for bin_dir in glob.glob(os.path.join(site_dir, "nvidia", "*", "bin")):
            os.add_dll_directory(bin_dir)
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ["PATH"]


_register_cuda_dlls()

import numpy as np  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402

from mute_flow import config, settings, vocabulary  # noqa: E402
from mute_flow.audio import TARGET_RATE, resample  # noqa: E402

MIN_DURATION = 0.25  # shorter than this is a mis-press, not speech
SILENCE_PEAK = 0.005  # below this the mic captured nothing usable

_model: WhisperModel | None = None


def model_size() -> str:
    """The model to load: settings.json wins over config.py.

    Kept out of config.py so a machine-specific choice - a weaker CPU needs a smaller
    model than a GPU box - stays in the untracked settings file instead of being committed.
    """
    return settings.get("whisper_model") or config.WHISPER_MODEL_SIZE


def load_model(
    model_size_override: str | None = None,
    device: str = "cuda",
    compute_type: str = "float16",
) -> WhisperModel:
    """Loads the model once and caches it; call this at startup, not per-utterance.

    Falls back to CPU/int8 if CUDA is unavailable, so the app still works without a GPU.
    """
    global _model
    size = model_size_override or model_size()
    if _model is None:
        print(f"Loading faster-whisper model '{size}' ({device}/{compute_type})...")
        try:
            _model = WhisperModel(size, device=device, compute_type=compute_type)
            # Run a tiny inference now: a missing CUDA library often only fails here.
            list(_model.transcribe(np.zeros(TARGET_RATE // 4, dtype=np.float32))[0])
        except Exception as e:
            if device == "cpu":
                raise
            print(f"[warn] CUDA unavailable ({e}); falling back to CPU.")
            device, compute_type = "cpu", "int8"
            _model = WhisperModel(size, device=device, compute_type=compute_type)
        print("Model loaded.")
    return _model


def transcribe(
    audio: np.ndarray,
    sample_rate: int = TARGET_RATE,
    use_hotwords: bool = True,
) -> str:
    """Transcribes a mono float32 buffer at the given sample rate.

    use_hotwords=False disables the vocabulary biasing, so the evaluation harness can
    measure what it is actually worth.
    """
    model = load_model()
    audio = resample(audio, sample_rate)

    duration = audio.size / TARGET_RATE
    if duration < MIN_DURATION:
        print(f"[skip] only {duration:.2f}s captured")
        return ""

    peak = float(np.max(np.abs(audio)))
    if peak < SILENCE_PEAK:
        print(f"[skip] recording is silent (peak {peak:.5f}) - is the right mic selected?")
        return ""

    # A Bluetooth headset mic runs much quieter than a built-in array, which Whisper
    # transcribes as nothing at all. Scale on a high percentile rather than the peak so a
    # single click or pop doesn't flatten the speech.
    level = float(np.percentile(np.abs(audio), 99.9))
    if level > 0:
        audio = np.clip(audio / level * 0.7, -1.0, 1.0)

    # The VAD drops the silence around the utterance, which stops Whisper inventing
    # filler ("Thank you.", subtitle credits) for the dead air at either end.
    segments, _info = model.transcribe(
        audio,
        language=config.WHISPER_LANGUAGE,
        vad_filter=True,
        hotwords=vocabulary.hotwords() if use_hotwords else None,
    )
    return " ".join(segment.text.strip() for segment in segments).strip()


if __name__ == "__main__":
    import wave

    with wave.open("test_recording.wav", "rb") as f:
        frames = f.readframes(f.getnframes())
        sample_rate = f.getframerate()
    pcm16 = np.frombuffer(frames, dtype=np.int16)
    audio = pcm16.astype(np.float32) / 32767.0

    text = transcribe(audio, sample_rate)
    print(f"Transcript: {text!r}")
