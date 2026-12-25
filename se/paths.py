import os
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = DATA_DIR / "models"
RESOURCE_DIR = DATA_DIR
ICON_PATH = RESOURCE_DIR / "assets" / "se.ico"

DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)

os.environ.setdefault("HF_HOME", str(DATA_DIR / "hf"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
