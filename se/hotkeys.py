import keyboard

from se import config, settings

_handle = None
_callback = None

_KEY_LABELS = {"ctrl": "Strg", "alt": "Alt", "alt gr": "AltGr", "shift": "Umschalt",
               "windows": "Win"}

_CANONICAL = {"strg": "ctrl", "steuerung": "ctrl", "control": "ctrl",
              "umschalt": "shift", "umschalttaste": "shift",
              "super": "windows", "win": "windows"}
_MODIFIER_ORDER = ("ctrl", "alt", "alt gr", "shift", "windows")


def normalize(hotkey: str) -> str:
    keys = [_CANONICAL.get(key.strip().lower(), key.strip().lower())
            for key in hotkey.split("+") if key.strip()]
    modifiers = [key for key in _MODIFIER_ORDER if key in keys]
    rest = [key for key in keys if key not in _MODIFIER_ORDER]
    return "+".join(modifiers + rest)


def current() -> str:
    return normalize(settings.get("hotkey") or config.TOGGLE_HOTKEY)


def key_labels(hotkey: str | None = None) -> list[str]:
    keys = normalize(hotkey).split("+") if hotkey else current().split("+")
    return [_KEY_LABELS.get(key, key.upper() if _is_short(key) else key)
            for key in keys]


def _is_short(key: str) -> bool:
    return len(key) == 1 or (key.startswith("f") and key[1:].isdigit())


def pretty(hotkey: str | None = None) -> str:
    return " + ".join(key_labels(hotkey))


def register(callback) -> None:
    global _callback
    _callback = callback
    _bind()


def _bind() -> None:
    global _handle
    _handle = keyboard.add_hotkey(current(), _callback)


def apply(hotkey: str) -> None:
    global _handle
    hotkey = normalize(hotkey)
    keyboard.parse_hotkey(hotkey)
    if _handle is not None:
        keyboard.remove_hotkey(_handle)
        _handle = None
    settings.set_many(hotkey=hotkey)
    if _callback is not None:
        _bind()


def read_new() -> str:
    return keyboard.read_hotkey(suppress=False)


def is_safe(hotkey: str) -> bool:
    keys = normalize(hotkey).split("+")
    if len(keys) > 1:
        return True
    return keys[0].startswith("f") and keys[0][1:].isdigit()
