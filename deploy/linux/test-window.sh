#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# Replace the systemctl invocation only in a temporary copy.
sed 's|exec /usr/bin/systemctl .*|echo "$action"; exit 0|' window > "$tmp/window"
cat > "$tmp/date" <<'MOCK'
#!/bin/sh
[ "$TZ" = America/Chicago ] && [ "$1" = '+%Y-%m-%d %u%H' ] || exit 2
echo "$STAMP"
MOCK
chmod +x "$tmp/date"
export PATH="$tmp:$PATH" TZ=UTC
check() {
    export STAMP="$1"
    result=$(sh "$tmp/window" apply 2>"$tmp/log")
    [ "$result" = "$2" ] || { echo "$1 expected $2 got $result"; exit 1; }
    status=0
    sh "$tmp/window" 2>>"$tmp/log" || status=$?
    case "$2:$status" in start:0|stop:1) ;; *) echo "Condition failed for $1"; exit 1 ;; esac
    if [ "${3:-}" = warn ]; then
        grep -q 'calendar unavailable' "$tmp/log"
    else
        test ! -s "$tmp/log"
    fi
}
check '2026-12-24 402' stop
check '2026-12-24 403' start
check '2026-12-24 419' start
check '2026-12-24 420' stop
check '2026-12-25 512' stop
check '2026-12-26 612' stop
check '2026-12-27 712' stop
check '2026-12-28 112' start
check '2027-01-01 503' stop
check '2027-03-15 103' start
check '2027-03-26 512' stop
check '2027-07-05 112' stop
check '2027-11-08 103' start
check '2027-12-24 512' stop
check '2027-12-31 512' start
check '2028-04-14 512' stop
check '2028-12-25 112' stop
check '2029-01-03 312' start warn
echo "Window checks passed"
