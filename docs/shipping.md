# Shipping

One delivery path: `SE-Setup.exe` goes onto a GitHub release, and people download it
from that link and run it.

## 1. Version

`VERSION` in the repo root is the single source of truth: `se/version.py` reads it at
runtime, `installer/SE.iss` at build time, `se/update.py` compares it against the newest
GitHub tag. Bump it before building. Numbers only, no `v`.

## 2. Build

Once per machine: `winget install JRSoftware.InnoSetup`, `py -m venv .venv`.

```powershell
.\build.ps1          # -SkipDeps, -SkipInstaller
```

pip → PyInstaller (`dist\SE\`) → Inno Setup (`installer\Output\SE-Setup.exe`, ~70 MB).
Quit a running `SE.exe` from the tray first, or PyInstaller dies with "Access is denied".

## 3. Publish the release

```powershell
git tag v1.2.0
git push origin main --tags
gh release create v1.2.0 "installer\Output\SE-Setup.exe" --title "SprachEmpfänger 1.2.0" --notes "..."
```

Or in the browser: *Releases → Draft a new release*, pick the tag, attach
`SE-Setup.exe`, publish.

What the update check in `se/update.py` needs: tag `vX.Y.Z` matching `VERSION`, no draft
and no pre-release (`releases/latest` ignores both), and `SE-Setup.exe` attached as the
asset. The app never downloads anything itself - **Updates → Nach Updates suchen** only
opens the release page, and the user runs the setup.

## 4. What the user does

Download `SE-Setup.exe` from the release page, run it. No Python, no admin rights, no UAC
prompt; it installs per user into `%LOCALAPPDATA%\Programs\SprachEmpfaenger`. A new
version is the same download over the top - settings and models sit in
`%LOCALAPPDATA%\SprachEmpfaenger` and survive.

Two things worth putting in the release notes:

- **SmartScreen** shows *"Der Computer wurde durch Windows geschützt"* - the installer is
  unsigned. Way through: **Weitere Informationen → Trotzdem ausführen**.
- **The first hotkey press downloads the model** (1.5 GB for `medium`), so it needs the
  network once. Offline afterwards.
