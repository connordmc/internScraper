#!/usr/bin/env bash
# Generate and load a launchd agent that runs the scraper on your clock:
# at login, on wake, and every interval. The binary's own "due" gate means a
# laptop that was off simply catches up on its next wake.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
BIN="$HERE/quantscraper"
CONFIG="$ROOT/config.json"
LABEL="com.user.quantscraper"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

[ -x "$BIN" ] || { echo "build first: make"; exit 1; }
[ -f "$CONFIG" ] || { echo "missing config: $CONFIG"; exit 1; }

# Check cadence for launchd = configured interval (the due-gate enforces the
# real spacing; this is just how often launchd bothers to wake us).
MINUTES="$(grep -o '"interval_minutes"[[:space:]]*:[[:space:]]*[0-9]*' "$CONFIG" | grep -o '[0-9]*$' || true)"
[ -n "${MINUTES:-}" ] || MINUTES=360
INTERVAL=$(( MINUTES * 60 ))

mkdir -p "$ROOT/data"
GH_TOKEN_XML=""
if [ -n "${GITHUB_TOKEN:-}" ]; then
  GH_TOKEN_XML="    <key>GITHUB_TOKEN</key><string>${GITHUB_TOKEN}</string>"
fi

mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PLIST_EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$BIN</string>
    <string>--config</string><string>$CONFIG</string>
    <string>--data</string><string>$ROOT/data</string>
    <string>--output</string><string>$ROOT/output</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>$INTERVAL</integer>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>$ROOT/data/launchd.log</string>
  <key>StandardErrorPath</key><string>$ROOT/data/launchd.log</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/usr/bin:/bin:/usr/sbin:/sbin</string>
$GH_TOKEN_XML
  </dict>
</dict>
</plist>
PLIST_EOF

launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"

echo "installed launchd agent: $LABEL"
echo "  plist:    $PLIST"
echo "  interval: every $MINUTES min (also runs at login + on wake)"
echo "  logs:     $ROOT/data/launchd.log"
echo "manage:  launchctl list | grep quantscraper   |   make uninstall-launchd"
