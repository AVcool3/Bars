#!/usr/bin/env bash
# =============================================================================
# Error Bars - make the recorder start automatically on Linux (incl. a VPS).
#
# Run once from the repo's top folder:
#     bash scripts/autostart/install_linux.sh
#
# How it works: creates a systemd "user service" (no root needed) that runs
# run_recorder.sh and restarts it if it stops. `loginctl enable-linger` lets
# it keep running when you log out and start at boot; that one command may
# ask for your password.
#
# Undo with:  bash scripts/autostart/uninstall_linux.sh
# =============================================================================
set -eu
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR" "$REPO/data/logs"

if [ ! -x "$REPO/.venv/bin/python" ]; then
  echo "Do the one-time Python setup first (python3 -m venv .venv; source .venv/bin/activate; pip install -e .)"
  exit 1
fi

cat > "$UNIT_DIR/errorbars-recorder.service" <<UNIT
[Unit]
Description=Error Bars cross-venue recorder
After=network-online.target

[Service]
WorkingDirectory=$REPO
ExecStart=/bin/bash $REPO/scripts/autostart/run_recorder.sh
Restart=always
RestartSec=60

[Install]
WantedBy=default.target
UNIT

systemctl --user daemon-reload
systemctl --user enable --now errorbars-recorder.service
loginctl enable-linger "$USER" || echo "Could not enable linger; the recorder will stop when you log out."

echo "Installed. Status:  systemctl --user status errorbars-recorder"
echo "Watch it:          tail -f \"$REPO/data/logs/recorder.log\""
