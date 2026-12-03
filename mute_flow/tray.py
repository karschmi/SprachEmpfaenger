"""System tray icon: state colour, plus a left-click that opens the settings window."""

import threading

import pystray
from PIL import Image, ImageDraw

_COLORS = {
    "loading": (70, 130, 220),
    "selecting": (70, 130, 220),
    "idle": (120, 120, 120),
    "starting": (220, 120, 40),
    "recording": (220, 40, 40),
    "transcribing": (230, 170, 30),
    "error": (150, 30, 150),
}


def _make_dot_image(color: tuple[int, int, int]) -> Image.Image:
    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    margin = 8
    draw.ellipse((margin, margin, size - margin, size - margin), fill=color)
    return image


class TrayIcon:
    def __init__(self, on_quit, on_open):
        self._on_quit = on_quit
        self._images = {state: _make_dot_image(color) for state, color in _COLORS.items()}
        self._icon = pystray.Icon(
            "mute_flow",
            icon=self._images["loading"],
            title="MuteFlow - loading",
            # default=True makes this the left-click action; pystray's Windows backend
            # invokes the default item on left click and shows the menu on right click.
            menu=pystray.Menu(
                pystray.MenuItem("Settings...", lambda icon, item: on_open(), default=True),
                pystray.MenuItem("Quit", self._quit),
            ),
        )

    def _quit(self, icon, item) -> None:
        icon.stop()
        self._on_quit()

    def set_state(self, state: str, detail: str = "") -> None:
        """Safe to call from any thread, and a no-op for an unknown state rather than a
        crash inside a worker nobody is watching."""
        if state not in self._images:
            print(f"[warn] unknown tray state {state!r}")
            return
        self._icon.icon = self._images[state]
        # Windows caps the tray tooltip at 128 characters; a long PortAudio error would
        # otherwise raise inside whichever worker thread set the state.
        title = f"MuteFlow - {state}{f': {detail}' if detail else ''}"
        self._icon.title = title if len(title) <= 120 else title[:117] + "..."

    def run_in_background(self) -> None:
        threading.Thread(target=self._icon.run, daemon=True).start()

    def stop(self) -> None:
        self._icon.stop()
