"""Settings window: pick a microphone, edit the vocabulary, test the mic.

Tkinter insists on owning the thread its windows live on, so the window is built once on
the main thread and only hidden when closed. The tray icon lives on a different thread
and asks for the window via request_show(), which a poll on the Tk thread picks up -
touching widgets directly from the tray thread would crash.
"""

import threading
import tkinter as tk
from tkinter import ttk

import numpy as np

from mute_flow import config, settings, vocabulary
from mute_flow.audio import Recorder, device_label, find_input_devices

_TEST_SECONDS = 2.0


class SettingsWindow:
    """Owns the Tk main loop. Construct on the main thread, then call run()."""

    def __init__(self, list_mics, auto_label, on_mic_change, resolve, is_busy):
        self._list_mics = list_mics
        self._auto_label = auto_label
        self._on_mic_change = on_mic_change
        self._resolve = resolve  # refreshes devices under the app's lock
        self._is_busy = is_busy
        self._show_request = threading.Event()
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
