"""Settings window: pick a microphone and a model, edit the vocabulary.

Tkinter insists on owning the thread its windows live on, so the window is built once on
the main thread and only hidden when closed. The tray icon lives on a different thread
and asks for the window via request_show(), which a poll on the Tk thread picks up -
touching widgets directly from the tray thread would crash.

Everything the user sees is German; the code, comments and log stay English.
"""

import ctypes
import os
import re
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from se import (
    config,
    hotkeys,
    models,
    paths,
    settings,
    theme,
    transcribe,
    update,
    version,
    vocabulary,
)

# The combobox entry that means "follow config.MIC_DEVICE_NAMES" rather than a named
# device. Matched by prefix in _selected_mic(), so it lives here rather than inline.
_AUTO_PREFIX = "Automatisch"


_HELP = """
## So diktierst du

Erst in das Textfeld klicken, in das der Text soll.

{keys}

Der Text erscheint dort, wo gerade dein Cursor blinkt - in einer E-Mail, in Word,
im Browser, überall. Nach dem zweiten Druck dauert es einen Moment, dann steht er da.

## Icon in der Taskleiste

Die Farbe des Bildschirms sagt, was SprachEmpfänger tut:

- **Grün** - bereit, du kannst sprechen.
- **Rot** - nimmt gerade auf.
- **Orange** - arbeitet gerade: schreibt mit, startet oder lädt das Sprachmodell.
- **Schwarz** - etwas klemmt. Fahre mit der Maus darüber, dort steht was.

Ein Klick auf das Symbol öffnet dieses Fenster. Ein Rechtsklick beendet SprachEmpfänger.
"""

_TROUBLE = """
## Es passiert nichts

- Steht der Cursor wirklich in einem Textfeld? SprachEmpfänger tippt dorthin, wo du
  vorher geklickt hast.
- Ist unter **Mikrofon** das richtige Gerät gewählt?

## Es dauert zu lange

Wähle unter **Einstellungen** bei **Sprachmodell** ein kleineres. Du kannst jederzeit wechseln; nicht mehr
gebrauchte Modelle lassen sich dort auch löschen.
"""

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


def _render_markdown(body: "tk.Text", text: str, unit: int,
                     embeds: dict | None = None) -> None:
    """Replaces the Text widget's content with text rendered as markdown.

    Stdlib-only subset: #-headings, **bold**, *italic*, `code`, fenced code
    blocks, bullet lists, blockquotes, [label](url) links and --- rules.
    """
    body.delete("1.0", "end")
    body.tag_configure(
        "h1", font=theme.font("display", 15, "bold"), foreground=theme.INK,
        spacing1=2 * unit, spacing3=unit)
    body.tag_configure(
        "h2", font=theme.font("display", 12, "bold"), foreground=theme.INK,
        spacing1=2 * unit, spacing3=unit // 2)
    body.tag_configure(
        "h3", font=theme.font("display", 11, "bold"), foreground=theme.INK,
        spacing1=3 * unit // 2, spacing3=unit // 2)
    body.tag_configure("bold", font=theme.font("body", 10, "bold"))
    body.tag_configure("italic", font=theme.font("body", 10, slant="italic"))
    body.tag_configure("code", font=theme.font("mono", 9), background=theme.PANEL,
                       foreground=theme.INK)
    body.tag_configure(
        "pre", font=theme.font("mono", 9), background=theme.PANEL,
        lmargin1=unit, lmargin2=unit, spacing1=unit // 2, spacing3=unit // 2)
    body.tag_configure("li", lmargin1=2 * unit, lmargin2=3 * unit, spacing3=unit // 3)
    body.tag_configure("quote", foreground=theme.INK_SOFT,
                       lmargin1=2 * unit, lmargin2=2 * unit)
    body.tag_configure("link", foreground=theme.INK, underline=True)
    body.tag_configure("muted", foreground=theme.INK_SOFT)
    body.tag_configure("hr", foreground=theme.RULE, justify="center")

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
        if embeds and stripped in embeds:
            body.window_create("end", window=embeds[stripped](body))
            body.insert("end", "\n")
            continue
        heading = _MD_HEADING.match(stripped)
        if heading:
            _insert_inline(body, heading.group(2), (f"h{min(len(heading.group(1)), 3)}",))
            body.insert("end", "\n")
            continue
        if _MD_RULE.match(stripped):
            body.insert("end", "─" * 48 + "\n", ("hr",))
            continue
        bullet = _MD_BULLET.match(stripped)
        if bullet:
            body.insert("end", "• ", ("li",))
            _insert_inline(body, bullet.group(1), ("li",))
            body.insert("end", "\n")
            continue
        if stripped.startswith(">"):
            _insert_inline(body, stripped.lstrip("> "), ("quote",))
            body.insert("end", "\n")
            continue
        _insert_inline(body, stripped)
        body.insert("end", "\n")


def _unit(widget: tk.Misc) -> int:
    """Spacing unit that tracks the font, so paddings survive any DPI scaling."""
    from tkinter import font as tkfont
    return max(6, tkfont.Font(font=theme.font("body", 10)).metrics("linespace") // 2)


class _Card(tk.Toplevel):
    """A drawn Finder window: striped title bar, close box, 1px frame. Esc closes.

    Drag the title bar to move it, exactly as a System 1 window moved - the OS chrome
    is switched off, so the bar is the only handle it has.
    """

    def __init__(self, root, title: str, width: int = 560):
        super().__init__(root)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=theme.RULE)  # 1px window frame
        self._drag_from = None
        self._width = theme.scale(width)
        self._u = _unit(self)

        self._card = tk.Frame(self, bg=theme.PAPER)
        self._card.pack(fill="both", expand=True, padx=1, pady=1)

        # overrideredirect takes the OS title bar away, which is the whole point: the
        # window wears a drawn Finder one instead, close box on the left.
        self._titlebar = theme.TitleBar(self._card, title, on_close=self.destroy)
        self._titlebar.pack(fill="x")
        self._titlebar.bind("<ButtonPress-1>", self._start_drag)
        self._titlebar.bind("<B1-Motion>", self._on_drag)

        self.bind("<Escape>", lambda _e: self.destroy())

    def _place(self, height: int | None = None) -> None:
        self.update_idletasks()
        width = min(self._width, self.winfo_screenwidth() - theme.scale(80))
        height = min(height or self.winfo_reqheight(),
                     int(self.winfo_screenheight() * 0.8))
        x = (self.winfo_screenwidth() - width) // 2
        y = max(40, (self.winfo_screenheight() - height) // 3)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _start_drag(self, event) -> None:
        self._drag_from = (event.x_root, event.y_root, self.winfo_x(), self.winfo_y())

    def _on_drag(self, event) -> None:
        if self._drag_from is None:
            return
        x0, y0, wx, wy = self._drag_from
        self.geometry(f"+{wx + event.x_root - x0}+{wy + event.y_root - y0}")


class _ProgressCard(_Card):
    """Shown while the Whisper weights come down on first use.

    Without it the app looks dead: the tray icon changes colour, but nothing explains
    why pressing the hotkey produced no text for four minutes.
    """

    def __init__(self, root, model_label: str):
        super().__init__(root, "Sprachmodell wird geladen", width=520)
        u = self._u

        body = tk.Frame(self._card, bg=theme.PAPER)
        body.pack(fill="both", expand=True, padx=2 * u, pady=u)

        tk.Label(body, bg=theme.PAPER, fg=theme.INK, justify="left", anchor="w",
                 font=theme.font("body", 10), wraplength=theme.scale(440),
                 text=f"SprachEmpfänger lädt das Modell „{model_label}“ herunter.\n"
                      "Das passiert nur dieses eine Mal - danach geht es sofort.",
                 ).pack(fill="x", pady=(0, u))

        self._bar = ttk.Progressbar(body, mode="determinate", maximum=1000)
        self._bar.pack(fill="x")
        self._detail = tk.Label(body, bg=theme.PAPER, fg=theme.INK_SOFT, anchor="w",
                                font=theme.font("mono", 9), text="verbinde…")
        self._detail.pack(fill="x", pady=(u // 2, 0))
        self._place()

    def set_progress(self, done: int, total: int) -> None:
        self._bar.configure(value=int(done * 1000 / total) if total else 0)
        self._detail.config(
            text=f"{models.size_label(done)} von {models.size_label(total)}"
                 f"   ({done * 100 // total if total else 0} %)")

    def set_note(self, text: str) -> None:
        self._detail.config(text=text)


def _claim_taskbar_identity() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SprachEmpfaenger")
    except Exception as e:
        print(f"[warn] could not set the taskbar identity: {e}")


class SettingsWindow:
    """Owns the Tk main loop. Construct on the main thread, then call run()."""

    def __init__(self, list_mics, auto_label, on_mic_change, resolve, is_busy):
        self._list_mics = list_mics
        self._auto_label = auto_label
        self._on_mic_change = on_mic_change
        self._resolve = resolve  # refreshes devices under the app's lock
        self._is_busy = is_busy
        self._progress_card = None  # the open _ProgressCard, if any
        self._show_request = threading.Event()
        self._quit_request = threading.Event()
        self._downloading = set()  # model names with a download in flight

        _claim_taskbar_identity()
        self._root = tk.Tk()
        self._root.title("SprachEmpfänger")
        self._root.protocol("WM_DELETE_WINDOW", self._hide)
        self._icon_image = None
        if paths.ICON_PATH.exists():
            try:
                self._root.iconbitmap(default=str(paths.ICON_PATH))
                self._icon_image = ImageTk.PhotoImage(
                    Image.open(paths.ICON_PATH).convert("RGBA"))
                self._root.iconphoto(True, self._icon_image)
            except Exception as e:
                print(f"[warn] could not set the window icon: {e}")
        theme.apply(self._root)  # also establishes theme.scale() for this display
        # Wide enough for the model table's four columns without a horizontal scrollbar,
        # tall enough that the How-to tab shows more than two paragraphs.
        self._root.geometry(f"{theme.scale(820)}x{theme.scale(650)}")
        self._root.minsize(theme.scale(760), theme.scale(560))
        self._u = _unit(self._root)
        self._build()
        self._root.withdraw()

    # --- construction ---------------------------------------------------------

    def _build(self) -> None:
        u = self._u
        # The Windows frame has to stay - it owns minimise and the taskbar button - but
        # everything inside it is a drawn Finder window: a black outline, a striped
        # title bar, and the close box on the left where the Mac put it.
        frame = tk.Frame(self._root, bg=theme.RULE)
        frame.pack(fill="both", expand=True, padx=u // 2, pady=u // 2)
        shell = tk.Frame(frame, bg=theme.PAPER)
        shell.pack(fill="both", expand=True, padx=1, pady=1)

        theme.TitleBar(shell, "SprachEmpfänger", on_close=self._hide).pack(fill="x")

        outer = ttk.Frame(shell, padding=(2 * u, u, 2 * u, 2 * u))
        outer.pack(fill="both", expand=True)

        ttk.Label(outer, text=theme.spaced("DIKTAT FÜR WINDOWS"),
                  style="Heading.TLabel").pack(anchor="w", pady=(0, u // 2))

        notebook = ttk.Notebook(outer)
        notebook.pack(fill="both", expand=True)
        self._build_help_tab(notebook)
        self._build_trouble_tab(notebook)
        self._build_settings_tab(notebook)
        self._build_words_tab(notebook)
        self._build_update_tab(notebook)

        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(u, 0))
        self._status = ttk.Label(footer, text="", style="Good.TLabel")
        self._status.pack(side="left")
        ttk.Button(footer, text="Schließen", command=self._hide).pack(side="right")
        ttk.Button(footer, text="Speichern", style="Accent.TButton",
                   command=self._save).pack(side="right", padx=u // 2)

    def _section(self, parent, title: str, hint: str = "",
                 expand: bool = True) -> ttk.Frame:
        """A titled block: letter-spaced heading, hairline, then a frame for the body.

        expand=False keeps a short section (a single combobox) from claiming the slack
        in the tab and leaving a hole between it and whatever follows.
        """
        u = self._u
        ttk.Label(parent, text=theme.spaced(title.upper()),
                  style="Heading.TLabel").pack(fill="x", pady=(0, 2))
        tk.Frame(parent, bg=theme.RULE, height=max(1, theme.scale(1))).pack(
            fill="x", pady=(0, u // 2))
        if hint:
            ttk.Label(parent, text=hint, style="Hint.TLabel",
                      wraplength=theme.scale(620), justify="left").pack(
                          fill="x", pady=(0, u // 2))
        frame = ttk.Frame(parent)
        frame.pack(fill="both" if expand else "x", expand=expand)
        return frame

    def _tab(self, notebook: ttk.Notebook, label: str) -> ttk.Frame:
        u = self._u
        frame = ttk.Frame(notebook, padding=(u + 4, u + 4))
        notebook.add(frame, text=label)
        return frame

    def _scrolling_tab(self, notebook: ttk.Notebook, label: str) -> ttk.Frame:
        u = self._u
        holder = ttk.Frame(notebook)
        notebook.add(holder, text=label)

        canvas = tk.Canvas(holder, bg=theme.PAPER, highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")

        frame = ttk.Frame(canvas, padding=(u + 4, u + 4))
        window = canvas.create_window(0, 0, window=frame, anchor="nw")
        frame.bind("<Configure>",
                   lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfigure(window, width=e.width))

        def wheel(event):
            if not isinstance(event.widget, ttk.Treeview):
                canvas.yview_scroll(-event.delta // 120, "units")

        canvas.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", wheel))
        canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))
        return frame

    def _build_settings_tab(self, notebook: ttk.Notebook) -> None:
        tab = self._scrolling_tab(notebook, "Einstellungen")
        self._build_mic_section(tab)
        self._build_hotkey_section(tab)
        self._build_language_section(tab)
        self._build_model_section(tab)

    def _build_mic_section(self, tab: ttk.Frame) -> None:
        u = self._u
        body = self._section(
            tab, "Mikrofon",
            "Welches Mikrofon SprachEmpfänger benutzt. „Automatisch“ nimmt das eingebaute.",
            expand=False)

        self._mic = ttk.Combobox(body, state="readonly", font=theme.font("body", 10))
        self._mic.pack(fill="x")
        self._mic.bind("<<ComboboxSelected>>", lambda _e: self._apply_mic())

        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(u, 2 * u))
        ttk.Button(buttons, text="Neu suchen", command=self._rescan).pack(side="left")

    def _key_cap(self, parent, hotkey: str) -> None:
        """Draws a hotkey as pressable-looking caps: Strg + <."""
        u = self._u
        for index, label in enumerate(hotkeys.key_labels(hotkey)):
            if index:
                tk.Label(parent, text="+", bg=theme.PAPER, fg=theme.INK_SOFT,
                         font=theme.font("body", 11)).pack(side="left", padx=u // 3)
            tk.Label(parent, text=label, bg=theme.PAPER, fg=theme.INK,
                     font=theme.font("display", 12, "bold"),
                     padx=u, pady=u // 3,
                     relief="solid", bd=1, highlightbackground=theme.INK,
                     ).pack(side="left")

    def _build_language_section(self, tab: ttk.Frame) -> None:
        u = self._u
        body = self._section(tab, "Sprache", "In welcher Sprache gesprochen wird.",
                             expand=False)
        self._language = ttk.Combobox(body, state="readonly", width=28,
                                      values=[label for label, _code in config.LANGUAGES],
                                      font=theme.font("body", 10))
        self._language.pack(anchor="w", pady=(0, u + u // 2))
        self._language.bind("<<ComboboxSelected>>", lambda _e: self._apply_language())

    def _build_model_section(self, tab: ttk.Frame) -> None:
        u = self._u
        body = self._section(
            tab, "Sprachmodell",
            "Größere Modelle verstehen mehr, brauchen aber länger und mehr Platz. "
            "Das Modell wird beim ersten Benutzen heruntergeladen.")

        columns = ("size", "speed", "disk")
        self._models = ttk.Treeview(body, columns=columns, show="tree headings",
                                    height=7, selectmode="browse")
        self._models.heading("#0", text="Modell", anchor="w")
        self._models.heading("size", text="Download", anchor="w")
        self._models.heading("speed", text="Eigenschaft", anchor="w")
        self._models.heading("disk", text="Auf dem PC", anchor="w")
        # Only the last column stretches. Give the slack to an earlier one and the
        # left-aligned "Auf dem PC" values get pushed to the far right of the table,
        # where they read as unrelated to the row they belong to.
        self._models.column("#0", width=theme.scale(210), stretch=False)
        self._models.column("size", width=theme.scale(100), stretch=False)
        self._models.column("speed", width=theme.scale(215), stretch=False)
        self._models.column("disk", width=theme.scale(110), stretch=True)
        self._models.pack(fill="both", expand=True)
        self._models.tag_configure("active", foreground=theme.INK,
                                   font=theme.font("body", 10, "bold"))
        self._models.bind("<<TreeviewSelect>>", lambda _e: self._refresh_model_buttons())

        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(u, 0))
        self._use_button = ttk.Button(buttons, text="Dieses Modell benutzen",
                                      style="Accent.TButton", command=self._use_model)
        self._use_button.pack(side="left")
        self._get_button = ttk.Button(buttons, text="Herunterladen",
                                      command=self._download_model)
        self._get_button.pack(side="left", padx=u // 2)
        self._delete_button = ttk.Button(buttons, text="Löschen",
                                         command=self._delete_model)
        self._delete_button.pack(side="left")

        self._disk_label = ttk.Label(body, text="", style="Mono.TLabel")
        self._disk_label.pack(fill="x", pady=(u, 0))
        self._model_note = ttk.Label(body, text="", style="Hint.TLabel",
                                     wraplength=theme.scale(520), justify="left")
        self._model_note.pack(fill="x")

    def _build_words_tab(self, notebook: ttk.Notebook) -> None:
        tab = self._tab(notebook, "Wörter")
        body = self._section(
            tab, "Eigene Wörter",
            "Namen und Begriffe, die SprachEmpfänger oft falsch schreibt - eines pro Zeile. "
            "Es ist ein Hinweis, keine Garantie.")
        self._terms = tk.Text(body, height=10, wrap="none", **theme.text_widget_options())
        self._terms.pack(fill="both", expand=True)

    def _build_update_tab(self, notebook: ttk.Notebook) -> None:
        u = self._u
        tab = self._tab(notebook, "Updates")
        body = self._section(
            tab, "Updates",
            "SprachEmpfänger sucht von sich aus nicht nach Updates. Hier fragt es auf "
            "Knopfdruck bei GitHub nach, ob es eine neuere Version gibt.",
            expand=False)

        self._update_page = ""
        ttk.Label(body, text=f"Installierte Version: {version.CURRENT or 'unbekannt'}"
                  ).pack(anchor="w", pady=(0, u))

        buttons = ttk.Frame(body)
        buttons.pack(fill="x")
        self._update_button = ttk.Button(buttons, text="Nach Updates suchen",
                                         command=self._look_for_update)
        self._update_button.pack(side="left")
        self._update_download = ttk.Button(buttons, text="Download-Seite öffnen",
                                           command=self._open_update_page)
        self._update_download.pack(side="left", padx=u)
        self._update_download.state(["disabled"])

        self._update_note = ttk.Label(body, style="Hint.TLabel", justify="left",
                                      wraplength=theme.scale(620), text="")
        self._update_note.pack(fill="x", pady=(u, 0))

    def _look_for_update(self) -> None:
        self._update_button.state(["disabled"])
        self._update_download.state(["disabled"])
        self._update_note.config(text="Suche…")

        def look():
            try:
                tag, page = update.latest_release()
                newer, error = update.is_newer(tag), ""
            except Exception as e:
                tag, page, newer, error = "", "", False, str(e)
            self._root.after(0, lambda: self._finish_update_check(tag, page, newer, error))

        threading.Thread(target=look, daemon=True).start()

    def _finish_update_check(self, tag: str, page: str, newer: bool, error: str) -> None:
        self._update_button.state(["!disabled"])
        self._update_page = page if newer else ""
        if error:
            self._update_note.config(text=f"Die Suche hat nicht geklappt: {error}")
        elif newer:
            self._update_note.config(
                text=f"Version {tag.lstrip('vV')} steht bereit. „Download-Seite öffnen“ "
                     f"lädt den Installer im Browser - danach einfach ausführen, die "
                     f"Einstellungen bleiben erhalten.")
            self._update_download.state(["!disabled"])
        elif tag:
            self._update_note.config(text="SprachEmpfänger ist auf dem neuesten Stand.")
        else:
            self._update_note.config(
                text="Auf GitHub ist noch keine Version veröffentlicht.")

    def _open_update_page(self) -> None:
        if self._update_page:
            webbrowser.open(self._update_page)

    def _build_help_tab(self, notebook: ttk.Notebook) -> None:
        tab = self._tab(notebook, "How to")
        self._help_body = self._scrolling_text(tab)
        self._render_help()

    def _build_trouble_tab(self, notebook: ttk.Notebook) -> None:
        tab = self._tab(notebook, "Probleme")
        body = self._scrolling_text(tab)
        _render_markdown(body, _TROUBLE.strip(), self._u)
        body.configure(state="disabled")

    def _scrolling_text(self, parent) -> "tk.Text":
        body = ttk.Frame(parent)
        body.pack(fill="both", expand=True)
        text = tk.Text(body, wrap="word", **theme.text_widget_options())
        scrollbar = ttk.Scrollbar(body, command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.bind("<Button-4>", lambda _e: text.yview_scroll(-2, "units"))
        text.bind("<Button-5>", lambda _e: text.yview_scroll(2, "units"))
        return text

    def _render_help(self) -> None:
        text = _HELP.strip().replace("{hotkey}", hotkeys.pretty())
        self._help_body.configure(state="normal")
        _render_markdown(self._help_body, text, self._u, {"{keys}": self._help_key_row})
        self._help_body.configure(state="disabled")

    def _help_key_row(self, parent) -> "tk.Frame":
        row = tk.Frame(parent, bg=theme.PAPER)
        self._key_cap(row, hotkeys.current())
        tk.Label(row, text="drücken, sprechen, noch einmal drücken.",
                 bg=theme.PAPER, fg=theme.INK,
                 font=theme.font("body", 10)).pack(side="left", padx=self._u)
        return row

    def _build_hotkey_section(self, tab: ttk.Frame) -> None:
        u = self._u
        body = self._section(
            tab, "Hotkey",
            "Die Tastenkombination, die eine Aufnahme startet und wieder beendet.",
            expand=False)

        self._hotkey_row = ttk.Frame(body)
        self._hotkey_row.pack(fill="x", pady=(u // 2, u))

        buttons = ttk.Frame(body)
        buttons.pack(fill="x")
        self._hotkey_button = ttk.Button(buttons, text="Neue Kombination aufnehmen",
                                         command=self._capture_hotkey)
        self._hotkey_button.pack(side="left")
        ttk.Button(buttons, text="Standard wiederherstellen",
                   command=self._reset_hotkey).pack(side="left", padx=u)

        self._hotkey_note = ttk.Label(body, style="Hint.TLabel", justify="left",
                                      wraplength=theme.scale(620), text="")
        self._hotkey_note.pack(fill="x", pady=(u, 0))
        self._refresh_hotkey()

    def _refresh_hotkey(self, note: str = "") -> None:
        for widget in self._hotkey_row.winfo_children():
            widget.destroy()
        self._key_cap(self._hotkey_row, hotkeys.current())
        self._hotkey_note.config(
            text=note or "Mindestens eine Zusatztaste (Strg, Alt, Umschalt) muss dabei "
                         "sein, sonst löst der Hotkey beim normalen Tippen aus. "
                         "Funktionstasten wie F9 gehen auch allein.")
        self._render_help()

    def _capture_hotkey(self) -> None:
        self._hotkey_button.state(["disabled"])
        self._hotkey_note.config(text="Drücke jetzt die gewünschte Tastenkombination.")

        def read():
            try:
                combination, error = hotkeys.read_new(), None
            except Exception as e:
                combination, error = None, str(e)
            self._root.after(0, lambda: self._finish_hotkey(combination, error))

        threading.Thread(target=read, daemon=True).start()

    def _finish_hotkey(self, combination: str | None, error: str | None) -> None:
        self._hotkey_button.state(["!disabled"])
        if error or not combination:
            self._refresh_hotkey(f"Hat nicht geklappt: {error or 'nichts erkannt'}")
            return
        if combination.strip().lower() in ("esc", "escape"):
            self._refresh_hotkey("Abgebrochen, der Hotkey bleibt wie er war.")
            return
        if not hotkeys.is_safe(combination):
            self._refresh_hotkey(
                f"„{hotkeys.pretty(combination)}“ allein würde beim Tippen "
                "auslösen - nimm Strg, Alt oder Umschalt dazu.")
            return
        try:
            hotkeys.apply(combination)
        except Exception as e:
            self._refresh_hotkey(f"„{combination}“ geht nicht: {e}")
            return
        self._refresh_hotkey(f"Gespeichert. Ab sofort startet {hotkeys.pretty()} "
                             "die Aufnahme.")

    def _reset_hotkey(self) -> None:
        try:
            hotkeys.apply(config.TOGGLE_HOTKEY)
        except Exception as e:
            self._refresh_hotkey(f"Ging nicht: {e}")
            return
        self._refresh_hotkey(f"Zurückgesetzt auf {hotkeys.pretty()}.")

    # --- cross-thread entry points -------------------------------------------

    def request_show(self) -> None:
        """Safe to call from the tray thread."""
        self._show_request.set()

    # --- download progress, driven from worker threads ------------------------

    def download_started(self, model_name: str) -> None:
        """Safe to call from any thread; opens the progress card."""
        model = models.get(model_name)
        label = model.label if model else model_name

        def run():
            if self._progress_card is None or not self._progress_card.winfo_exists():
                self._progress_card = _ProgressCard(self._root, label)
        self._root.after(0, run)

    def download_progress(self, done: int, total: int) -> None:
        """Safe to call from any thread, and called often - hence the coalescing in
        _ProgressCard rather than a new widget per update."""
        def run():
            card = self._progress_card
            if card is not None and card.winfo_exists():
                card.set_progress(done, total)
        self._root.after(0, run)

    def download_finished(self, note: str = "", error: bool = False) -> None:
        """Safe to call from any thread; closes the card, or leaves the error showing."""
        def run():
            card = self._progress_card
            if card is None or not card.winfo_exists():
                return
            if error:
                card.set_note(note)
            else:
                card.destroy()
                self._progress_card = None
            self._refresh_models()
        self._root.after(0, run)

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
        auto = f"{_AUTO_PREFIX} ({self._auto_label()})"
        self._mic["values"] = [auto] + names
        self._mic.set(selected if selected in names else auto)

        code = transcribe.language()
        self._language.set(next((label for label, c in config.LANGUAGES if c == code),
                                config.LANGUAGES[0][0]))

        self._terms.delete("1.0", "end")
        self._terms.insert("1.0", "\n".join(vocabulary.TERMS))
        self._status.config(text="")
        self._refresh_models()

    # --- microphone -----------------------------------------------------------

    def _selected_mic(self) -> str | None:
        choice = self._mic.get()
        return None if choice.startswith(_AUTO_PREFIX) else choice

    def _apply_mic(self) -> None:
        name = self._selected_mic()
        self._on_mic_change(name)
        self._status.config(text=f"Mikrofon: {name or 'automatisch'}")

    def _rescan(self) -> None:
        if self._is_busy():
            self._status.config(text="Gerade beschäftigt - Aufnahme erst beenden.")
            return
        self._resolve(None)  # also re-selects the mic from the refreshed list
        self._reload_fields()
        self._status.config(text="Neu gesucht.")

    # --- language and models --------------------------------------------------

    def _apply_language(self) -> None:
        label = self._language.get()
        code = next((c for text, c in config.LANGUAGES if text == label), "de")
        settings.set_many(language=code)
        print(f"[language] {code}")
        self._status.config(text=f"Sprache: {label}")
        self._refresh_models()

    def _selected_model(self) -> str | None:
        selection = self._models.selection()
        return selection[0] if selection else None

    def _refresh_models(self) -> None:
        """Rebuilds the model table from the catalogue plus what is on disk."""
        previous = self._selected_model()
        self._models.delete(*self._models.get_children())

        code = transcribe.language()
        on_disk = dict(models.installed())
        active = transcribe.model_size()

        for model in models.for_language(code):
            label = model.label
            if model.recommended:
                label += "  ·  empfohlen"
            if model.name == active:
                label = "▸ " + label
            size = on_disk.get(model.name)
            if model.name in self._downloading:
                disk = "lädt…"
            else:
                disk = models.size_label(size) if size else "–"
            self._models.insert(
                "", "end", iid=model.name, text=label,
                values=(model.size_label, model.speed, disk),
                tags=("active",) if model.name == active else ())

        if previous and self._models.exists(previous):
            self._models.selection_set(previous)
        elif self._models.exists(active):
            self._models.selection_set(active)

        total = models.total_size()
        count = len(on_disk)
        self._disk_label.config(
            text=f"{count} Modell{'e' if count != 1 else ''} auf dem PC"
                 f" · {models.size_label(total)} belegt"
            if count else "Noch kein Modell heruntergeladen.")
        self._refresh_model_buttons()

    def _refresh_model_buttons(self) -> None:
        name = self._selected_model()
        if name is None:
            for button in (self._use_button, self._get_button, self._delete_button):
                button.state(["disabled"])
            self._model_note.config(text="")
            return

        installed = name in dict(models.installed())
        busy = name in self._downloading
        active = name == transcribe.model_size()

        self._use_button.state(["disabled"] if active or busy else ["!disabled"])
        self._get_button.state(["disabled"] if installed or busy else ["!disabled"])
        self._delete_button.state(
            ["disabled"] if not installed or busy or active else ["!disabled"])

        model = models.get(name)
        if busy:
            note = "Wird gerade heruntergeladen…"
        elif active and installed:
            note = "Dieses Modell ist aktiv und einsatzbereit."
        elif active:
            note = ("Dieses Modell ist gewählt, aber noch nicht da - es wird beim "
                    "nächsten Diktat heruntergeladen.")
        elif installed:
            note = "Liegt auf dem PC und ist sofort einsatzbereit."
        else:
            note = (f"Noch nicht da: beim ersten Benutzen werden {model.size_label} "
                    "heruntergeladen." if model else "")
        self._model_note.config(text=note)

    def _use_model(self) -> None:
        name = self._selected_model()
        if name is None:
            return
        if self._is_busy():
            self._status.config(text="Gerade beschäftigt - Aufnahme erst beenden.")
            return
        transcribe.set_model(name)
        model = models.get(name)
        self._status.config(text=f"Modell: {model.label if model else name}")
        self._refresh_models()

    def _download_model(self) -> None:
        name = self._selected_model()
        if name is None or name in self._downloading:
            return
        self._downloading.add(name)
        self._refresh_models()
        self.download_started(name)
        threading.Thread(target=self._run_download, args=(name,), daemon=True).start()

    def _run_download(self, name: str) -> None:
        try:
            models.download(name, self.download_progress)
        except Exception as e:
            print(f"[error] download of '{name}' failed: {e}")
            self._downloading.discard(name)
            self.download_finished(f"Fehlgeschlagen: {e}", error=True)
            self._root.after(0, self._refresh_models)
            return
        self._downloading.discard(name)
        self.download_finished()
        self._root.after(0, lambda: self._status.config(text="Modell heruntergeladen."))

    def _delete_model(self) -> None:
        name = self._selected_model()
        if name is None:
            return
        model = models.get(name)
        label = model.label if model else name
        if not messagebox.askyesno(
                "Modell löschen",
                f"„{label}“ vom PC entfernen?\n\n"
                "Es kann jederzeit wieder heruntergeladen werden.",
                parent=self._root):
            return
        try:
            freed = models.delete(name)
        except Exception as e:
            self._status.config(text=f"Konnte nicht gelöscht werden: {e}")
            return
        self._status.config(text=f"Gelöscht - {models.size_label(freed)} frei.")
        self._refresh_models()

    # --- saving ---------------------------------------------------------------

    def _save(self) -> None:
        terms = [line.strip() for line in self._terms.get("1.0", "end").splitlines()
                 if line.strip()]
        vocabulary.save(terms)
        self._on_mic_change(self._selected_mic())
        self._apply_language()
        self._status.config(text="Gespeichert.")
