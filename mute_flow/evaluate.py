"""Record annotated clips, then measure what the hotword vocabulary is actually worth.

    python -m mute_flow.evaluate record "we filtered the sEMG signal"
    python -m mute_flow.evaluate

The first form records you saying the sentence and stores the clip next to its reference
text. The second transcribes every stored clip twice - with and without the hotwords -
and reports per-term accuracy plus word error rate, so a change to TERMS can be judged
instead of guessed.

Clips where a term was still missed print the raw transcript, which shows what Whisper
writes instead - useful for deciding whether a term is worth keeping in the list.
"""

import re
import sys
import wave
from pathlib import Path

import numpy as np

from mute_flow import config, vocabulary
from mute_flow.audio import TARGET_RATE, device_label, open_best_device
from mute_flow.transcribe import load_model, transcribe

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "samples"


def _write_wav(path: Path, audio: np.ndarray) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(TARGET_RATE)
        f.writeframes((np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes())


def _read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as f:
        frames = f.readframes(f.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32767.0


def record(reference: str) -> None:
    """Records one clip and stores it with its reference text."""
    SAMPLE_DIR.mkdir(exist_ok=True)
    index = 1 + max((int(p.stem) for p in SAMPLE_DIR.glob("*.wav") if p.stem.isdigit()), default=0)

    recorder = open_best_device(config.MIC_DEVICE_NAMES)
    print(f"Recording from {device_label(recorder.device)} @ {recorder.capture_rate} Hz")
    print(f"Say: {reference}")
    input("Press Enter when done... ")
    audio = recorder.stop()

    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak < 0.005:
        print(f"[abort] clip is silent (peak {peak:.5f}); nothing saved.")
        return

    wav_path = SAMPLE_DIR / f"{index:03d}.wav"
    _write_wav(wav_path, audio)
    (SAMPLE_DIR / f"{index:03d}.txt").write_text(reference.strip(), encoding="utf-8")
    print(f"Saved {wav_path.name} ({audio.size / TARGET_RATE:.1f}s, peak {peak:.3f})")


def _words(text: str) -> list[str]:
    return "".join(c.lower() if c.isalnum() or c.isspace() else " " for c in text).split()


def _edit_distance(reference: list[str], hypothesis: list[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for i, r in enumerate(reference, 1):
        current = [i]
        for j, h in enumerate(hypothesis, 1):
            current.append(min(
                previous[j] + 1,              # deletion
                current[j - 1] + 1,           # insertion
                previous[j - 1] + (r != h),   # substitution
            ))
        previous = current
    return previous[-1]


def _terms_in(text: str) -> list[str]:
    """TERMS the reference actually contains, case-insensitively and on whole words.

    Word boundaries matter: a plain substring test counts "EMG" as present in "sEMG" and
    inflates the occurrence count with a term that was never spoken.
    """
    found = []
    for term in vocabulary.TERMS:
        if re.search(rf"\b{re.escape(term)}\b", text, re.IGNORECASE):
            found.append(term)
    return found


def evaluate() -> None:
    clips = sorted(SAMPLE_DIR.glob("*.wav")) if SAMPLE_DIR.exists() else []
    if not clips:
        print(f"No clips in {SAMPLE_DIR}. Record some first:")
        print('  python -m mute_flow.evaluate record "we filtered the sEMG signal"')
        return

    load_model(config.WHISPER_MODEL_SIZE)
    stats = {True: {"hits": 0, "terms": 0, "errors": 0, "words": 0, "exact": 0},
             False: {"hits": 0, "terms": 0, "errors": 0, "words": 0, "exact": 0}}
    per_term: dict[str, dict[bool, list[int]]] = {}
    misses = []

    for wav_path in clips:
        reference_path = wav_path.with_suffix(".txt")
        if not reference_path.exists():
            print(f"[skip] {wav_path.name} has no .txt reference")
            continue
        reference = reference_path.read_text(encoding="utf-8").strip()
        audio = _read_wav(wav_path)
        expected = _terms_in(reference)

        for use_hotwords in (True, False):
            hypothesis = transcribe(audio, use_hotwords=use_hotwords)
            bucket = stats[use_hotwords]
            reference_words, hypothesis_words = _words(reference), _words(hypothesis)
            bucket["errors"] += _edit_distance(reference_words, hypothesis_words)
            bucket["words"] += len(reference_words)
            bucket["exact"] += hypothesis.strip().lower() == reference.lower()

            for term in expected:
                hit = term in hypothesis  # exact spelling, case-sensitive
                bucket["terms"] += 1
                bucket["hits"] += hit
                slot = per_term.setdefault(term, {True: [0, 0], False: [0, 0]})[use_hotwords]
                slot[0] += hit
                slot[1] += 1
                if not hit and use_hotwords:
                    misses.append((wav_path.name, term, reference, hypothesis))

    print(f"\n{len(clips)} clip(s), model '{config.WHISPER_MODEL_SIZE}'\n")
    def wer(flag: bool) -> float:
        bucket = stats[flag]
        return bucket["errors"] / bucket["words"] if bucket["words"] else 0.0

    print(f"  {'':18}{'with hotwords':>14}{'without':>14}")
    for label, key, denominator in (
        ("term accuracy", "hits", stats[True]["terms"]),
        ("exact sentence", "exact", len(clips)),
    ):
        on = f"{stats[True][key]}/{denominator}"
        off = f"{stats[False][key]}/{denominator}"
        print(f"  {label:18}{on:>14}{off:>14}")
    print(f"  {'word error rate':18}{wer(True):>14.3f}{wer(False):>14.3f}")

    if per_term:
        print("\nper term (hits/occurrences):")
        for term, results in sorted(per_term.items()):
            on, off = results[True], results[False]
            print(f"  {term:24} with {on[0]}/{on[1]}   without {off[0]}/{off[1]}")

    if misses:
        print("\nstill wrong with hotwords on:")
        for name, term, reference, hypothesis in misses:
            print(f"  {name} wanted {term!r}")
            print(f"    reference:  {reference}")
            print(f"    transcript: {hypothesis}")


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "record":
        record(" ".join(argv[1:]))
    elif argv:
        print(__doc__)
        return 1
    else:
        evaluate()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
