"""Domain vocabulary: bias Whisper toward your jargon.

TERMS are passed to Whisper as `hotwords`, which raises the prior on those spellings
during decoding. It is soft and probabilistic - it helps, it does not guarantee - so use
`python -m mute_flow.evaluate` to check whether a term actually benefits.

DEFAULT_TERMS below is the starting point; anything edited in the settings window is
stored in settings.json and wins over it.
"""

from mute_flow import settings

# Jargon, names and acronyms you want spelled a particular way.
DEFAULT_TERMS: list[str] = [
    "sEMG",
    "EMG",
    "electromyography",
    "myoelectric",
    "electrode",
    "MuteFlow",
    "Whisper",
]

TERMS: list[str] = []


def reload() -> None:
    """Re-reads TERMS from settings."""
    global TERMS
    stored = settings.get("terms")
    TERMS = list(stored) if stored is not None else list(DEFAULT_TERMS)


def save(terms: list[str]) -> None:
    """Persists an edited vocabulary and applies it immediately."""
    settings.set_many(terms=terms)
    reload()


def hotwords() -> str | None:
    """TERMS as a single string for faster-whisper's `hotwords` parameter."""
    return ", ".join(TERMS) if TERMS else None


reload()


if __name__ == "__main__":
    print(f"{len(TERMS)} terms -> hotwords: {hotwords()}")
