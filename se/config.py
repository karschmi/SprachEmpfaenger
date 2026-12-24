"""App configuration - plain constants for now."""

TOGGLE_HOTKEY = "ctrl+<"

# Try CUDA before falling back to the CPU. False in the shipped build, which bundles no
# CUDA runtime: attempting cuda there costs a slow failed load and a scary log line on
# every start for a fallback we already know is coming. Set True for a GPU build (see
# the nvidia-* lines in requirements.txt).
PREFER_GPU = False

# Committed default, used until the user picks a model in the settings window. "medium"
# is markedly more accurate than "small"; the price is a 1.5 GB download and a slower
# pass over each utterance. se/models.py holds the catalogue the GUI offers.
WHISPER_MODEL_SIZE = "medium"

LANGUAGES = [
    ("Deutsch", "de"),
    ("Englisch", "en"),
    ("Isländisch", "is"),
]

# Fallback dictation language, used when settings.json has none, and one of LANGUAGES. The
# settings window writes "language" into settings.json and that wins. There is no
# auto-detect - it costs an extra pass over the audio on every utterance.
WHISPER_LANGUAGE = "de"

# Mic preference, tried in order; the first endpoint that opens wins. Each entry is a
# case-insensitive substring of the device name, or None for the system default.
#
# Deliberately generic: a built-in array exists on every laptop and, unlike a Bluetooth
# headset, it cannot vanish mid-press when Windows switches the headset's profile. A mic
# chosen in the settings window overrides this list entirely.
MIC_DEVICE_NAMES: list[str | None] = [
    "Microphone Array",  # built-in on most laptops; leaves Bluetooth playback alone
    "Mikrofonarray",     # same device, German Windows
    None,                # last resort: whatever Windows considers the default input
]
