#!/bin/sh
set -eu
umask 022
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo 'Use sudo sh install.sh'; exit 1; }
test -d /run/systemd/system || { echo 'Requires systemd'; exit 1; }
base=/opt/webull-trading-helper
config=$base/src/main/resources/application.properties
jar=../../target/webull-trading-helper-0.0.1-SNAPSHOT.jar
test -s "$jar" || { echo 'Run ./mvnw clean verify from the checkout first'; exit 1; }
entries=$(jar tf "$jar")
if printf "%s\n" "$entries" | grep -q 'BOOT-INF/classes/application.properties'; then
    echo 'Build from a checkout without private application.properties'
    exit 1
fi
/usr/bin/java -version 2>&1 | grep -q 'version "21[.]' || { echo 'Select Java 21 for /usr/bin/java'; exit 1; }
test -f /usr/share/zoneinfo/America/Chicago
id webull >/dev/null 2>&1 || useradd --system --user-group --home-dir "$base" --shell /usr/sbin/nologin webull
install -d -m 755 "$base" "$base/dist" "$base/src/main/resources"
install -d -m 700 -o webull -g webull "$base/data" "$base/.webull"
if [ ! -f "$config" ]; then
    test -s ../../src/main/resources/application.properties || { echo 'Create src/main/resources/application.properties after building'; exit 1; }
    install -m 640 -o root -g webull ../../src/main/resources/application.properties "$config"
fi
for key in webull.streaming.enabled webull.top-gainers.enabled binary-log.enabled; do
    grep -Fxq "$key=true" "$config" || { echo "Check $key in $config"; exit 1; }
done
for key in webull.app-key webull.app-secret; do
    grep -Eq "^$key=[^[:space:]]" "$config" || { echo "Missing $key"; exit 1; }
done
runuser -u webull -- test -r "$config"
if systemctl is-active --quiet webull-schedule.timer; then
    systemctl stop webull-schedule.timer
fi
if systemctl is-enabled --quiet webull-trading-helper.service 2>/dev/null; then
    systemctl disable webull-trading-helper.service
fi
if systemctl is-active --quiet webull-trading-helper.service; then
    systemctl stop webull-trading-helper.service
fi
install -m 644 "$jar" "$base/dist/webull-trading-helper.jar"
install -m 755 window "$base/window"
install -m 644 webull*.service webull*.timer /etc/systemd/system/
systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/webull*.service /etc/systemd/system/webull*.timer
systemctl enable --now webull-schedule.timer
systemctl start webull-schedule.service
systemctl list-timers webull-schedule.timer
timedatectl status
df -h "$base/data"
