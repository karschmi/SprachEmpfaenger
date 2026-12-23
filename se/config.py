"""App configuration - plain constants for now."""

TOGGLE_HOTKEY = "ctrl+<"
VISION_HOTKEY = "ctrl+alt+<"  # screenshot a region + ask Mistral about it with your voice

# The Mistral vision Q&A feature. Off in the shipped build: it needs a personal API key,
# bills to whoever owns it, and a second hotkey is one more thing to explain. The code
# stays - flip this to True in a checkout to get it back.
VISION_ENABLED = False

# Try CUDA before falling back to the CPU. False in the shipped build, which bundles no
# CUDA runtime: attempting cuda there costs a slow failed load and a scary log line on
# every start for a fallback we already know is coming. Set True for a GPU build (see
# the nvidia-* lines in requirements.txt).
PREFER_GPU = False

# Committed default, used until the user picks a model in the settings window. "small" is
# the sweet spot on a CPU-only machine: noticeably better than "base", still a couple of
# seconds per utterance. se/models.py holds the catalogue the GUI offers.
WHISPER_MODEL_SIZE = "small"

# Fallback dictation language, used when settings.json has none: "de" or "en". The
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
