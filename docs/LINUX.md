# Linux collector setup

## Prerequisites

- JDK 21 for building; Java 21 for running a prebuilt JAR.
- Stable outbound access to `api.webull.com:443` and `data-api.webull.com:1883` (TLS).
- A writable local recording directory and SDK cache directory.
- Automatic clock synchronization and sleep disabled during collection.
- Webull credentials with access to the requested market data.

Two CPU cores and 4 GB system RAM are a starting estimate, not a measured minimum.
The 8 GB mini PC has room for a 1 GB Java heap. Disk needs depend on activity and
retention; the recorder has no automatic deletion. Monitor free space.

## Configure the single application.properties

After cloning the repository, create `src/main/resources/application.properties`.
It is intentionally absent from Git. Set credentials manually in that file and use
the following collector settings. No profile, example or second properties file
is needed. The optional loopback server binding below limits the embedded HTTP
listener to this machine; Webull collection uses outbound connections.

Create its parent directory if it is absent from the fresh checkout:

```sh
mkdir -p src/main/resources
```

```properties
spring.application.name=webull-trading-helper
server.address=127.0.0.1
server.port=8080

webull.app-key=
webull.app-secret=
webull.region-id=us
webull.endpoint=api.webull.com
webull.streaming.enabled=true
webull.streaming.host=data-api.webull.com
webull.streaming.port=1883
webull.streaming.symbols=AAPL
webull.streaming.types=QUOTE,SNAPSHOT,TICK
webull.streaming.timeout-ms=10000

webull.top-gainers.enabled=true
webull.top-gainers.poll-interval-ms=5000
webull.top-gainers.zone=${app.time-zone}
webull.top-gainers.min-price=0.10
webull.top-gainers.max-price=10.00

app.time-zone=America/Chicago
binary-log.enabled=true
binary-log.directory=data
binary-log.queue-capacity=10000
binary-log.flush-interval-ms=1000
aggregation.enabled=true
aggregation.history-per-symbol=360
aggregation.max-symbols=100

health-log.interval-ms=300000
logging.level.root=INFO
logging.level.com.webull.openapi=OFF
logging.level.org.rl.webulltradinghelper.webull.MarketDataLogger=WARN
logging.level.org.rl.webulltradinghelper.health.HealthLogger=INFO
logging.pattern.dateformat=yyyy-MM-dd'T'HH:mm:ss.SSSXXX,${app.time-zone}
spring.main.banner-mode=console
```

The manual AAPL symbol is ignored while automatic top-gainer discovery is enabled.
Without this configuration, streaming and recording default to disabled. An app
that starts successfully without configuration is not necessarily collecting data.

## Build and start

From the repository root:

```sh
java -version
./mvnw verify
java -Xms256m -Xmx1g -jar target/webull-trading-helper-0.0.1-SNAPSHOT.jar \
  --spring.config.location=file:./src/main/resources/application.properties
```

The wrapper downloads Maven and dependencies on the first build. If a non-Git file
transfer lost the executable bit, run `chmod +x mvnw`. Always launch from the same
working directory: relative `data/` and `.webull/` paths are resolved from there.
Only one collector may own a recording directory. Stop with Ctrl+C or SIGTERM to
allow queued writes to drain; do not use SIGKILL for a normal stop.

The explicit `spring.config.location` loads your manually maintained file on each
start, overriding the default search locations. See Spring's
[external configuration reference](https://docs.spring.io/spring-boot/reference/features/external-config.html).

## Scheduled service from GitHub

On Ubuntu 24.04 with systemd, build as your normal user before adding credentials.
Keep the checkout separate from the runtime directory under /opt.

```sh
sudo apt update
sudo apt install -y git openjdk-21-jdk-headless ca-certificates tzdata
git clone https://github.com/rlepak/webull-trading-helper.git
cd webull-trading-helper
./mvnw clean verify
mkdir -p src/main/resources
(umask 077 && touch src/main/resources/application.properties)
chmod 600 src/main/resources/application.properties
```

Fill in the single properties file above or copy it securely from your Mac.
For raw collection use spring.main.web-application-type=none and aggregation.enabled=false.
Then run from the checkout root

```sh
sudo sh deploy/linux/install.sh
sudo systemctl list-timers webull-schedule.timer
sudo journalctl -u webull-trading-helper -n 30
```

The installer copies the first configuration into
`/opt/webull-trading-helper/src/main/resources/application.properties`.
After verifying installation, remove the private checkout copy before future builds.
Updates preserve the runtime configuration. Run `git pull --ff-only`, then
`./mvnw clean verify` and reinstall outside recording hours to avoid a gap.

The timer starts collection Monday through Friday at 03:00 and requests graceful
shutdown at 20:00 America/Chicago, excluding full-day NYSE holidays. It checks the
current window on reboot. Only enable the timer. The collector service stays
inactive outside this window. This operating schedule does not change how
the application labels events. Check clock synchronization with `timedatectl`.

`Restart=on-failure` restarts a failed process. It does not detect a stalled feed
or a recorder marked FAILED while the Java process remains alive. See the
[systemd service reference](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html).

## Update the holiday calendar

The shared window script covers [NYSE closures](https://www.nyse.com/trade/hours-calendars)
for 2026–2028, including observed dates. Early closes keep the full collection
window. Refresh the list in `deploy/linux/window` before 2029 or after a new
closure announcement. Outside coverage the scheduler logs a warning and uses
the weekday schedule. The timer still fires on holidays to enforce the stop.

For an existing installation, run from the checkout as your normal user.

```sh
git pull --ff-only && sh deploy/linux/update-window.sh
```

This tests the window, replaces the installed script atomically and reapplies
the schedule. An eligible running collector keeps its PID. No JAR rebuild or
credential changes are needed.

## Confirm collection and transfer recordings

Startup prints one health summary; another appears every five minutes. After data
begins arriving, look for `connected=true`, a nonzero selection, increasing
`writtenTotal`, `recording=RUNNING`, recent event/poll ages and a queue that drains.
Startup alone, a connected socket or an empty queue does not prove data receipt.
Inspect warnings/errors if events remain absent. Check disk usage regularly.

Raw files are under `data/{premarket,market,aftermarket}/MM-dd-yy/webull-HH.bin`.
Ten-second candles are in memory; the raw events are the source for later replay.
The host's local timezone need not match Chicago, but its UTC clock must be accurate.

For a consistent copy of the entire directory, stop the service, copy from your Mac
with rsync, then start the service again. This creates a collection gap during the
copy. Replace `user@server` and the destination path with your own:

```sh
rsync -av --exclude='.writer.lock' \
  user@server:/opt/webull-trading-helper/data/ /path/to/mac/recordings/
```

To avoid stopping collection, transfer only finalized files, such as a completed
prior Chicago date, rather than the current file being appended. Keep originals
until the copy is verified. The binary format is portable; a replay/backtest runner
is still follow-up work.

## Optional Telegram watchdog

On Ubuntu 24.04 use Python 3 and the installed holiday-aware window. First run
`sh deploy/linux/update-window.sh` if the server predates holiday exclusion.
Create a private bot with Telegram's @BotFather, start a private conversation
with it and obtain your numeric private chat ID from its Bot API getUpdates
response. Never paste credentials into chat, shell history or the checkout.

Use `sudoedit /opt/webull-trading-helper/src/main/resources/application.properties`.
Add the keys `watchdog.telegram.bot-token` and `watchdog.telegram.chat-id` as
plain key=value lines. Keep this file owned by root:webull with mode 0640.
From the repository root run

```sh
sudo sh deploy/linux/install-watchdog.sh
sudo systemctl list-timers webull-watchdog.timer
sudo journalctl -u webull-watchdog.service -n 20 --no-pager
```

The installer checks syntax only, without sending messages or restarting Java.
The timer checks at 30 seconds past each five-minute boundary. The existing
window suppresses closed days and hours. Each session gets one confirmation
after five minutes and a qualifying health report. The first premarket
confirmation is silent. Other messages request normal Telegram delivery.
No daily summary is sent. See [thresholds](../openspec/changes/monitor-linux-collector/specs/collector-watchdog/spec.md).

The root oneshot reads the journal, available disk and systemd state. It can
restart the collector once per unexpected stop or failed recorder incident
(at least 15 GiB free for recorder recovery), capped at three attempts per
30 minutes. Existing systemd crash recovery remains independent. Stop the
watchdog timer before planned maintenance. Resume with
`sudo systemctl start webull-watchdog.timer`. State in
`/var/lib/webull-watchdog/state.json` survives reboots and resets each Chicago
collection day. Failures to send are logged without credentials and retried
on the next eligible check if still relevant. A host outage, a short incident
between samples or complete loss of internet may go unreported.
