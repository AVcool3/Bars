#!/usr/bin/env bash
# =============================================================================
# Error Bars - make the recorder start automatically on a Mac.
#
# Run once from the repo's top folder:
#     bash scripts/autostart/install_mac.sh
#
# How it works: macOS "launchd" runs programs listed in ~/Library/LaunchAgents
# every time you log in. This writes one small file there
# (com.errorbars.recorder.plist) that runs run_recorder.sh. KeepAlive tells
# launchd to start it again if it ever exits.
#
# Undo with:  bash scripts/autostart/uninstall_mac.sh
# =============================================================================
set -eu
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LABEL="com.errorbars.recorder"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$REPO/data/logs"

# macOS blocks background jobs from reading Desktop, Documents and Downloads
# unless you grant extra permissions, so the repo should live elsewhere.
case "$REPO" in
  "$HOME/Desktop"*|"$HOME/Documents"*|"$HOME/Downloads"*)
    echo "The repo is in $REPO. macOS won't let background jobs read that folder."
    echo "Move it first, e.g.:  mv \"$REPO\" ~/Bars   then run this installer from ~/Bars."
    exit 1;;
esac

if [ ! -x "$REPO/.venv/bin/python" ]; then
  echo "Do the one-time Python setup first (python3 -m venv .venv; source .venv/bin/activate; pip install -e .)"
  exit 1
fi

# The job description launchd reads. Paths must be absolute.
cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>             <string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$REPO/scripts/autostart/run_recorder.sh</string>
  </array>
  <key>WorkingDirectory</key>  <string>$REPO</string>
  <key>RunAtLoad</key>         <true/>
  <key>KeepAlive</key>         <true/>
  <key>StandardOutPath</key>   <string>$REPO/data/logs/launchd.out</string>
  <key>StandardErrorPath</key> <string>$REPO/data/logs/launchd.err</string>
</dict>
</plist>
PLIST

# Reload the job so changes take effect now, not just at next login.
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"

echo "Installed. The recorder is running now and will start at every login."
echo "Watch it:  tail -f \"$REPO/data/logs/recorder.log\""
echo "Note: a closed laptop lid still sleeps the Mac unless it is plugged in to a display."
