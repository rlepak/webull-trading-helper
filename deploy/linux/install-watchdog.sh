#!/bin/sh
set -eu
cd "$(dirname "$0")"
base=/opt/webull-trading-helper
test -x "$base/window" || { echo 'Install collector first'; exit 1; }
# Validate the protected settings without sending a message.
if ! /usr/bin/python3 -I watchdog.py --check-config; then
    echo "Check watchdog.telegram.bot-token and watchdog.telegram.chat-id in the deployed properties file"
    exit 1
fi
install -o root -g root -m 644 watchdog.py "$base/watchdog.py.new"
mv -f "$base/watchdog.py.new" "$base/watchdog.py"
for type in service timer; do
    install -m 644 "watchdog.$type" "/etc/systemd/system/webull-watchdog.$type"
done
systemd-analyze verify /etc/systemd/system/webull-watchdog.service /etc/systemd/system/webull-watchdog.timer
systemctl daemon-reload
systemctl enable --now webull-watchdog.timer
systemctl list-timers webull-watchdog.timer
