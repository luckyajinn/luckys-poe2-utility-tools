# Removes Lucky's POE2 Utility Tools for the current Windows user.

$ErrorActionPreference = 'Continue'
$AppName = "Lucky's POE2 Utility Tools"
$Dest = Join-Path $env:LOCALAPPDATA 'Programs\LuckysPOE2UtilityTools'
$MenuDir = Join-Path ([Environment]::GetFolderPath('Programs')) $AppName

Write-Host "Uninstalling $AppName"

Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*luckys_tools*' -or $_.CommandLine -like '*LuckysPOE2UtilityTools*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

foreach ($Link in @(
        (Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk"),
        (Join-Path ([Environment]::GetFolderPath('Startup')) "$AppName.lnk"))) {
    if (Test-Path $Link) { Remove-Item $Link -Force }
}
if (Test-Path $MenuDir) { Remove-Item $MenuDir -Recurse -Force }

Set-Location $env:TEMP
if (Test-Path $Dest) {
    $Keep = Read-Host 'Keep your settings, grades and logbook log? (Y/n)'
    if ($Keep -match '^[Nn]') {
        Remove-Item $Dest -Recurse -Force
    } else {
        Get-ChildItem $Dest | Where-Object { $_.Name -ne 'data' } | Remove-Item -Recurse -Force
        Write-Host "Kept your data in $(Join-Path $Dest 'data')"
    }
}
Write-Host 'Uninstalled.' -ForegroundColor Green
Read-Host 'Press Enter to close'
