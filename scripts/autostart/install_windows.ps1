# =============================================================================
# Error Bars - make the recorder start automatically on Windows.
#
# Run once from the repo's top folder, in PowerShell:
#     powershell -ExecutionPolicy Bypass -File scripts\autostart\install_windows.ps1
#
# How it works: puts a small launcher, ErrorBarsRecorder.cmd, in your Startup
# folder (the programs Windows opens at every login). It opens
# run_recorder.ps1 in a minimized window. No administrator rights needed.
# It also starts the recorder right now.
#
# Undo with:
#     powershell -ExecutionPolicy Bypass -File scripts\autostart\uninstall_windows.ps1
# =============================================================================
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Runner = Join-Path $Repo "scripts\autostart\run_recorder.ps1"
$Startup = [Environment]::GetFolderPath("Startup")
$Launcher = Join-Path $Startup "ErrorBarsRecorder.cmd"

if (-not (Test-Path (Join-Path $Repo ".venv\Scripts\python.exe"))) {
    Write-Host "Do the one-time Python setup first: py -m venv .venv ; .venv\Scripts\Activate.ps1 ; pip install -e ."
    exit 1
}

# `start /min` opens the recorder in a minimized window you can find in the
# taskbar; -ExecutionPolicy Bypass lets this one script run without changing
# your system-wide script policy.
$cmd = "@echo off`r`n" +
       "start `"Error Bars recorder`" /min powershell -NoProfile -ExecutionPolicy Bypass -File `"$Runner`"`r`n"
Set-Content -Path $Launcher -Value $cmd -Encoding ASCII

Start-Process -FilePath $Launcher
Write-Host "Installed. The recorder is running now (minimized window) and will start at every login."
Write-Host "Watch it:  Get-Content `"$Repo\data\logs\recorder.log`" -Wait -Tail 20"
Write-Host "Laptop: keep it plugged in. Closing the lid can still sleep it; set the lid action to"
Write-Host "'Do nothing' when plugged in (Control Panel > Power Options) if you want to close it."
