"""Local speech-to-text via faster-whisper."""

import numpy as np
from faster_whisper import WhisperModel

from mute_flow import config, vocabulary
from mute_flow.audio import TARGET_RATE, resample

MIN_DURATION = 0.25  # shorter than this is a mis-press, not speech
SILENCE_PEAK = 0.005  # below this the mic captured nothing usable

_model: WhisperModel | None = None


def load_model(
    model_size: str = config.WHISPER_MODEL_SIZE,
    device: str = "cpu",
    compute_type: str = "int8",
) -> WhisperModel:
    """Loads the model once and caches it; call this at startup, not per-utterance."""
    global _model
    if _model is None:
        print(f"Loading faster-whisper model '{model_size}' ({device}/{compute_type})...")
        _model = WhisperModel(model_size, device=device, compute_type=compute_type)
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
