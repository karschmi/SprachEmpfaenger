"""System tray icon: state colour, plus a left-click that opens the settings window."""

import threading

import pystray
from PIL import Image, ImageDraw

# The icon is a little 1984 Macintosh, and the only colour in the whole app sits in its
# screen - the tray is the one place where a state has to be readable at 16px, across a
# taskbar, without a tooltip, and black-on-white cannot carry that. The hues stay muted
# so the icon still reads as a drawing rather than a status LED.
_COLORS = {
    "loading": "#c0702a",
    "downloading": "#c0702a",
    "selecting": "#c0702a",
    "idle": "#3f7a4a",
    "starting": "#c0702a",
    "recording": "#b03026",
    "transcribing": "#c0702a",
    "error": "#1a1a1a",
}

# What the tooltip says, in German. The keys match the state machine in main.py.
_LABELS = {
    "loading": "startet",
    "downloading": "lädt Modell",
    "selecting": "sucht Mikrofon",
    "idle": "bereit",
    "starting": "startet Aufnahme",
    "recording": "nimmt auf",
    "transcribing": "schreibt mit",
    "error": "Fehler",
}


def _make_mac_image(color: str) -> Image.Image:
    """The compact Macintosh, with its screen lit in the state's colour.

    Drawn at 4x and downsampled: PIL has no antialiasing, and the chassis outline drawn
    straight at 64px comes out visibly ragged next to the clock.
    """
    scale, size = 4, 64
    big = size * scale
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def box(x0, y0, x1, y1, fill):
        draw.rectangle((x0 * scale, y0 * scale, x1 * scale, y1 * scale),
                       fill=fill, outline=(0, 0, 0, 255), width=scale)

    box(7, 2, 57, 61, (255, 255, 255, 255))   # chassis
    box(11, 6, 53, 40, color)                 # screen
    box(19, 50, 45, 55, (255, 255, 255, 255)) # floppy slot
    # The grille under the screen: two rules, which is all there is room for at 16px.
    for y in (44, 46):
        draw.line((14 * scale, y * scale, 50 * scale, y * scale),
                  fill=(0, 0, 0, 255), width=scale // 2 or 1)

    return image.resize((size, size), Image.LANCZOS)


class TrayIcon:
    def __init__(self, on_quit, on_open):
        self._on_quit = on_quit
        self._images = {state: _make_mac_image(color) for state, color in _COLORS.items()}
        self._icon = pystray.Icon(
            "se",
            icon=self._images["loading"],
            title="SprachEmpfänger – startet",
            # default=True makes this the left-click action; pystray's Windows backend
            # invokes the default item on left click and shows the menu on right click.
            menu=pystray.Menu(
                pystray.MenuItem("Einstellungen…", lambda icon, item: on_open(), default=True),
                pystray.MenuItem("Beenden", self._quit),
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
        label = _LABELS.get(state, state)
        title = f"SprachEmpfänger – {label}{f': {detail}' if detail else ''}"
        self._icon.title = title if len(title) <= 120 else title[:117] + "..."

    def run_in_background(self) -> None:
        threading.Thread(target=self._icon.run, daemon=True).start()

    def stop(self) -> None:
        self._icon.stop()
