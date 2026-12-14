#!/usr/bin/env bash
# =============================================================================
# Error Bars - keep the cross-venue recorder running forever (Mac and Linux).
#
# What this does, step by step:
#   1. Moves to the repo's top folder (the recorder saves to data/recordings/
#      relative to where it runs, so this matters).
#   2. Refuses to start if another copy is already recording (two copies would
#      write duplicate snapshots into the same file).
#   3. Runs the recorder in 24-hour chunks in an endless loop. If the recorder
#      crashes or the chunk ends, it waits a minute and starts again. The
#      recorder APPENDS to data/recordings/cross_venue.jsonl, so restarting
#      never loses earlier snapshots.
#   4. Keeps the computer from idle-sleeping while it runs:
#        - Mac:   `caffeinate`
#        - Linux: `systemd-inhibit` (if it works on this machine)
#
# You normally don't run this by hand: install_mac.sh / install_linux.sh set
# it to start automatically at login. To try it manually:
#     bash scripts/autostart/run_recorder.sh
# Stop it with Ctrl+C.
#
# Settings you can change (environment variables):
#   BARS_EVERY_MIN   minutes between snapshots      (default 15)
#   BARS_CHUNK_HOURS hours per recorder run          (default 24)
# =============================================================================
set -u

# --- 1. Go to the repo's top folder (two levels up from this file) ----------
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO" || exit 1

EVERY="${BARS_EVERY_MIN:-15}"
CHUNK="${BARS_CHUNK_HOURS:-24}"
PY="$REPO/.venv/bin/python"
LOGDIR="$REPO/data/logs"
PIDFILE="$REPO/data/recordings/recorder.pid"
mkdir -p "$LOGDIR" "$REPO/data/recordings"

# Everything this script prints goes to the log too, with a timestamp.
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') [autostart] $*" | tee -a "$LOGDIR/recorder.log"; }

# The Python setup from the README must have been done first.
if [ ! -x "$PY" ]; then
  log "No .venv found in $REPO. Run the one-time Python setup first:"
  log "  python3 -m venv .venv && source .venv/bin/activate && pip install -e ."
  exit 1
fi

# --- 2. Only one copy at a time ----------------------------------------------
# The PID file holds the process id of the copy that is running. `kill -0`
# only CHECKS whether that process exists; it does not stop it.
# We also check the process really is this script: after a power cut the old
# PID file survives, and a reboot may have given that number to another program.
if [ -f "$PIDFILE" ] && ps -p "$(cat "$PIDFILE")" -o command= 2>/dev/null | grep -q run_recorder; then
  log "Another recorder is already running (pid $(cat "$PIDFILE")). Exiting."
  exit 0
fi
echo $$ > "$PIDFILE"
# Remove the PID file when this script exits for any reason.
# When asked to stop (Ctrl+C, or launchd/systemd stopping the service), also
# stop the recorder itself, so no orphaned copy keeps running in the background.
CHILD=""
stop() {
  [ -n "$CHILD" ] && kill "$CHILD" 2>/dev/null
  rm -f "$PIDFILE"; log "Stopped."; exit 0
}
trap stop INT TERM
trap 'rm -f "$PIDFILE"' EXIT

# --- 4. Keep the computer awake while this script runs ----------------------
# A small helper runs alongside this script and exits by itself when this
# script exits (it watches our process id, $$).
if command -v caffeinate >/dev/null 2>&1; then
  caffeinate -i -w $$ &                       # Mac: no idle sleep while we run
elif command -v systemd-inhibit >/dev/null 2>&1 \
     && systemd-inhibit --what=idle:sleep --who="Error Bars" --why=test true >/dev/null 2>&1; then
  # Linux. Only used if a test call works: on servers, WSL and Docker the
  # command exists but fails (no systemd running).
  systemd-inhibit --what=idle:sleep --who="Error Bars" --why="Recording prices" \
      tail --pid=$$ -f /dev/null &
fi

# --- 3. Run forever in chunks --------------------------------------------------
log "Recorder starting: every ${EVERY} min, ${CHUNK} h per run, repo ${REPO}"
while true; do
  # Run in the background and `wait` for it: bash only reacts to a stop
  # signal between commands, and `wait` lets it react immediately.
  "$PY" -u scripts/record_cross_venue.py --every "$EVERY" --hours "$CHUNK" \
      >> "$LOGDIR/recorder.log" 2>&1 &
  CHILD=$!
  wait "$CHILD"
  code=$?
  CHILD=""
  log "Recorder run ended (exit code $code). Restarting in 60 s."
  sleep 60 & CHILD=$!; wait "$CHILD"; CHILD=""
done
