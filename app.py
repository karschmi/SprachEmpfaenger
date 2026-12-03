"""Launcher for the windowed builds - the .exe and MuteFlow.bat.

Neither has a console, so sys.stdout and sys.stderr are None and the app's prints would
raise AttributeError somewhere nobody can see. Point them at a log file next to the
executable first, then hand over to main().

Running `python -m mute_flow.main` in a terminal still prints to that terminal.
"""

import sys

from mute_flow.paths import DATA_DIR

if sys.stdout is None or sys.stderr is None:
    # line-buffered, so the log is readable while the app is still running
    _log = open(DATA_DIR / "mute_flow.log", "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log

from mute_flow.main import main  # noqa: E402  - needs a working stdout to import

if __name__ == "__main__":
    main()
