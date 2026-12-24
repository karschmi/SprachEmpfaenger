"""Where the app reads and writes files.

A PyInstaller build unpacks itself into a temp directory that is deleted on exit, so
__file__ is no longer a place anything can be kept. Nor is the directory the .exe sits
in: the installer puts that under %LOCALAPPDATA%\\Programs, and a per-machine install
would put it in Program Files, where a normal user cannot write - settings would fail to
save with nothing but a line in a log nobody reads.

So the frozen app keeps its data in %LOCALAPPDATA%\\SprachEmpfaenger. Running from
source, it stays the repo root, so a checkout and an install never share settings or
models.

The app has been renamed twice (MuteFlow, then Fernschreibapparat), and each name had
its own folder under %LOCALAPPDATA%; _migrate_data_dir_from_older_names() carries the
newest of those over once, weights included. Folder names stay ASCII throughout - the
umlaut in "SprachEmpfänger" belongs in the interface, not in a path.
"""

import os
import shutil
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)

if FROZEN:
    _base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    DATA_DIR = Path(_base) / "SprachEmpfaenger"
else:
    DATA_DIR = Path(__file__).resolve().parent.parent

# Whisper weights. Passed explicitly as cache_dir/download_root everywhere instead of
# relying on the ambient Hugging Face cache, so "models on disk" means this one folder -
# which is what the settings window counts and what the uninstaller offers to delete.
MODELS_DIR = DATA_DIR / "models"

RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
ICON_PATH = RESOURCE_DIR / "assets" / "se.ico"

DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)

# Anything that reaches huggingface_hub without an explicit cache_dir still lands inside
# our own tree rather than in the user's shared ~/.cache/huggingface.
os.environ.setdefault("HF_HOME", str(DATA_DIR / "hf"))

# Symlinks need Developer Mode or admin on Windows, and we have neither. The cache falls
# back to plain copies by itself; without this the user's log fills with a 200-word
# warning about it on every single download.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


# Previous names of the app, newest first: an install that skipped a rename is carried
# over from whichever folder it actually left behind.
_OLDER_DATA_DIRS = ("Fernschreibapparat", "MuteFlow")


def _migrate_data_dir_from_older_names() -> None:
    """Moves the data left behind by a previous name into DATA_DIR - once.

    Frozen builds only: a source checkout keeps its data in the repo root, which the
    rename of the checkout folder carried along by itself. A rename rather than a copy,
    because the Whisper weights in there run to several hundred megabytes - renaming
    within one drive is instant, and a failed one leaves the old folder untouched.
    """
    if not FROZEN:
        return
    old = next((d for d in (DATA_DIR.parent / name for name in _OLDER_DATA_DIRS)
                if d.is_dir() and d != DATA_DIR), None)
    if old is None:
        return
    try:
        # DATA_DIR was created empty a few lines above, so it is in the way of a rename.
        if not any(DATA_DIR.iterdir()):
            DATA_DIR.rmdir()
            old.rename(DATA_DIR)
            print(f"[migrate] carried over everything from {old}")
        else:
            for item in old.iterdir():  # already in use: take only what is missing
                target = DATA_DIR / item.name
                if not target.exists():
                    item.rename(target)
            print(f"[migrate] carried over the missing parts of {old}")
    except Exception as e:
        print(f"[warn] could not migrate {old}: {e}")
    finally:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        MODELS_DIR.mkdir(parents=True, exist_ok=True)


def _migrate_settings_from_exe_dir() -> None:
    """Moves a settings.json left next to the .exe by an older build into DATA_DIR.

    Earlier versions kept settings beside the executable. Without this, upgrading looks
    like a factory reset: the mic choice and vocabulary are still on disk, just somewhere
    the app no longer reads.
    """
    if not FROZEN:
        return
    old = Path(sys.executable).resolve().parent / "settings.json"
    new = DATA_DIR / "settings.json"
    if old.exists() and not new.exists():
        try:
            shutil.copy2(old, new)
            print(f"[migrate] carried over settings from {old}")
        except Exception as e:
            print(f"[warn] could not migrate {old}: {e}")


_migrate_data_dir_from_older_names()
_migrate_settings_from_exe_dir()
