# Error Bars - remove the Windows auto-start entry and stop the recorder.
# Your recorded data in data\recordings\ is NOT deleted.
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Launcher = Join-Path ([Environment]::GetFolderPath("Startup")) "ErrorBarsRecorder.cmd"
Remove-Item $Launcher -ErrorAction SilentlyContinue

# Stop the running copy using the PID it recorded (and its Python child).
$PidFile = Join-Path $Repo "data\recordings\recorder.pid"
if (Test-Path $PidFile) {
    # First line of the PID file is the process id (second is its start time).
    $old = @(Get-Content $PidFile)
    if ($old.Count -ge 1) { taskkill /PID $old[0] /T /F 2>$null | Out-Null }
    Remove-Item $PidFile -ErrorAction SilentlyContinue
}
Write-Host "Removed. The recorder is stopped and will not start at login."
