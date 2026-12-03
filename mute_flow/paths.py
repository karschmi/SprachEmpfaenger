"""Where the app reads and writes files.

A PyInstaller build unpacks itself into a temp directory that is deleted on exit, so
__file__ is no longer a place anything can be kept - settings and logs go next to the
.exe instead. Running from source, that is still the repo root, so both layouts put
settings.json in the same relative spot.
"""

import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)

DATA_DIR = (
    Path(sys.executable).resolve().parent
    if FROZEN
    else Path(__file__).resolve().parent.parent
)
