"""The original Macintosh Finder look: 1-bit black on white, Chicago, square corners.

The System 1 Finder had exactly three tones - white, black, and a 50 % checkerboard
dither that the eye reads as grey - and one typeface for every control. Everything here
follows from that: no gradients, no colour, no rounded shading, hairlines always black,
and selection drawn by inverting a region rather than tinting it.

Tk's native themes (vista, xpnative) draw widgets with the OS's own art, which ignores
any background colour you set - that is why an unstyled Tk app looks like Windows 95 no
matter what you do to it. "clam" is the one built-in theme that honours colours on
buttons, tabs and scrollbars, so everything here is configured on top of it.

Colours and fonts are plain module constants; call apply(root) once, after the Tk root
exists and before building widgets.
"""

import tkinter as tk
from tkinter import font as tkfont, ttk

# --- palette ---------------------------------------------------------------------
# Three tones, and the greys stand in for dither patterns rather than being colours in
# their own right: GRAY is the 50 % checkerboard, GRAY_LIGHT the 25 % one. Anything
# warmer or cooler than neutral immediately stops reading as a 1984 screen.
WHITE = "#ffffff"
BLACK = "#000000"
GRAY = "#808080"        # 50 % dither: secondary text, disabled, stripes
GRAY_LIGHT = "#d6d6d6"  # 25 % dither: window furniture, troughs, inactive tabs

# Roles. Several resolve to the same tone on purpose - the Finder had no colour to
# spare, so emphasis is carried by weight, inversion and rules instead.
PAPER = WHITE        # window and dialog background
PANEL = GRAY_LIGHT   # furniture: tab strip, scrollbar troughs, headings
FIELD = WHITE        # anything typed into or scrolled through
INK = BLACK          # all text, all borders
INK_SOFT = GRAY      # secondary text, hints, disabled
RULE = BLACK         # hairlines: always black, always 1px
HILITE = BLACK       # selection fill (the region is inverted...)
HILITE_TEXT = WHITE  # ...so the text on it goes white

# --- fonts -----------------------------------------------------------------------
# Fallback chains, resolved against the fonts actually installed. Chicago and Geneva
# ship with no version of Windows, so these chains exist to degrade in the right
# direction: a squarish, tightly fitted sans, never Tk's default serif-ish stack.
# Chicago is the UI voice (titles, buttons, tabs), Geneva the text voice.
_CHAINS = {
    "display": ("Chicago", "ChiKareGo2", "Charcoal", "Geneva", "Tahoma", "Verdana"),
    "body": ("Geneva", "Verdana", "Tahoma", "Segoe UI"),
    "mono": ("Monaco", "Consolas", "Courier New"),
}

_resolved: dict[str, str] = {}


def _resolve(role: str) -> str:
    """The first family in the chain that is actually installed."""
    if role not in _resolved:
        try:
            available = {name.lower() for name in tkfont.families()}
        except Exception:
            available = set()
        chain = _CHAINS[role]
        _resolved[role] = next(
            (family for family in chain if family.lower() in available), chain[-1])
    return _resolved[role]


def font(role: str = "body", size: int = 10, weight: str = "normal",
         slant: str = "roman") -> tuple:
    """A Tk font spec for one of the roles in _CHAINS. Needs a Tk root to exist."""
    return (_resolve(role), size, weight, slant) if slant != "roman" \
        else (_resolve(role), size, weight)


# --- DPI --------------------------------------------------------------------------
# main.py marks the process per-monitor DPI aware, which stops Windows from scaling the
# window for us. Tk reads the real DPI and sizes *fonts* correctly by itself (a 10pt
# font is 24px at 144 DPI), but every dimension given in pixels - window geometry, a
# Treeview's rowheight, a wraplength - stays at 1x and ends up cramped around text that
# is 1.5x. So pixel dimensions go through scale().
_scale = 1.0


def scale(pixels: float) -> int:
    """A pixel dimension corrected for the display's DPI. Valid after apply()."""
    return int(round(pixels * _scale))


def spaced(text: str) -> str:
    """Letter-spaced text, for small-caps-style section headings.

    Tk has no tracking control, so the spacing is faked with thin spaces. Only worth it
    on short all-caps labels; on a sentence it just looks broken.
    """
    return " ".join(text)


# --- the striped title bar ---------------------------------------------------------

class TitleBar(tk.Canvas):
    """A Finder title bar: six horizontal rules, a close box, a centred title.

    The stripes are the most recognisable thing about a pre-OS X window and nothing in
    Tk draws them, so this is a Canvas that redraws itself on <Configure> - which is
    also what keeps the centred title centred when the window is resized.

    Leaving out on_close leaves out the close box, which is how the Finder drew a
    window that could not be closed.
    """

    _STRIPES = 6

    def __init__(self, parent, text: str, on_close=None, **kwargs):
        self._height = scale(22)
        super().__init__(parent, height=self._height, bd=0, highlightthickness=0,
                         bg=PAPER, **kwargs)
        self._text = text
        self._on_close = on_close
        self._font = font("display", 10, "bold")
        self.bind("<Configure>", lambda _e: self._redraw())
        if on_close is not None:
            self.tag_bind("close", "<Button-1>", self._click_close)

    def set_title(self, text: str) -> None:
        self._text = text
        self._redraw()

    def _click_close(self, _event) -> None:
        # The Finder filled the close box while the mouse was held down in it. Here the
        # window usually goes away immediately so the fill is only a flicker, but it
        # costs nothing and in the one case where it shows (a slow destroy) it is right.
        self.itemconfigure("close_fill", fill=INK)
        self.update_idletasks()
        self._on_close()

    def _redraw(self) -> None:
        self.delete("all")
        width, height = self.winfo_width(), self._height
        if width <= 1:  # before the first <Configure> there is nothing to lay out
            return
        pad = scale(5)

        # Stripes across the full width first, then white patches punched out for the
        # close box and the title, then the furniture on top: canvas stacking order
        # does the masking a 1-bit screen did with a fill pattern.
        gap = max(2, scale(2))
        top = (height - (self._STRIPES - 1) * gap) // 2
        for i in range(self._STRIPES):
            y = top + i * gap
            self.create_line(pad, y, width - pad, y, fill=INK)

        box = height - 2 * scale(6)
        if self._on_close is not None:
            x0, y0 = pad + scale(2), (height - box) // 2
            self.create_rectangle(x0 - scale(3), 0, x0 + box + scale(3), height,
                                  fill=PAPER, outline="")
            self.create_rectangle(x0, y0, x0 + box, y0 + box, fill=PAPER,
                                  outline=INK, tags=("close", "close_fill"))

        if self._text:
            label = self.create_text(width // 2, height // 2, text=self._text,
                                     fill=INK, font=self._font)
            x0, _y0, x1, _y1 = self.bbox(label)
            self.create_rectangle(x0 - pad, 0, x1 + pad, height, fill=PAPER, outline="")
            self.tag_raise(label)

        # The bar sits inside the window frame, so it owns only its own bottom rule.
        self.create_line(0, height - 1, width, height - 1, fill=RULE)


def push_button(parent, text: str, command, default: bool = False) -> tk.Label:
    """A Finder push button, for the cards ttk's TButton cannot be used inside.

    Click feedback is inversion, not a hover tint: on a 1-bit screen that was the only
    feedback there was, and it is also the only one that stays in the style. default
    draws the heavier outline the Return key's button wore.
    """
    button = tk.Label(parent, text=text, bg=PAPER, fg=INK,
                      font=font("display", 10, "bold"),
                      padx=scale(12), pady=scale(3), bd=0,
                      highlightthickness=3 if default else 1,
                      highlightbackground=RULE, highlightcolor=RULE)

    def press(_event) -> None:
        button.configure(bg=INK, fg=HILITE_TEXT)

    def release(event) -> None:
        button.configure(bg=PAPER, fg=INK)
        # Releasing outside the button cancels it, the way a Mac button did.
        if 0 <= event.x < button.winfo_width() and 0 <= event.y < button.winfo_height():
            command()

    button.bind("<ButtonPress-1>", press)
    button.bind("<ButtonRelease-1>", release)
    return button


def scrollbar_options() -> dict:
    """Keyword arguments for a plain tk.Scrollbar, to match the ttk one."""
    return {
        "bg": PAPER,
        "activebackground": PAPER,
        "troughcolor": PANEL,
        "highlightthickness": 0,
        "bd": 1,
        "relief": "solid",
        "width": scale(14),
    }


# --- ttk styling -----------------------------------------------------------------

def apply(root: tk.Misc) -> ttk.Style:
    """Points every ttk widget class at the palette. Call once, after the root exists."""
    global _scale
    try:
        _scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
    except Exception:
        _scale = 1.0

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass  # a Tk without clam: colours below still land where they can

    root.configure(bg=PAPER)
    body = font("body", 10)
    chicago = font("display", 10, "bold")

    # Every border is one black hairline. lightcolor and darkcolor are what clam uses
    # for its bevels; leaving them light and dark is what makes a widget look embossed,
    # so both go black and the bevel collapses into a plain box.
    style.configure(".", background=PAPER, foreground=INK, font=body,
                    fieldbackground=FIELD, bordercolor=RULE,
                    lightcolor=RULE, darkcolor=RULE, focuscolor=INK,
                    troughcolor=PANEL, relief="flat", borderwidth=0)

    style.configure("TFrame", background=PAPER)
    style.configure("Panel.TFrame", background=PANEL, relief="flat")

    style.configure("TLabel", background=PAPER, foreground=INK, font=body,
                    borderwidth=0, relief="flat")
    style.configure("Heading.TLabel", foreground=INK, font=font("display", 9, "bold"))
    style.configure("Title.TLabel", foreground=INK, font=font("display", 15, "bold"))
    style.configure("Hint.TLabel", foreground=INK_SOFT, font=font("body", 9))
    style.configure("Mono.TLabel", foreground=INK_SOFT, font=font("mono", 9))
    style.configure("Good.TLabel", foreground=INK_SOFT, font=font("body", 9))
    # No red to warn with, so a problem is said in the UI face instead of the text one.
    style.configure("Bad.TLabel", foreground=INK, font=font("display", 9, "bold"))

    # Push buttons: white fill, one black rule, Chicago caps. Pressing inverts the whole
    # button, which is what the Mac did and reads better than any hover tint - so
    # "active" deliberately changes nothing at all.
    style.configure("TButton", background=PAPER, foreground=INK,
                    bordercolor=RULE, lightcolor=RULE, darkcolor=RULE,
                    relief="solid", borderwidth=1, focusthickness=0,
                    padding=(12, 4), font=chicago, anchor="center")
    style.map("TButton",
              background=[("pressed", INK), ("disabled", PAPER)],
              foreground=[("pressed", HILITE_TEXT), ("disabled", INK_SOFT)])

    # The default button wore a heavier outline so you could see what Return would hit.
    style.configure("Accent.TButton", relief="solid", borderwidth=3, padding=(10, 2))
    style.map("Accent.TButton",
              background=[("pressed", INK), ("disabled", PAPER)],
              foreground=[("pressed", HILITE_TEXT), ("disabled", INK_SOFT)])

    style.configure("TCombobox", arrowcolor=INK, bordercolor=RULE,
                    fieldbackground=FIELD, background=PANEL,
                    selectbackground=HILITE, selectforeground=HILITE_TEXT,
                    lightcolor=RULE, darkcolor=RULE, arrowsize=scale(14),
                    relief="solid", borderwidth=1, padding=(6, 3))
    style.map("TCombobox",
              fieldbackground=[("readonly", FIELD)],
              background=[("pressed", INK)],
              arrowcolor=[("pressed", HILITE_TEXT)])
    # The dropdown list is a Tk (not ttk) listbox owned by Tk's option database.
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    root.option_add("*TCombobox*Listbox.selectBackground", HILITE)
    root.option_add("*TCombobox*Listbox.selectForeground", HILITE_TEXT)
    root.option_add("*TCombobox*Listbox.font", body)

    # Tabs as the Finder would have cut them: the selected one is white and joins the
    # page below it, the rest stay dithered grey.
    style.configure("TNotebook", background=PAPER, bordercolor=RULE, borderwidth=1,
                    tabmargins=(scale(6), scale(4), 0, 0))
    style.configure("TNotebook.Tab", background=PANEL, foreground=INK,
                    bordercolor=RULE, lightcolor=RULE, darkcolor=RULE,
                    relief="solid", borderwidth=1, padding=(14, 4), font=chicago)
    style.map("TNotebook.Tab",
              background=[("selected", PAPER)],
              foreground=[("selected", INK), ("!selected", INK_SOFT)],
              expand=[("selected", (0, 0, 0, 1))])

    style.configure("Treeview", background=FIELD, fieldbackground=FIELD,
                    foreground=INK, bordercolor=RULE, relief="solid", borderwidth=1,
                    rowheight=scale(22), font=body)
    style.configure("Treeview.Heading", background=PANEL, foreground=INK,
                    relief="solid", borderwidth=1, bordercolor=RULE,
                    lightcolor=RULE, darkcolor=RULE,
                    font=font("display", 9, "bold"), padding=(6, 4))
    style.map("Treeview.Heading", background=[("active", PANEL)])
    style.map("Treeview",
              background=[("selected", HILITE)],
              foreground=[("selected", HILITE_TEXT)])

    style.configure("TSeparator", background=RULE)
    # Scrollbars: a dithered trough, a white thumb boxed in black, black arrows.
    style.configure("TScrollbar", background=PAPER, troughcolor=PANEL,
                    bordercolor=RULE, lightcolor=RULE, darkcolor=RULE,
                    arrowcolor=INK, relief="solid", borderwidth=1,
                    width=scale(15), arrowsize=scale(13))
    style.map("TScrollbar",
              background=[("pressed", INK), ("disabled", PANEL)],
              arrowcolor=[("pressed", HILITE_TEXT)])

    # A progress bar was a black bar filling a boxed white trough - no shading at all.
    style.configure("TProgressbar", background=INK, troughcolor=FIELD,
                    bordercolor=RULE, lightcolor=INK, darkcolor=INK,
                    relief="solid", borderwidth=1, thickness=scale(14))

    style.configure("TEntry", fieldbackground=FIELD, foreground=INK,
                    bordercolor=RULE, lightcolor=RULE, darkcolor=RULE,
                    insertcolor=INK, relief="solid", borderwidth=1, padding=(5, 3),
                    selectbackground=HILITE, selectforeground=HILITE_TEXT)

    style.configure("TCheckbutton", background=PAPER, foreground=INK, font=body,
                    indicatorbackground=FIELD, indicatorforeground=INK,
                    bordercolor=RULE, lightcolor=RULE, darkcolor=RULE,
                    indicatorrelief="flat", focusthickness=0)
    style.map("TCheckbutton",
              indicatorbackground=[("pressed", PANEL), ("disabled", PANEL)])

    return style


def text_widget_options() -> dict:
    """Keyword arguments that make a plain tk.Text match the theme.

    tk.Text is not a ttk widget, so it takes no style - every instance has to be dressed
    by hand, and doing it in one place keeps the two text areas consistent.
    """
    return {
        "background": FIELD,
        "foreground": INK,
        "insertbackground": INK,
        "selectbackground": HILITE,
        "selectforeground": HILITE_TEXT,
        "relief": "flat",
        "borderwidth": 0,
        "highlightthickness": 1,
        "highlightbackground": RULE,
        "highlightcolor": RULE,
        "padx": scale(8),
        "pady": scale(6),
        "font": font("body", 10),
    }
