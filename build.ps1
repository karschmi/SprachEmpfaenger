<#
.SYNOPSIS
    Builds SprachEmpfaenger into installer\Output\SE-Setup.exe.

.DESCRIPTION
    Three stages: install dependencies, freeze with PyInstaller, wrap with Inno Setup.
    Run it from the repo root with the venv already created.

.PARAMETER SkipDeps
    Skip the pip install step (faster when nothing in requirements.txt changed).

.PARAMETER SkipInstaller
    Stop after dist\SE\, without building the setup .exe.

.EXAMPLE
    .\build.ps1
    .\build.ps1 -SkipDeps
#>
[CmdletBinding()]
param(
    [switch]$SkipDeps,
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "No virtualenv at .venv. Create one first: py -m venv .venv"
}

# A running SE.exe holds its own files open and PyInstaller fails halfway through
# with a bare "Access is denied". Say so up front instead.
$running = Get-Process -Name "SE" -ErrorAction SilentlyContinue
if ($running) {
    throw "SE.exe is running (PID $($running.Id -join ', ')). Quit it from the tray first."
}

if (-not $SkipDeps) {
    Write-Host "`n=== Dependencies ===" -ForegroundColor Cyan
    & $python -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "pip self-upgrade failed" }
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "pip install -r requirements.txt failed" }
    & $python -m pip install pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "pip install pyinstaller failed" }
}

Write-Host "`n=== Freezing (PyInstaller) ===" -ForegroundColor Cyan
& $python -m PyInstaller --noconfirm --clean SE.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$exe = "dist\SE\SE.exe"
if (-not (Test-Path $exe)) { throw "Expected $exe, but it was not produced." }
$bundleMb = [math]::Round((Get-ChildItem "dist\SE" -Recurse -File |
    Measure-Object -Sum Length).Sum / 1MB, 0)
Write-Host "Bundle: dist\SE\  ($bundleMb MB)" -ForegroundColor Green

# The developer's own settings must never ship: they carry a personal mic name,
# vocabulary and possibly a Mistral API key. The .iss excludes it too; this is a
# belt-and-braces check, because the consequence of getting it wrong is a leaked key.
$stray = "dist\SE\settings.json"
if (Test-Path $stray) {
    Remove-Item $stray -Force
    Write-Host "Removed a stray settings.json from the bundle." -ForegroundColor Yellow
}

if ($SkipInstaller) {
    Write-Host "`nSkipping the installer (-SkipInstaller)." -ForegroundColor Yellow
    exit 0
}

Write-Host "`n=== Installer (Inno Setup) ===" -ForegroundColor Cyan
# Inno Setup lands in different places depending on how it was installed: winget does a
# per-user install under %LOCALAPPDATA%\Programs, the downloaded installer defaults to
# Program Files (x86), and a portable copy may only be on PATH.
$isccCandidates = @(
    (Get-Command ISCC.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)
$iscc = $isccCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

if (-not $iscc) {
    throw "Inno Setup not found. Install it once with:  winget install JRSoftware.InnoSetup"
}
Write-Host "Using $iscc"

& $iscc "installer\SE.iss"
if ($LASTEXITCODE -ne 0) { throw "ISCC failed" }

$setup = "installer\Output\SE-Setup.exe"
if (-not (Test-Path $setup)) { throw "Expected $setup, but it was not produced." }
$setupMb = [math]::Round((Get-Item $setup).Length / 1MB, 0)

Write-Host "`n=== Done ===" -ForegroundColor Green
Write-Host "  $((Get-Item $setup).FullName)"
Write-Host "  $setupMb MB"
Write-Host ""
Write-Host "Note: the installer is unsigned, so SmartScreen will show" -ForegroundColor Yellow
Write-Host "'Der Computer wurde durch Windows geschuetzt' on first run." -ForegroundColor Yellow
Write-Host "Click 'Weitere Informationen' then 'Trotzdem ausfuehren'." -ForegroundColor Yellow
