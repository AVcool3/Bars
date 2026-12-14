# =============================================================================
# Error Bars - keep the cross-venue recorder running forever (Windows).
#
# What this does, step by step:
#   1. Moves to the repo's top folder (the recorder saves to data\recordings\
#      relative to where it runs).
#   2. Refuses to start if another copy is already recording.
#   3. Tells Windows not to sleep while this window is open (same idea as
#      `caffeinate` on a Mac). Nothing in your power settings is changed; the
#      request ends when this window closes.
#   4. Runs the recorder in 24-hour chunks in an endless loop. If it crashes
#      or a chunk ends, it waits a minute and starts again. The recorder
#      APPENDS to data\recordings\cross_venue.jsonl, so nothing is lost.
#
# install_windows.ps1 makes this start at login in a minimized window.
# Closing that window stops recording. To try it by hand:
#     powershell -ExecutionPolicy Bypass -File scripts\autostart\run_recorder.ps1
#
# Settings you can change (environment variables):
#   BARS_EVERY_MIN   minutes between snapshots (default 15)
#   BARS_CHUNK_HOURS hours per recorder run    (default 24)
# =============================================================================

# --- 1. Go to the repo's top folder (two levels up from this file) ----------
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Repo

$Every = if ($env:BARS_EVERY_MIN) { $env:BARS_EVERY_MIN } else { "15" }
$Chunk = if ($env:BARS_CHUNK_HOURS) { $env:BARS_CHUNK_HOURS } else { "24" }
$Py = Join-Path $Repo ".venv\Scripts\python.exe"
$LogDir = Join-Path $Repo "data\logs"
$Log = Join-Path $LogDir "recorder.log"
$PidFile = Join-Path $Repo "data\recordings\recorder.pid"
New-Item -ItemType Directory -Force -Path $LogDir, (Join-Path $Repo "data\recordings") | Out-Null

function Write-Log($msg) {
    $line = "{0} [autostart] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Write-Host $line
    Add-Content -Path $Log -Value $line
}

if (-not (Test-Path $Py)) {
    Write-Log "No .venv found in $Repo. Do the one-time Python setup first:"
    Write-Log "  py -m venv .venv ; .venv\Scripts\Activate.ps1 ; pip install -e ."
    exit 1
}

# --- 2. Only one copy at a time ----------------------------------------------
# The PID file holds two lines: the process id of the PowerShell window that is
# recording, and when that process started. Closing the window can leave the
# file behind, and after a reboot Windows may reuse the same id for another
# program, so a copy only counts as running if BOTH match.
# Get-Process only LOOKS the process up; it does not stop it.
if (Test-Path $PidFile) {
    $old = @(Get-Content $PidFile -ErrorAction SilentlyContinue)
    $proc = if ($old.Count -ge 2) { Get-Process -Id $old[0] -ErrorAction SilentlyContinue }
    # Start times read by different processes can differ by a few milliseconds,
    # so "the same" means within 5 seconds.
    $same = $false
    if ($proc) {
        try {
            $saved = [datetime]::Parse($old[1], $null, [System.Globalization.DateTimeStyles]::RoundtripKind)
            $same = [math]::Abs(($proc.StartTime - $saved).TotalSeconds) -lt 5
        } catch { $same = $false }
    }
    if ($same) {
        Write-Log "Another recorder is already running (pid $($old[0])). Exiting."
        exit 0
    }
}
Set-Content -Path $PidFile -Value @($PID, (Get-Process -Id $PID).StartTime.ToString("o"))

# --- 3. Ask Windows not to sleep while this window is open -------------------
# SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) keeps the PC
# awake; the request disappears automatically when this process exits.
Add-Type -Namespace ErrorBars -Name Power -MemberDefinition @"
[DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint esFlags);
"@
# 2147483649 = 0x80000001 (written in decimal so PowerShell 5.1 parses it safely).
try {
    [ErrorBars.Power]::SetThreadExecutionState([uint32]2147483649) | Out-Null
} catch {
    Write-Log "Could not ask Windows to stay awake; set Sleep to 'Never' in Power settings instead."
}

$Host.UI.RawUI.WindowTitle = "Error Bars recorder (close to stop)"

# --- 4. Run forever in chunks --------------------------------------------------
Write-Log "Recorder starting: every $Every min, $Chunk h per run, repo $Repo"
try {
    while ($true) {
        # 2>&1 merges errors into normal output; each line is shown in the
        # window and appended to the log.
        & $Py -u scripts/record_cross_venue.py --every $Every --hours $Chunk 2>&1 |
            ForEach-Object { $l = "$_"; Write-Host $l; Add-Content -Path $Log -Value $l }
        Write-Log "Recorder run ended (exit code $LASTEXITCODE). Restarting in 60 s."
        Start-Sleep -Seconds 60
    }
} finally {
    Remove-Item $PidFile -ErrorAction SilentlyContinue
}
