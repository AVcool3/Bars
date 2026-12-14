#!/usr/bin/env bash
# Error Bars - stop the recorder and remove the Linux auto-start service.
# Your recorded data in data/recordings/ is NOT deleted.
set -eu
systemctl --user disable --now errorbars-recorder.service 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/errorbars-recorder.service"
systemctl --user daemon-reload
echo "Removed. The recorder is stopped and will not start at boot."
