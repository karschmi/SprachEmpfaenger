"""Vision Q&A: screenshot a screen region, add a spoken question, ask Mistral.

Flow: drag-select a region on a fullscreen overlay -> capture it -> record the
question with the existing Recorder -> send image + transcript to Mistral's
chat completions API (Pixtral) -> show the answer.

The API call uses only the standard library so the frozen .exe needs no extra
bundled packages. The API key comes from settings.json ("mistral_api_key",
editable via MISTRAL_API_KEY env var) or the MISTRAL_API_KEY environment
variable.
"""

import base64
import io
import json
import os
import tkinter as tk
import urllib.request

from se import settings, theme

MISTRAL_API_URL = "https://api.mistral.ai/v1/chat/completions"
MISTRAL_MODEL = "pixtral-12b-2409"  # Mistral's vision-capable chat model
_TIMEOUT = 60  # seconds; vision requests with a large image can be slow


def api_key() -> str | None:
    return settings.get("mistral_api_key") or os.environ.get("MISTRAL_API_KEY")


def _virtual_screen(root=None) -> tuple[int, int, int, int]:
    """Bounding box of every monitor in physical pixels: (x, y, width, height).

    EnumDisplayMonitors, not GetSystemMetrics: on mixed-DPI multi-monitor setups the
    metrics come back scaled for one monitor's DPI and disagree with what
    ImageGrab.grab(all_screens=True) actually captures. The app runs per-monitor
    DPI aware (see main.py), so screen coordinates are physical pixels everywhere.
    """
    if os.name != "nt":
        w, h = tk.Tk().winfo_screenwidth(), tk.Tk().winfo_screenheight()
        return 0, 0, w, h

    import ctypes
    import ctypes.wintypes

    monitors = []

    def _cb(_hmon, _hdc, rect, _lparam):
        r = rect.contents
        monitors.append((r.left, r.top, r.right, r.bottom))
        return True

    callback = ctypes.WINFUNCTYPE(
        ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.POINTER(ctypes.wintypes.RECT), ctypes.c_void_p)
    if ctypes.windll.user32.EnumDisplayMonitors(0, 0, callback(_cb), 0) and monitors:
        x1, y1 = min(m[0] for m in monitors), min(m[1] for m in monitors)
        x2, y2 = max(m[2] for m in monitors), max(m[3] for m in monitors)
        return x1, y1, x2 - x1, y2 - y1

    user32 = ctypes.windll.user32
    return (user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),
            user32.GetSystemMetrics(16), user32.GetSystemMetrics(17))


class _RegionOverlay(tk.Toplevel):
    """Topmost borderless window spanning every monitor; drag selects a rectangle."""

    def __init__(self, root):
        super().__init__(root)
        vx, vy, vw, vh = _virtual_screen()
        self._origin = (vx, vy)  # canvas coords are window-relative; box must be absolute
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.35)
        self.configure(bg="black")
        self.geometry(f"{vw}x{vh}+{vx}+{vy}")
        self._start = None
        self._rect = None
        self.box: tuple[int, int, int, int] | None = None

        self._canvas = tk.Canvas(self, bg="black", highlightthickness=0, cursor="crosshair")
        self._canvas.pack(fill="both", expand=True)
        self._canvas.bind("<ButtonPress-1>", self._on_press)
        self._canvas.bind("<B1-Motion>", self._on_drag)
        self._canvas.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Escape>", lambda _e: self._finish(None))
        self.bind("<Return>", lambda _e: self._finish(self._current_box()))
        self.update_idletasks()
        self.lift()
        self.focus_force()

    def _on_press(self, event):
        self._start = (event.x, event.y)
        if self._rect is not None:
            self._canvas.delete(self._rect)
        # A marching-ants marquee, the way the Finder drew a selection: white dashes
        # read on the dimmed screen where black ones would vanish into it.
        self._rect = self._canvas.create_rectangle(
            event.x, event.y, event.x, event.y,
            outline=theme.WHITE, width=1, dash=(4, 4))

    def _on_drag(self, event):
        if self._start is None or self._rect is None:
            return
        self._canvas.coords(self._rect, self._start[0], self._start[1], event.x, event.y)

    def _current_box(self):
        if self._start is None or self._rect is None:
            return None
        coords = self._canvas.coords(self._rect)
        if len(coords) < 4:
            return None
        x1, y1, x2, y2 = coords
        # Window-relative -> absolute screen coordinates, for ImageGrab.
        ox, oy = self._origin
        box = (int(min(x1, x2)) + ox, int(min(y1, y2)) + oy,
               int(max(x1, x2)) + ox, int(max(y1, y2)) + oy)
        return box if box[2] - box[0] > 5 and box[3] - box[1] > 5 else None

    def _on_release(self, _event):
        self._finish(self._current_box())

    def _finish(self, box):
        if self._done:
            return
        self._done = True
        self.box = box
        self.destroy()

    _done = False


def select_region(root) -> tuple[int, int, int, int] | None:
    """Runs the overlay on the Tk thread and returns the selected box, or None."""
    overlay = _RegionOverlay(root)
    root.wait_window(overlay)
    return overlay.box


def capture_region(box: tuple[int, int, int, int]):
    """Grabs the given absolute screen rectangle as a PIL image.

    Captures the whole virtual desktop once and crops, so boxes on any monitor -
    including left-of-primary ones with negative coordinates - come out right.
    """
    from PIL import ImageGrab

    vx, vy, vw, vh = _virtual_screen()
    full = ImageGrab.grab(all_screens=True)
    # Both are physical pixels and should line up 1:1; scale defensively anyway.
    sx, sy = full.width / max(vw, 1), full.height / max(vh, 1)
    x1, y1, x2, y2 = box
    return full.crop((round((x1 - vx) * sx), round((y1 - vy) * sy),
                      round((x2 - vx) * sx), round((y2 - vy) * sy)))


def _image_data_uri(image) -> str:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=85)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def first_turn_messages(image, question: str) -> list[dict]:
    """The opening message of a conversation: screenshot + spoken question."""
    if not question.strip():
        question = "Describe what is shown in this screenshot and anything notable."
    return [{
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": _image_data_uri(image)}},
            {"type": "text", "text": question},
        ],
    }]


def followup_message(question: str) -> dict:
    return {"role": "user", "content": [{"type": "text", "text": question}]}


def answer_message(answer: str) -> dict:
    return {"role": "assistant", "content": answer}


def chat(messages: list[dict], model: str = MISTRAL_MODEL) -> str:
    """Sends a whole conversation history to Mistral and returns the newest reply.

    Raises RuntimeError with a user-readable message on missing key or API errors.
    """
    key = api_key()
    if not key:
        raise RuntimeError(
            "no Mistral API key - set MISTRAL_API_KEY or add \"mistral_api_key\" "
            "to settings.json")

    payload = {"model": model, "messages": messages}
    request = urllib.request.Request(
        MISTRAL_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"Mistral API error {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"could not reach Mistral API: {e.reason}") from e

    try:
        return body["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError) as e:
        raise RuntimeError(f"unexpected Mistral response: {str(body)[:300]}") from e


def ask_mistral(image, question: str, model: str = MISTRAL_MODEL) -> str:
    """Single-shot convenience wrapper: one image, one question, one answer."""
    return chat(first_turn_messages(image, question), model)
