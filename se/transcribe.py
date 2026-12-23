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
        # PyInstaller bundle: SE.spec copies the CUDA DLLs into the bundle root.
        os.add_dll_directory(sys._MEIPASS)
        return
    for site_dir in site.getsitepackages():
        for bin_dir in glob.glob(os.path.join(site_dir, "nvidia", "*", "bin")):
            os.add_dll_directory(bin_dir)
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ["PATH"]


_register_cuda_dlls()

import threading  # noqa: E402

import numpy as np  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402

from se import config, models, settings, vocabulary  # noqa: E402
from se.audio import TARGET_RATE, resample  # noqa: E402
from se.paths import MODELS_DIR  # noqa: E402

MIN_DURATION = 0.25  # shorter than this is a mis-press, not speech
SILENCE_PEAK = 0.005  # below this the mic captured nothing usable

_model: WhisperModel | None = None
_loaded_size: str | None = None  # which model _model actually is, to spot a changed choice
# Loading takes seconds and downloading takes minutes; two hotkey presses in a row must
# not start two of them.
_load_lock = threading.Lock()


def model_size() -> str:
    """The model to load: settings.json wins over config.py.

    Kept out of config.py so a machine-specific choice - a weaker CPU needs a smaller
    model than a GPU box - stays in the untracked settings file instead of being committed.
    """
    return settings.get("whisper_model") or config.WHISPER_MODEL_SIZE


def language() -> str:
    """The dictation language: settings.json wins, config.py is the fallback.

    Always a real language, Deutsch as the last resort. Whisper can detect one per
    utterance, but that is a whole extra pass over the audio before the transcription
    even starts, and dictation is the one case where the language is known in advance.
    """
    chosen = settings.get("language") or config.WHISPER_LANGUAGE
    return chosen if chosen in ("de", "en") else "de"


def set_model(name: str) -> None:
    """Persists a new model choice and drops the loaded one.

    The next transcription loads the new model - downloading it first if need be - so
    changing the model in the settings window needs no restart.
    """
    global _model, _loaded_size
    settings.set_many(whisper_model=name)
    with _load_lock:
        _model, _loaded_size = None, None
    print(f"[model] switched to '{name}'")


def is_ready() -> bool:
    """True if the chosen model is loaded, so no download or load is pending."""
    return _model is not None and _loaded_size == model_size()


def ensure_model(on_progress=None) -> WhisperModel:
    """Returns the chosen model, downloading and loading it on first use.

    Weights are not bundled, so the first call after install fetches a few hundred MB.
    on_progress(downloaded, total) is forwarded from the download threads for the UI;
    it is not called at all when the model is already on disk.
    """
    global _model, _loaded_size
    size = model_size()
    with _load_lock:
        if _model is not None and _loaded_size == size:
            return _model

        if not models.is_installed(size):
            print(f"Downloading model '{size}'...")
            models.download(size, on_progress)
            print("Download finished.")

        device, compute_type = ("cuda", "float16") if config.PREFER_GPU else ("cpu", "int8")
        print(f"Loading faster-whisper model '{size}' ({device}/{compute_type})...")
        try:
            model = _build(size, device, compute_type)
        except Exception as e:
            if device == "cpu":
                raise
            # A missing or mismatched CUDA library often only surfaces on the first real
            # inference, which _build provokes deliberately.
            print(f"[warn] CUDA unavailable ({e}); falling back to CPU.")
            model = _build(size, "cpu", "int8")
        _model, _loaded_size = model, size
        print("Model loaded.")
        return _model


def _build(size: str, device: str, compute_type: str) -> WhisperModel:
    """Constructs the model and provokes one tiny inference to prove it really works."""
    model = WhisperModel(size, device=device, compute_type=compute_type,
                         download_root=str(MODELS_DIR))
    list(model.transcribe(np.zeros(TARGET_RATE // 4, dtype=np.float32))[0])
    return model


def load_model(*_args, **_kwargs) -> WhisperModel:
    """Backwards-compatible alias, used by evaluate.py and the __main__ blocks."""
    return ensure_model()


def transcribe(
    audio: np.ndarray,
    sample_rate: int = TARGET_RATE,
    use_hotwords: bool = True,
    on_progress=None,
) -> str:
    """Transcribes a mono float32 buffer at the given sample rate.

    use_hotwords=False disables the vocabulary biasing, so the evaluation harness can
    measure what it is actually worth. on_progress is forwarded to ensure_model, for the
    first call after install where the weights still have to come down.
    """
    model = ensure_model(on_progress)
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
        language=language(),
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
