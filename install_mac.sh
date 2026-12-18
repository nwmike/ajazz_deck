#!/bin/bash
# install_mac.sh - start ajazz_deck.py automatically at login (macOS LaunchAgent)
#
# Run from the folder that holds ajazz_deck.py:
#     bash install_mac.sh            # install / reinstall
#     bash install_mac.sh uninstall  # remove

set -e
LABEL="io.github.nwmike.ajazzdeck"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/ajazz_deck.log"
OLD_LABELS="com.mike.ajazzdeck"   # labels used by earlier versions of this script

remove_old() {
    for old in $OLD_LABELS; do
        launchctl bootout "gui/$(id -u)/$old" 2>/dev/null || true
        rm -f "$HOME/Library/LaunchAgents/$old.plist"
    done
}

if [ "$1" = "uninstall" ]; then
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    remove_old
    echo "Removed. The deck will no longer start at login."
    exit 0
fi

DIR="$(cd "$(dirname "$0")" && pwd)"
[ -f "$DIR/ajazz_deck.py" ] || { echo "ajazz_deck.py not found in $DIR"; exit 1; }

# The real Python binary (not a shim), so launchd uses the same Python
# that has hidapi/pillow/pynput installed.
PY="$(python3 -c 'import sys; print(sys.executable)')"
python3 -c 'import hid, PIL, pynput, psutil' 2>/dev/null || {
    echo "Missing packages. Run: pip3 install hidapi pillow pynput psutil"; exit 1; }

remove_old
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>              <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PY</string>
        <string>-u</string>
        <string>$DIR/ajazz_deck.py</string>
    </array>
    <key>WorkingDirectory</key>   <string>$DIR</string>
    <key>RunAtLoad</key>          <true/>
    <key>KeepAlive</key>          <true/>
    <key>ThrottleInterval</key>   <integer>10</integer>
    <key>StandardOutPath</key>    <string>$LOG</string>
    <key>StandardErrorPath</key>  <string>$LOG</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key> <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    </dict>
</dict>
</plist>
EOF

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo "Installed. The deck driver is running now and will start at every login."
echo "Log file:  $LOG"
echo
echo "For the shortcut/typing keys, allow this program under"
echo "System Settings > Privacy & Security > Accessibility:"
echo "    $PY"
