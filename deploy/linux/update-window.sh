#!/bin/sh
set -eu
cd "$(dirname "$0")"
sh test-window.sh
base=/opt/webull-trading-helper
test -x "$base/window" || { echo "Install the collector first"; exit 1; }
sudo install -o root -g root -m 755 window "$base/window.new"
sudo mv -f "$base/window.new" "$base/window"
sudo systemctl start webull-schedule.service
sudo cmp window "$base/window"
sudo systemctl list-timers webull-schedule.timer
sudo systemctl show webull-trading-helper.service -p ActiveState -p MainPID
