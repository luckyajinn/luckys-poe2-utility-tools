# Installs Lucky's POE2 Utility Tools for the current Windows user.
# No admin rights needed. Run it through install.bat.

$ErrorActionPreference = 'Stop'
$AppName = "Lucky's POE2 Utility Tools"
$Src = $PSScriptRoot
$Dest = Join-Path $env:LOCALAPPDATA 'Programs\LuckysPOE2UtilityTools'
$MenuDir = Join-Path ([Environment]::GetFolderPath('Programs')) $AppName

function Stop-RunningCopy {
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
        Where-Object { $_.CommandLine -like '*luckys_tools*' -or $_.CommandLine -like '*LuckysPOE2UtilityTools*' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

Write-Host "Installing $AppName"
Write-Host "Folder: $Dest"
Write-Host ''

# 1. Python
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    Write-Host 'Python 3 was not found.' -ForegroundColor Yellow
    Write-Host 'Install Python 3.12 or newer from https://www.python.org/downloads/'
    Write-Host 'and tick "Add python.exe to PATH", then run install.bat again.'
    exit 1
}
$PythonExe = & py -3 -c "import sys; print(sys.executable)"
if ($LASTEXITCODE -ne 0 -or -not $PythonExe) {
    Write-Host 'Python 3 is installed but could not be started. Reinstall Python 3.12 or newer.' -ForegroundColor Yellow
    exit 1
}
$PythonExe = "$PythonExe".Trim()
$PythonW = Join-Path (Split-Path $PythonExe) 'pythonw.exe'
if (-not (Test-Path $PythonW)) { $PythonW = $PythonExe }
Write-Host "Using Python: $PythonExe"

# 2. Copy the program (your data folder comes along if it exists)
Stop-RunningCopy
if ((Resolve-Path $Src).Path.TrimEnd('\') -ne $Dest.TrimEnd('\')) {
    New-Item -ItemType Directory -Force -Path $Dest | Out-Null
    # Keep settings and logs already installed; bring the download's data
    # folder along only on a first install.
    $Skip = @('.git', '__pycache__', 'luckys_tools.prev', 'luckys_tools.bad')
    if (Test-Path (Join-Path $Dest 'data')) { $Skip += 'data' }
    robocopy $Src $Dest /E /XD $Skip /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Copying files failed (robocopy code $LASTEXITCODE)." }
}

# 3. Python packages
Write-Host 'Installing Python packages. This can take a minute the first time...'
& $PythonExe -m pip install --disable-pip-version-check --quiet -r (Join-Path $Dest 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Installing the Python packages failed. See the messages above.' }

# 4. Shortcuts
$Shell = New-Object -ComObject WScript.Shell
function New-AppShortcut([string]$Path, [string]$Target, [string]$Arguments) {
    $s = $Shell.CreateShortcut($Path)
    $s.TargetPath = $Target
    $s.Arguments = $Arguments
    $s.WorkingDirectory = $Dest
    $s.IconLocation = (Join-Path $Dest 'icon.ico')
    $s.Description = $AppName
    $s.Save()
}
New-Item -ItemType Directory -Force -Path $MenuDir | Out-Null
New-AppShortcut (Join-Path $MenuDir "$AppName.lnk") $PythonW "`"$(Join-Path $Dest 'launch.py')`""
New-AppShortcut (Join-Path $MenuDir "Uninstall $AppName.lnk") 'powershell.exe' `
    "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $Dest 'uninstall.ps1')`""
New-AppShortcut (Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk") $PythonW "`"$(Join-Path $Dest 'launch.py')`""

$Startup = Join-Path ([Environment]::GetFolderPath('Startup')) "$AppName.lnk"
$Answer = Read-Host 'Start it automatically when you sign in to Windows? (y/N)'
if ($Answer -match '^[Yy]') {
    New-AppShortcut $Startup $PythonW "`"$(Join-Path $Dest 'launch.py')`""
} elseif (Test-Path $Startup) {
    Remove-Item $Startup
}

# 5. Start it
Start-Process -FilePath $PythonW -ArgumentList "`"$(Join-Path $Dest 'launch.py')`"" -WorkingDirectory $Dest
Write-Host ''
Write-Host "Installed. Open it any time from the Start menu or the desktop shortcut." -ForegroundColor Green
Write-Host 'It updates itself, so you do not need to run this installer again.'
Write-Host 'You can delete the folder you downloaded.'
