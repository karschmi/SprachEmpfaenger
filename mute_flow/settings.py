"""User settings persisted to JSON, so GUI edits survive a restart.

Kept separate from config.py on purpose: config.py holds the defaults you edit in an
editor, this holds what the running app changed.
"""

import json

from mute_flow.paths import DATA_DIR

PATH = DATA_DIR / "settings.json"

_DEFAULTS: dict = {
    "mic": None,             # device name substring, or None to follow config.MIC_DEVICE_NAMES
    "terms": None,           # None = use vocabulary.DEFAULT_TERMS
    "whisper_model": None,   # None = use config.WHISPER_MODEL_SIZE; per-machine override
    "mistral_api_key": None, # Mistral API key; MISTRAL_API_KEY env var also works
}

_data: dict = dict(_DEFAULTS)


def load() -> dict:
    global _data
    _data = dict(_DEFAULTS)
    if PATH.exists():
        try:
            stored = json.loads(PATH.read_text(encoding="utf-8"))
            _data.update({k: v for k, v in stored.items() if k in _DEFAULTS})
        except Exception as e:
            print(f"[warn] could not read {PATH.name}: {e}; using defaults.")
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
