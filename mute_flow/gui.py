"""Settings window: pick a microphone, edit the vocabulary, test the mic.

Tkinter insists on owning the thread its windows live on, so the window is built once on
the main thread and only hidden when closed. The tray icon lives on a different thread
and asks for the window via request_show(), which a poll on the Tk thread picks up -
touching widgets directly from the tray thread would crash.
"""

import re
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter import font as tkfont

import numpy as np

from mute_flow import config, settings, vocabulary
from mute_flow.audio import Recorder, device_label, find_input_devices

_TEST_SECONDS = 2.0

# Inline markdown: **bold**, `code`, *italic*, [label](url) - bold first so it wins **...**.
_MD_INLINE = re.compile(r"(\*\*.+?\*\*|`[^`\n]+`|\*[^*\n]+\*|\[[^\]\n]+\]\([^)\n]+\))")
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_MD_BULLET = re.compile(r"^[-*+]\s+(.*)$")
_MD_RULE = re.compile(r"^[-*_]\s*(?:[-*_]\s*){2,}$")


def _insert_inline(body: "tk.Text", text: str, tags: tuple = ()) -> None:
    """Inserts one line of text, mapping inline markdown to Text tags."""
    for part in _MD_INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) >= 4:
            body.insert("end", part[2:-2], tuple(tags) + ("bold",))
        elif part.startswith("`") and part.endswith("`") and len(part) >= 2:
            body.insert("end", part[1:-1], tuple(tags) + ("code",))
        elif part.startswith("*") and part.endswith("*") and len(part) >= 2:
            body.insert("end", part[1:-1], tuple(tags) + ("italic",))
        elif part.startswith("[") and "](" in part and part.endswith(")"):
            label, url = part[1:part.index("]")], part[part.index("](") + 2:-1]
            body.insert("end", label, tuple(tags) + ("link",))
            body.insert("end", f" ({url})", tuple(tags) + ("muted",))
        else:
            body.insert("end", part, tuple(tags))


def _render_markdown(body: "tk.Text", text: str, unit: int) -> None:
    """Replaces the Text widget's content with text rendered as markdown.

    Stdlib-only subset: #-headings, **bold**, *italic*, `code`, fenced code
    blocks, bullet lists, blockquotes, [label](url) links and --- rules.
    """
    body.delete("1.0", "end")
    body.tag_configure(
        "h1", font=("Segoe UI", 16, "bold"),
        spacing1=2 * unit, spacing3=unit)
    body.tag_configure(
        "h2", font=("Segoe UI", 14, "bold"),
        spacing1=2 * unit, spacing3=unit // 2)
    body.tag_configure(
        "h3", font=("Segoe UI", 12, "bold"),
        spacing1=3 * unit // 2, spacing3=unit // 2)
    body.tag_configure("bold", font=("Segoe UI", 11, "bold"))
    body.tag_configure("italic", font=("Segoe UI", 11, "italic"))
    body.tag_configure("code", font=("Consolas", 10), background="#f4f5f7")
    body.tag_configure(
        "pre", font=("Consolas", 10), background="#f4f5f7",
        lmargin1=unit, lmargin2=unit, spacing1=unit // 2, spacing3=unit // 2)
    body.tag_configure("li", lmargin1=2 * unit, lmargin2=2 * unit)
    body.tag_configure("quote", foreground="#6b7280",
                       lmargin1=2 * unit, lmargin2=2 * unit)
    body.tag_configure("link", foreground="#1a56db", underline=True)
    body.tag_configure("muted", foreground="#6b7280")
    body.tag_configure("hr", foreground="#d9dce1", justify="center")

    in_code = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            body.insert("end", "\n")
            continue
        if in_code:
            body.insert("end", line + "\n", ("pre",))
            continue
        if not stripped:
            body.insert("end", "\n")
            continue
        heading = _MD_HEADING.match(stripped)
        if heading:
            _insert_inline(body, heading.group(2), (f"h{min(len(heading.group(1)), 3)}",))
            body.insert("end", "\n")
            continue
        if _MD_RULE.match(stripped):
            body.insert("end", "\u2500" * 48 + "\n", ("hr",))
            continue
        bullet = _MD_BULLET.match(stripped)
        if bullet:
            body.insert("end", "\u2022 ", ("li",))
            _insert_inline(body, bullet.group(1), ("li",))
            body.insert("end", "\n")
            continue
        if stripped.startswith(">"):
            _insert_inline(body, stripped.lstrip("> "), ("quote",))
            body.insert("end", "\n")
            continue
        _insert_inline(body, stripped)
        body.insert("end", "\n")


class _CardPopup(tk.Toplevel):
    """Translucent white card for vision answers and errors.

    Draggable by its header, Esc closes. The input row sends a typed follow-up
    question via on_submit; spoken follow-ups use the hotkey.
    """

    _BG = "#ffffff"
    _FG = "#111214"
    _MUTED = "#6b7280"
    _LINE = "#d9dce1"
    _PLACEHOLDER = "Type your next question..."
    _WIDTH = 2160  # 3x the original 720, for roomy multi-column answers

    def __init__(self, root, title: str, text: str, accent: str = "#ffb300",
                 on_closed=None, on_submit=None):
        super().__init__(root)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.85)  # translucent white
        self.configure(bg=self._LINE)  # 1px card border
        self._drag_from = None
        self._on_closed = on_closed
        self._on_submit = on_submit
        self._closed = False
        self._accent = accent
        self._placeholder = True
        # Spacing unit that tracks the font, so paddings survive any DPI scaling.
        self._u = max(6, tkfont.Font(font=("Segoe UI", 11)).metrics("linespace") // 2)

        card = tk.Frame(self, bg=self._BG)
        card.pack(fill="both", expand=True)

        # --- header (draggable) ------------------------------------------------
        header = tk.Frame(card, bg=self._BG)
        header.pack(fill="x", padx=2 * self._u, pady=(self._u, self._u // 2))
        self._title_label = tk.Label(header, text=title, bg=self._BG, fg=self._FG,
                                     font=("Segoe UI", 12, "bold"))
        self._title_label.pack(side="left")
        close = tk.Label(header, text="\u2715", bg=self._BG, fg=self._MUTED,
                         font=("Segoe UI", 10), padx=self._u // 2, pady=self._u // 2)
        close.pack(side="right")
        close.bind("<Button-1>", lambda _e: self.destroy())
        close.bind("<Enter>", lambda _e: close.config(fg="#ff6b6b"))
        close.bind("<Leave>", lambda _e: close.config(fg=self._MUTED))
        for widget in (header, self._title_label):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)

        self._accent_line = tk.Frame(card, bg=accent, height=3)
        self._accent_line.pack(fill="x", padx=2 * self._u)  # accent line

        # --- body ---------------------------------------------------------------
        body = tk.Frame(card, bg=self._BG)
        body.pack(fill="both", expand=True, padx=2 * self._u, pady=self._u // 2)
        self._body = tk.Text(body, bg=self._BG, fg=self._FG, wrap="word", bd=0,
                             highlightthickness=0, padx=2, pady=2,
                             font=("Segoe UI", 11), insertbackground=self._FG)
        self._set_body(text)
        self._body.configure(state="disabled")
        scrollbar = tk.Scrollbar(body, command=self._body.yview, bg=self._BG,
                                 troughcolor=self._BG, activebackground=self._LINE,
                                 bd=0, highlightthickness=0, width=10)
        self._body.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self._body.pack(side="left", fill="both", expand=True)
        self._body.bind("<Button-4>", lambda e: self._body.yview_scroll(-2, "units"))
        self._body.bind("<Button-5>", lambda e: self._body.yview_scroll(2, "units"))

        # --- typed follow-up input ------------------------------------------------
        row = tk.Frame(card, bg=self._BG)
        row.pack(fill="x", padx=2 * self._u, pady=(self._u // 2, 0))
        self._entry = tk.Entry(row, bg="#f4f5f7", fg=self._FG, bd=0,
                               highlightthickness=1,
                               highlightbackground=self._LINE,
                               highlightcolor="#b0b6c0",
                               font=("Segoe UI", 10), insertbackground=self._FG)
        self._entry.pack(side="left", fill="x", expand=True, ipady=self._u // 4)
        send = tk.Label(row, text="Send", bg=accent, fg="#17181c",
                        font=("Segoe UI", 10, "bold"), padx=self._u, pady=self._u // 3)
        send.pack(side="left", padx=(self._u, 0))
        self._entry.insert(0, self._PLACEHOLDER)
        self._entry.config(fg=self._MUTED)
        self._entry.bind("<FocusIn>", lambda _e: self._clear_placeholder())
        self._entry.bind("<FocusOut>", lambda _e: self._set_placeholder())
        self._entry.bind("<Return>", self._submit)
        send.bind("<Button-1>", lambda _e: self._submit())
        send.bind("<Enter>", lambda _e: send.config(bg="#ffc233"))
        send.bind("<Leave>", lambda _e: send.config(bg=accent))

        # --- footer ---------------------------------------------------------------
        footer = tk.Frame(card, bg=self._BG)
        footer.pack(fill="x", padx=2 * self._u, pady=(self._u // 2, self._u))
        self._status = tk.Label(footer, text="", bg=self._BG, fg=self._MUTED,
                                font=("Segoe UI", 9))
        self._status.pack(side="left")
        close_btn = tk.Label(footer, text="Close", bg="#e9ebef", fg=self._FG,
                             font=("Segoe UI", 10), padx=self._u, pady=self._u // 3)
        close_btn.pack(side="right")
        close_btn.bind("<Button-1>", lambda _e: self.destroy())
        close_btn.bind("<Enter>", lambda _e: close_btn.config(bg="#dfe2e7"))
        close_btn.bind("<Leave>", lambda _e: close_btn.config(bg="#e9ebef"))

        self.bind("<Escape>", lambda _e: self.destroy())
        self.focus_force()
        self._size_to_content()

    def _size_to_content(self) -> None:
        # Height in lines of text (the widget's own unit), so the window ends up sized
        # by what the widgets actually need at the current DPI - fixed pixel estimates
        # cut the footer off on HiDPI screens.
        lines = int(self._body.index("end-1c").split(".")[0])
        self._body.configure(height=max(1, min(lines + 1, 16)))
        self.update_idletasks()
        width = min(self._WIDTH, self.winfo_screenwidth() - 80)
        height = min(self.winfo_reqheight(), int(self.winfo_screenheight() * 0.8))
        x = (self.winfo_screenwidth() - width) // 2
        y = max(40, (self.winfo_screenheight() - height) // 3)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _set_body(self, text: str) -> None:
        """(Re)renders the answer as markdown; the Text stays read-only."""
        self._body.configure(state="normal")
        _render_markdown(self._body, text.strip(), self._u)
        self._body.configure(state="disabled")

    def _clear_placeholder(self) -> None:
        if self._placeholder:
            self._placeholder = False
            self._entry.delete(0, "end")
            self._entry.config(fg=self._FG)

    def _set_placeholder(self) -> None:
        if not self._entry.get():
            self._placeholder = True
            self._entry.config(fg=self._MUTED)
            self._entry.insert(0, self._PLACEHOLDER)

    def _submit(self, _e=None) -> None:
        if self._placeholder:
            return
        question = self._entry.get().strip()
        if question and self._on_submit is not None:
            self._entry.delete(0, "end")
            self._set_placeholder()
            self._on_submit(question)

    def set_status(self, text: str, error: bool = False) -> None:
        """A muted one-liner in the footer: recording/asking state or errors."""
        self._status.config(text=text, fg="#ff5555" if error else self._MUTED)

    def update_answer(self, title: str, text: str, error: bool = False) -> None:
        """Replaces the shown answer when a follow-up question gets its reply."""
        self._title_label.config(text=title)
        self._accent = "#ff5555" if error else "#ffb300"
        self._accent_line.config(bg=self._accent)
        self._set_body(text)
        self._status.config(text="")
        self._size_to_content()

    def destroy(self) -> None:
        if not self._closed:
            self._closed = True
            if self._on_closed is not None:
                self._on_closed()
        super().destroy()

    def _start_drag(self, event) -> None:
        self._drag_from = (event.x_root, event.y_root, self.winfo_x(), self.winfo_y())

    def _on_drag(self, event) -> None:
        if self._drag_from is None:
            return
        x0, y0, wx, wy = self._drag_from
        self.geometry(f"+{wx + event.x_root - x0}+{wy + event.y_root - y0}")


class SettingsWindow:
    """Owns the Tk main loop. Construct on the main thread, then call run()."""

    def __init__(self, list_mics, auto_label, on_mic_change, resolve, is_busy,
                 vision_handler=None):
        self._list_mics = list_mics
        self._auto_label = auto_label
        self._on_mic_change = on_mic_change
        self._resolve = resolve  # refreshes devices under the app's lock
        self._is_busy = is_busy
        self._vision_handler = vision_handler  # runs on the Tk thread
        self._answer_card = None  # the open _CardPopup, if any
        self._show_request = threading.Event()
        self._vision_request = threading.Event()
        self._quit_request = threading.Event()

        self._root = tk.Tk()
        self._root.title("MuteFlow settings")
        self._root.minsize(460, 520)
        self._root.protocol("WM_DELETE_WINDOW", self._hide)
        self._build()
        self._root.withdraw()

    # --- construction ---------------------------------------------------------

    def _build(self) -> None:
        pad = {"padx": 10, "pady": 4}
        frame = ttk.Frame(self._root, padding=10)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)

        ttk.Label(frame, text="Microphone", font=("", 10, "bold")).grid(
            row=0, column=0, sticky="w", **pad)
        self._mic = ttk.Combobox(frame, state="readonly")
        self._mic.grid(row=1, column=0, sticky="ew", **pad)
        self._mic.bind("<<ComboboxSelected>>", lambda _e: self._apply_mic())

        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, sticky="w", **pad)
        ttk.Button(buttons, text="Rescan", command=self._rescan).pack(side="left")
        ttk.Button(buttons, text=f"Test ({_TEST_SECONDS:.0f}s)",
                   command=self._test_mic).pack(side="left", padx=6)
        self._test_label = ttk.Label(buttons, text="")
        self._test_label.pack(side="left", padx=6)

        ttk.Separator(frame).grid(row=3, column=0, sticky="ew", pady=8)

        ttk.Label(frame, text="Vocabulary - one term per line", font=("", 10, "bold")).grid(
            row=4, column=0, sticky="w", **pad)
        ttk.Label(frame, text="Biases Whisper toward these spellings (hotwords).",
                  foreground="#555").grid(row=5, column=0, sticky="w", padx=10)
        self._terms = tk.Text(frame, height=8, wrap="none")
        self._terms.grid(row=6, column=0, sticky="nsew", **pad)
        frame.rowconfigure(6, weight=1)

        footer = ttk.Frame(frame)
        footer.grid(row=7, column=0, sticky="ew", **pad)
        self._status = ttk.Label(footer, text="", foreground="#277c27")
        self._status.pack(side="left")
        ttk.Button(footer, text="Close", command=self._hide).pack(side="right")
        ttk.Button(footer, text="Save", command=self._save).pack(side="right", padx=6)

    # --- cross-thread entry points -------------------------------------------

    def request_show(self) -> None:
        """Safe to call from the tray thread."""
        self._show_request.set()

    def request_vision(self) -> None:
        """Safe to call from any thread; the Tk thread runs the region overlay."""
        self._vision_request.set()

    def tk_root(self):
        """The Tk root, for overlays that must be built on the Tk thread."""
        return self._root

    def show_message(self, title: str, text: str) -> None:
        """Safe to call from any thread; shows a popup on the Tk thread."""
        self._root.after(0, lambda: messagebox.showinfo(title, text, parent=self._root))

    def show_answer(self, title: str, text: str, error: bool = False,
                    on_closed=None, on_submit=None) -> None:
        """Safe to call from any thread; shows the styled answer card on the Tk
        thread. If a card is already open, its content is replaced (follow-up)."""
        def run():
            card = self._answer_card
            if card is not None and card.winfo_exists():
                card.update_answer(title, text, error)
            else:
                self._answer_card = _CardPopup(
                    self._root, title, text,
                    "#ff5555" if error else "#ffb300",
                    on_closed=on_closed, on_submit=on_submit)
        self._root.after(0, run)

    def answer_status(self, text: str, error: bool = False) -> None:
        """Safe to call from any thread; one-liner status in the open answer card."""
        def run():
            card = self._answer_card
            if card is not None and card.winfo_exists():
                card.set_status(text, error)
        self._root.after(0, run)

    def answer_card_open(self) -> bool:
        card = self._answer_card
        return card is not None and card.winfo_exists()

    def request_quit(self) -> None:
        self._quit_request.set()

    def run(self) -> None:
        self._poll()
        self._root.mainloop()

    def _poll(self) -> None:
        if self._quit_request.is_set():
            self._root.destroy()
            return
        if self._show_request.is_set():
            self._show_request.clear()
            self._present()
        if self._vision_request.is_set() and self._vision_handler is not None:
            self._vision_request.clear()
            self._vision_handler()
        self._root.after(150, self._poll)

    # --- behaviour ------------------------------------------------------------

    def _present(self) -> None:
        self._reload_fields()
        self._root.deiconify()
        self._root.lift()
        self._root.focus_force()

    def _hide(self) -> None:
        self._root.withdraw()

    def _reload_fields(self) -> None:
        names = self._list_mics()
        selected = settings.get("mic")
        auto = f"Auto ({self._auto_label()})"
        self._mic["values"] = [auto] + names
        self._mic.set(selected if selected in names else auto)

        self._terms.delete("1.0", "end")
        self._terms.insert("1.0", "\n".join(vocabulary.TERMS))
        self._status.config(text="")

    def _selected_mic(self) -> str | None:
        choice = self._mic.get()
        return None if choice.startswith("Auto (") else choice

    def _apply_mic(self) -> None:
        name = self._selected_mic()
        self._on_mic_change(name)
        self._status.config(text=f"Microphone: {name or 'auto'}")

    def _rescan(self) -> None:
        if self._is_busy():
            self._status.config(text="Busy - finish the current recording first.")
            return
        self._resolve(None)  # also re-selects the mic from the refreshed list
        self._reload_fields()
        self._status.config(text="Rescanned.")

    def _test_mic(self) -> None:
        """Records a short clip and reports the peak, so a dead or wrong mic is obvious."""
        if self._is_busy():
            self._test_label.config(text="busy - stop recording first")
            return
        self._test_label.config(text="recording...")
        threading.Thread(target=self._run_test, daemon=True).start()

    def _run_test(self) -> None:
        import time
        name = self._selected_mic()
        # "Auto" must test the same order a real recording would use, not just the
        # system default - otherwise the test passes on a mic the hotkey never picks.
        preferences = [name] if name else config.MIC_DEVICE_NAMES
        result = "no device opened"
        for device in self._resolve(preferences):
            recorder = Recorder(device)
            try:
                recorder.start()
            except Exception as e:
                result = f"{type(e).__name__}: {e}"
                continue
            time.sleep(_TEST_SECONDS)
            audio = recorder.stop()
            peak = float(np.max(np.abs(audio))) if audio.size else 0.0
            level = "silent - wrong mic?" if peak < 0.005 else f"peak {peak:.3f}"
            result = f"{device_label(device)}: {level}"
            break
        self._root.after(0, lambda: self._test_label.config(text=result))

    def _save(self) -> None:
        terms = [line.strip() for line in self._terms.get("1.0", "end").splitlines()
                 if line.strip()]
        vocabulary.save(terms)
        self._on_mic_change(self._selected_mic())
        self._status.config(text=f"Saved - {len(terms)} terms.")
