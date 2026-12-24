from se.paths import RESOURCE_DIR


def _read_version_file() -> str:
    try:
        return (RESOURCE_DIR / "VERSION").read_text(encoding="utf-8-sig").strip()
    except Exception as e:
        print(f"[warn] could not read VERSION: {e}")
        return ""


CURRENT = _read_version_file()
