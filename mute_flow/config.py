"""App configuration - plain constants for now."""

TOGGLE_HOTKEY = "ctrl+<"
VISION_HOTKEY = "ctrl+alt+<"  # screenshot a region + ask Mistral about it with your voice
# Committed default. The right model depends on the machine - a box with no NVIDIA GPU
# falls back to cpu/int8, where Whisper's fixed 30s encoder window is paid in full on
# every keypress and a large model becomes unusable - so set "whisper_model" in
# settings.json to override this locally without committing it. faster_whisper's
# available_models() lists the valid names.
WHISPER_MODEL_SIZE = "small"
WHISPER_LANGUAGE = "en"  # None = let Whisper detect the language per utterance

# Mic preference, tried in order; the first endpoint that opens wins. Each entry is a
# case-insensitive substring of the device name, or None for the system default.
#
# Note the tradeoff of having the earbuds first: recording from a Bluetooth headset's own
# mic forces Windows to drop the headset from A2DP (stereo music) to Hands-Free (mono
# 16 kHz), so music playing at the time audibly degrades and sometimes does not recover
# until the stream closes. Classic Bluetooth cannot carry both at once. Put
# "Microphone Array" first instead if protecting playback matters more than mic quality.
MIC_DEVICE_NAMES: list[str | None] = [
    "Nothing Ear",       # preferred: closest to the mouth, but switches the BT profile
    "Microphone Array",  # fallback: built-in, leaves Bluetooth playback alone
    None,                # last resort: whatever Windows considers the default input
]
