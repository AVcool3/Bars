# Run the recorder automatically on your own computer

These scripts keep `scripts/record_cross_venue.py` running in the background:
it starts when you log in, restarts itself if it crashes, and keeps the
computer from going to sleep while it runs. Snapshots are **added** to
`data/recordings/cross_venue.jsonl`, so stopping and restarting never loses data.

## Before you start (one time)

1. Clone the repo and do the Python setup from the main README
   (`python -m venv .venv`, activate it, `pip install -e .`).
2. **Mac only:** keep the repo **outside** Desktop, Documents and Downloads
   (for example `~/Bars`). macOS doesn't let background jobs read those folders,
   and the installer will stop and tell you if the repo is there.

## Install (run from the repo's top folder)

| Computer | Install | Remove |
|---|---|---|
| Mac | `bash scripts/autostart/install_mac.sh` | `bash scripts/autostart/uninstall_mac.sh` |
| Windows (PowerShell) | `powershell -ExecutionPolicy Bypass -File scripts\autostart\install_windows.ps1` | `powershell -ExecutionPolicy Bypass -File scripts\autostart\uninstall_windows.ps1` |
| Linux / small server | `bash scripts/autostart/install_linux.sh` | `bash scripts/autostart/uninstall_linux.sh` |

Installing also starts the recorder straight away. Removing it stops the
recorder but **does not delete** anything you've recorded.

## Check that it's working

The log shows one `saved N pairs` line every 15 minutes:

* Mac / Linux: `tail -f data/logs/recorder.log`
* Windows: `Get-Content data\logs\recorder.log -Wait -Tail 20`

See the results any time (also while it is recording):
`python scripts/record_cross_venue.py --summarize`

## What each file does

| File | Job |
|---|---|
| `run_recorder.sh` / `run_recorder.ps1` | The loop: runs the recorder in 24 h chunks, restarts it a minute after it stops, refuses to start a second copy, keeps the computer awake. |
| `install_mac.sh` | Adds a macOS login item (`~/Library/LaunchAgents/com.errorbars.recorder.plist`). |
| `install_windows.ps1` | Puts `ErrorBarsRecorder.cmd` in your Startup folder; it opens the recorder in a minimized window at login. Closing that window stops recording until the next login. |
| `install_linux.sh` | Adds a systemd user service, so it also runs after logout and on reboot. |

## Settings

Set these environment variables before running `run_recorder.*` to change them:

* `BARS_EVERY_MIN`: minutes between snapshots (default 15)
* `BARS_CHUNK_HOURS`: hours per recorder run before a fresh restart (default 24)

## Things that still stop it

* **Laptop lid closed on battery.** The computer sleeps whatever any program
  asks. Keep it plugged in. On a Mac, also connect a display; on Windows, set
  the lid action to "Do nothing" when plugged in (Control Panel → Power Options).
* **Logging out on Mac or Windows.** It starts again at your next login. The
  Linux service keeps running after logout.
* For weeks of unbroken recording, a small always-on server is more reliable
  (use `install_linux.sh` there).

## How these were tested

Tested in a Linux container with real Kalshi and Polymarket data, using copies
of the repo so the real recording was never touched:

* **Mac/Linux runner:** records, restarts after each run ends, refuses a second
  copy, and on stop ends the recorder too and removes its PID file. It also
  ignores a leftover PID file from an old process.
* **Windows runner:** the same checks under PowerShell 7 on Linux.
* **Mac installer:** writes a valid launchd file and refuses to install from
  Documents, Desktop or Downloads. It was run with a stand-in for `launchctl`.

**Not yet tested on real hardware:**

* the actual macOS login item and its caffeinate sleep prevention
* the Windows Startup-folder launcher and its sleep prevention
* the systemd service

If one of these fails on your computer, send me the log file.
