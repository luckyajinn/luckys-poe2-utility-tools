# Builds dist\LuckysPOE2UtilityTools-Setup.exe on Windows.
# Needs: Python 3.12 on PATH (actions/setup-python) and Inno Setup 6 (iscc).
# Run from the repository root:  powershell -File installer\build.ps1

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path "$PSScriptRoot\..").Path
$Build = Join-Path $Root 'build'
$Staging = Join-Path $Build 'staging'
$Version = (Select-String -Path "$Root\luckys_tools\__init__.py" -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
Write-Host "Building version $Version"

if (Test-Path $Build) { Remove-Item $Build -Recurse -Force }
New-Item -ItemType Directory -Force -Path $Staging | Out-Null

# 1. A private copy of Python (full install, so tkinter is included)
$PyHome = (& python -c "import sys; print(sys.base_prefix)").Trim()
Write-Host "Copying Python from $PyHome"
robocopy $PyHome "$Staging\python" /E /XD __pycache__ test tests idlelib Doc include libs /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Copying Python failed ($LASTEXITCODE)" }
$Py = "$Staging\python\python.exe"

# 2. Packages into that copy (pip stays, so in-app updates can add packages)
& $Py -m pip install --disable-pip-version-check --no-warn-script-location -r "$Root\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
Get-ChildItem "$Staging\python" -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force

# 3. The app itself
foreach ($Item in 'launch.py', 'luckys_tools', 'icon.ico', 'README.md', 'LICENSE', 'CHANGELOG.md', 'requirements.txt', 'run_debug.bat') {
    Copy-Item "$Root\$Item" -Destination $Staging -Recurse -Force
}
Get-ChildItem $Staging -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
# run_debug.bat in an installed copy uses the bundled Python
Set-Content -Path "$Staging\run_debug.bat" -Encoding Ascii -Value "@echo off`r`nrem Starts the app with a console that shows errors.`r`ncd /d `"%~dp0`"`r`npython\python.exe launch.py`r`npause"

# 4. Installer
$Iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $Iscc) { $Iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
& $Iscc "/DAppVersion=$Version" "/DStaging=$Staging" "$Root\installer\luckys.iss"
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed' }
Get-Item "$Root\dist\LuckysPOE2UtilityTools-Setup.exe" | Select-Object Name, Length
