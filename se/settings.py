"""User settings persisted to JSON, so GUI edits survive a restart.

Kept separate from config.py on purpose: config.py holds the defaults you edit in an
editor, this holds what the running app changed.
"""

import json

from se.paths import DATA_DIR

PATH = DATA_DIR / "settings.json"

_DEFAULTS: dict = {
    "mic": None,             # device name substring, or None to follow config.MIC_DEVICE_NAMES
    "terms": None,           # None = use vocabulary.DEFAULT_TERMS
    "whisper_model": None,   # None = use config.WHISPER_MODEL_SIZE; per-machine override
    "language": None,        # "de"/"en"; None = config.WHISPER_LANGUAGE
    "mistral_api_key": None, # Mistral API key; MISTRAL_API_KEY env var also works
}

_data: dict = dict(_DEFAULTS)


def load() -> dict:
    global _data
    _data = dict(_DEFAULTS)
    if PATH.exists():
        try:
            # utf-8-sig, not utf-8: Windows editors (Notepad, PowerShell's Out-File)
            # write a UTF-8 BOM, and strict utf-8 rejects it - which would silently
            # reset every setting to its default after someone edited the file by hand.
            stored = json.loads(PATH.read_text(encoding="utf-8-sig"))
            _data.update({k: v for k, v in stored.items() if k in _DEFAULTS})
        except Exception as e:
            print(f"[warn] could not read {PATH.name}: {e}; using defaults.")
    # "auto" was a third language choice until the detection pass turned out to cost a
    # second or two on every utterance. A file written back then would otherwise keep
    # saying "auto" forever, even though the app has resolved it to the default since.
    if _data.get("language") == "auto":
        _data["language"] = None
        print("[migrate] language 'auto' is gone; falling back to the default")
    return _data


def get(key: str):
    return _data.get(key, _DEFAULTS.get(key))


def set_many(**values) -> None:
    """Updates settings and writes them out."""
    _data.update({k: v for k, v in values.items() if k in _DEFAULTS})
    try:
        PATH.write_text(json.dumps(_data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print(f"[warn] could not save {PATH.name}: {e}")


load()
