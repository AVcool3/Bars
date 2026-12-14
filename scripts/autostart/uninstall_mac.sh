#!/usr/bin/env bash
# Error Bars - stop the recorder and remove the Mac auto-start entry.
# Your recorded data in data/recordings/ is NOT deleted.
set -eu
PLIST="$HOME/Library/LaunchAgents/com.errorbars.recorder.plist"
launchctl unload "$PLIST" 2>/dev/null || true
rm -f "$PLIST"
echo "Removed. The recorder is stopped and will not start at login."
