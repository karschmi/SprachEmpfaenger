[CmdletBinding()]
param(
    [switch]$SkipDeps,
    [switch]$SkipZip
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPython = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "No virtualenv at .venv. Create one first: py -m venv .venv"
}

$venvConfig = Get-Content ".\.venv\pyvenv.cfg"
$baseHomeLine = $venvConfig | Where-Object { $_ -match '^\s*home\s*=' } | Select-Object -First 1
if (-not $baseHomeLine) {
    throw "Could not read 'home =' from .venv\pyvenv.cfg"
}
$basePythonDir = ($baseHomeLine -replace '^\s*home\s*=\s*', '').Trim()
if (-not (Test-Path (Join-Path $basePythonDir "pythonw.exe"))) {
    throw "Base Python has no pythonw.exe at $basePythonDir"
}

$appName = "SprachEmpfaenger"
$version = (Get-Content ".\VERSION" -Raw).Trim()
$stageDir = Join-Path "dist" $appName
$zipPath = Join-Path "dist" "$appName-v$version.zip"
$installHelper = Join-Path "dist" "Installieren.cmd"

if (Test-Path $stageDir) {
    try {
        Remove-Item $stageDir -Recurse -Force
    } catch {
        throw "Could not clear $stageDir. A bundled $appName may still be running; quit it from the tray first. ($_)"
    }
}
New-Item -ItemType Directory -Path $stageDir -Force | Out-Null

if (-not $SkipDeps) {
    Write-Host "`n=== Dependencies ===" -ForegroundColor Cyan
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "pip self-upgrade failed" }
    & $venvPython -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "pip install -r requirements.txt failed" }
}

function Invoke-Robocopy {
    param([string]$Source, [string]$Destination, [string[]]$ExtraArgs)
    $arguments = @($Source, $Destination, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/R:1", "/W:1") + $ExtraArgs
    & robocopy @arguments | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy $Source -> $Destination failed with code $LASTEXITCODE" }
    $global:LASTEXITCODE = 0
}

Write-Host "`n=== Copying signed Python runtime ===" -ForegroundColor Cyan
Write-Host "From $basePythonDir"
Invoke-Robocopy -Source $basePythonDir -Destination $stageDir -ExtraArgs @("/XD", "__pycache__", "test", "Tools", "Doc", "Scripts")

Write-Host "`n=== Overlaying project dependencies ===" -ForegroundColor Cyan
Invoke-Robocopy -Source ".\.venv\Lib\site-packages" -Destination (Join-Path $stageDir "Lib\site-packages") -ExtraArgs @("/XD", "__pycache__")

Write-Host "`n=== Copying application code ===" -ForegroundColor Cyan
Invoke-Robocopy -Source ".\se" -Destination (Join-Path $stageDir "se") -ExtraArgs @("/XD", "__pycache__")
Invoke-Robocopy -Source ".\assets" -Destination (Join-Path $stageDir "assets") -ExtraArgs @()
Copy-Item ".\app.py" $stageDir -Force
Copy-Item ".\VERSION" $stageDir -Force

$straySettings = Join-Path $stageDir "settings.json"
if (Test-Path $straySettings) {
    Remove-Item $straySettings -Force
    Write-Host "Removed a stray settings.json from the bundle." -ForegroundColor Yellow
}

Write-Host "`n=== Pruning build-only and redundant files ===" -ForegroundColor Cyan
$sitePackages = Join-Path $stageDir "Lib\site-packages"
$beforeCount = (Get-ChildItem $stageDir -Recurse -File).Count
foreach ($name in @("pip", "PyInstaller", "_pyinstaller_hooks_contrib", "altgraph", "macholib")) {
    $target = Join-Path $sitePackages $name
    if (Test-Path $target) { Remove-Item $target -Recurse -Force }
}
$pefileModule = Join-Path $sitePackages "pefile.py"
if (Test-Path $pefileModule) { Remove-Item $pefileModule -Force }
Get-ChildItem $sitePackages -Directory -Filter "*.dist-info" |
    Where-Object { $_.Name -match '^(pip|pyinstaller|altgraph|pefile|macholib)' } |
    Remove-Item -Recurse -Force
Get-ChildItem $stageDir -Directory -Recurse -Filter "__pycache__" -ErrorAction SilentlyContinue |
    Sort-Object { $_.FullName.Length } -Descending | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem $sitePackages -Directory -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -eq "tests" -or $_.Name -eq "test" } |
    Sort-Object { $_.FullName.Length } -Descending | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
$afterCount = (Get-ChildItem $stageDir -Recurse -File).Count
Write-Host "Pruned $($beforeCount - $afterCount) files ($beforeCount -> $afterCount)." -ForegroundColor Green

$launcher = @"
@echo off
start "" "%~dp0pythonw.exe" "%~dp0app.py"
"@
Set-Content -Path (Join-Path $stageDir "$appName.cmd") -Value $launcher -Encoding ascii

$bundleMb = [math]::Round((Get-ChildItem $stageDir -Recurse -File | Measure-Object -Sum Length).Sum / 1MB, 0)
Write-Host "`nBundle: $stageDir  ($bundleMb MB, $afterCount files)" -ForegroundColor Green

if ($SkipZip) {
    Write-Host "`nSkipping the archive (-SkipZip)." -ForegroundColor Yellow
    exit 0
}

Write-Host "`n=== Archiving ===" -ForegroundColor Cyan
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path $stageDir -DestinationPath $zipPath
$zipMb = [math]::Round((Get-Item $zipPath).Length / 1MB, 0)
$sha256 = (Get-FileHash $zipPath -Algorithm SHA256).Hash

$installScript = @'
@echo off
setlocal
cd /d "%~dp0"

set "archive="
for %%f in ("SprachEmpfaenger-v*.zip") do set "archive=%%f"
if not defined archive (
    echo Keine SprachEmpfaenger-ZIP in diesem Ordner gefunden.
    echo Lege Installieren.cmd in denselben Ordner wie die heruntergeladene ZIP.
    echo.
    pause
    exit /b 1
)

where tar >nul 2>nul
if errorlevel 1 (
    echo Dieses Hilfsprogramm braucht Windows 10 oder 11 ^(tar fehlt^).
    echo.
    pause
    exit /b 1
)

set "programsDir="
for /f "delims=" %%p in ('powershell -NoProfile -STA -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.Windows.Forms; $def=Join-Path $env:LOCALAPPDATA 'Programs'; if(-not (Test-Path $def)){$null=New-Item -ItemType Directory -Path $def -Force}; $d=New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description='Wo soll SprachEmpfaenger gespeichert werden? Dort wird ein Unterordner SprachEmpfaenger angelegt.'; $d.ShowNewFolderButton=$true; $d.SelectedPath=$def; if($d.ShowDialog() -eq 'OK'){Write-Output $d.SelectedPath}else{Write-Output $def}"') do set "programsDir=%%p"
if not defined programsDir set "programsDir=%LOCALAPPDATA%\Programs"
if "%programsDir:~-1%"=="\" set "programsDir=%programsDir:~0,-1%"
set "installDir=%programsDir%\SprachEmpfaenger"
if not exist "%installDir%" mkdir "%installDir%"

echo Installiere nach "%installDir%" ...
tar -xf "%archive%" -C "%installDir%" --strip-components=1
if errorlevel 1 (
    echo Installation fehlgeschlagen. Moegliche Gruende:
    echo  - Zielordner nicht beschreibbar, z.B. "Program Files" - waehle einen normalen Ordner.
    echo  - Zu wenig freier Speicher auf dem Laufwerk.
    echo  - SprachEmpfaenger laeuft noch - ueber das Tray-Symbol beenden.
    echo.
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=New-Object -ComObject WScript.Shell; foreach($dir in @([Environment]::GetFolderPath('Desktop'),(Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))){ $l=$s.CreateShortcut((Join-Path $dir 'SprachEmpfaenger.lnk')); $l.TargetPath='%installDir%\pythonw.exe'; $l.Arguments='app.py'; $l.WorkingDirectory='%installDir%'; $l.IconLocation='%installDir%\assets\se.ico'; $l.Save() }"

echo.
echo Fertig. SprachEmpfaenger liegt jetzt auf dem Desktop und im Startmenue.
echo Ich starte es einmal fuer dich.
start "" "%installDir%\pythonw.exe" "%installDir%\app.py"
'@
Set-Content -Path $installHelper -Value $installScript -Encoding ascii

Write-Host "`n=== Done ===" -ForegroundColor Green
Write-Host "  $((Get-Item $zipPath).FullName)  ($zipMb MB)"
Write-Host "  $((Get-Item $installHelper).FullName)"
Write-Host "  SHA256 $sha256"
Write-Host ""
Write-Host "Upload BOTH files as release assets, e.g.:" -ForegroundColor Cyan
Write-Host "  gh release create v$version `"$zipPath`" `"$installHelper`" --title `"$appName v$version`" --notes `"Beide Dateien in denselben Ordner herunterladen, dann Installieren.cmd doppelklicken. SprachEmpfaenger liegt danach auf dem Desktop und im Startmenue.`""
Write-Host ""
Write-Host "No unsigned .exe is produced: the bundle runs on the Python Software" -ForegroundColor Yellow
Write-Host "Foundation-signed pythonw.exe, so Smart App Control does not block it." -ForegroundColor Yellow
Write-Host "Installieren.cmd extracts with tar (seconds, no Mark-of-the-Web) and" -ForegroundColor Yellow
Write-Host "creates Desktop and Start-menu shortcuts, so no folder digging." -ForegroundColor Yellow
