"""Domain vocabulary: bias Whisper toward your jargon.

TERMS are passed to Whisper as `hotwords`, which raises the prior on those spellings
during decoding. It is soft and probabilistic - it helps, it does not guarantee - so use
`python -m se.evaluate` to check whether a term actually benefits.

DEFAULT_TERMS below is the starting point; anything edited in the settings window is
stored in settings.json and wins over it.
"""

from se import settings

# Jargon, names and acronyms you want spelled a particular way.
#
# Empty by default: hotwords only help for terms the speaker actually uses, and one
# person's jargon is noise in another's dictation. The settings window's "Wörter" tab is
# where anything goes in.
DEFAULT_TERMS: list[str] = []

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
