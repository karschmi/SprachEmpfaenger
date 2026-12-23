"""Injects text into whatever control is currently focused, via clipboard + paste."""

import time

import keyboard
import pyperclip


def inject(text: str, restore_delay: float = 0.3) -> None:
    """Pastes text into the focused control, preserving the user's clipboard."""
    if not text:
        return

    try:
        previous = pyperclip.paste()
    except Exception:
        previous = None  # clipboard held something that isn't text; nothing to restore

    pyperclip.copy(text)
    try:
        keyboard.send("ctrl+v")
        time.sleep(restore_delay)
    finally:
        if previous is not None:
            pyperclip.copy(previous)


if __name__ == "__main__":
    print("Click into a text field. Injecting in 3 seconds...")
    time.sleep(3)
    inject("Hello from SprachEmpfänger!")
    print("Done.")
