"""One scheduled observation of the Webull collector. No broker access."""
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

BASE = Path("/opt/webull-trading-helper")
STATE = Path("/var/lib/webull-watchdog/state.json")
UNIT = "webull-trading-helper.service"
CHICAGO = ZoneInfo("America/Chicago")


def credentials():
    props = (BASE / "src/main/resources/application.properties").read_text()
    values = {}
    for line in props.splitlines():
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    token = values.get("watchdog.telegram.bot-token", "")
    chat = values.get("watchdog.telegram.chat-id", "")
    if not re.fullmatch(r"[0-9]+:[\w-]+", token) or not re.fullmatch(r"[0-9]+", chat):
        raise ValueError("Missing private Telegram settings")
    return token, chat


def send(token, chat, text, silent):
    body = json.dumps(dict(chat_id=chat, text=text, disable_notification=silent)).encode()
    request = Request(f"https://api.telegram.org/bot{token}/sendMessage", body,
                      {"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        if json.load(response).get("ok") is not True:
            raise RuntimeError("Telegram rejected message")


def output(*args):
    return subprocess.check_output(args, text=True, timeout=15).strip()


def observe():
    details = output("systemctl", "show", UNIT, "-p", "ActiveState", "-p", "InvocationID",
                     "-p", "ExecMainStartTimestampMonotonic")
    fields = dict(line.split("=", 1) for line in details.splitlines())
    active = fields["ActiveState"]
    if active != "active":
        return active, None, None, []
    run = fields["InvocationID"]
    uptime = float(Path("/proc/uptime").read_text().split()[0])
    started = datetime.now().timestamp() - uptime + int(fields["ExecMainStartTimestampMonotonic"]) / 1e6
    journal = subprocess.run(["journalctl", "--no-pager", "-o", "json", "-n", "20",
                              "--grep=Health session=", "_SYSTEMD_INVOCATION_ID=" + run],
                             capture_output=True, text=True, timeout=15)
    if journal.returncode and (journal.returncode != 1 or journal.stderr):
        journal.check_returncode()
    logs = journal.stdout
    reports = []
    for line in logs.splitlines():
        entry = json.loads(line)
        fields = dict(re.findall(r"(\w+)=([^\s]+)", entry["MESSAGE"]))
        reports.append((int(entry["__REALTIME_TIMESTAMP"]) / 1e6, fields))
    return active, run, started, sorted(reports, key=lambda item: item[0])


def session(now):
    for name, hour, minute, quiet in (("AFTER_MARKET", 15, 0, 20),
                                      ("DAY_1", 8, 30, 5), ("PRE_MARKET", 3, 0, 15)):
        start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if now >= start:
            return name, start.timestamp(), quiet * 60
    raise ValueError("Outside schedule")


def evaluate(state, now, free, observation):
    active, run, started, reports = observation
    name, boundary, quiet = session(now)
    ts = now.timestamp()
    day = now.date().isoformat()
    if state.get("day") != day:
        state.clear()
        state.update(day=day, incidents={}, attempts=[], green=[])
    issues = state["incidents"]

    def update(key, level):
        if level:
            incident = issues.setdefault(key, {})
            incident["level"] = level
        elif key in issues:
            issues[key]["level"] = None

    update("Disk space", "critical" if free < 5 else "warning" if free < 15 else None)
    stopped = active in ("inactive", "failed")
    if stopped or active == "active":
        update("Collector stopped", "critical" if stopped else None)
    candidate = "Collector stopped" if stopped else None
    healthy = False
    if active == "active":
        last = reports[-1][0] if reports else started
        stale = ts - last >= 720
        if stale or reports:
            update("Health reports missing", "critical" if stale else None)
        if reports and not stale:
            h = reports[-1][1]
            connected = h["connected"] == "true"
            selected = int(h["selected"])
            recording = h["recording"]
            if recording == "FAILED":
                candidate = "Recording failed" if free >= 15 else None
            update("Recording failed", "critical" if recording == "FAILED" else None)
            update("Recording disabled or stopped",
                   "critical" if recording in ("DISABLED", "STOPPED") else None)

            def duration(field, bad, floor):
                since = last
                for at, report in reversed(reports):
                    if not bad(report[field]):
                        break
                    since = max(at, floor)
                return last - since

            offline = duration("connected", lambda v: v == "false", started)
            empty = duration("selected", lambda v: v == "0", boundary)
            if connected or offline >= 600:
                update("Webull disconnected", None if connected else "critical")
            if selected or empty >= 900:
                update("No selected stocks", None if selected else "warning")

            def age(key):
                return last - started if h[key] == "never" else int(h[key])

            poll = age("lastGainersSuccessAgeSeconds")
            event = min(age("lastEventAgeSeconds"), last - boundary)
            if poll >= 300 or h["lastGainersSuccessAgeSeconds"] != "never":
                update("Gainers polling stale", "warning" if poll >= 300 else None)
            if event >= quiet or (h["lastEventAgeSeconds"] != "never"
                                  and last - age("lastEventAgeSeconds") >= boundary):
                update("No incoming data", "warning" if event >= quiet else None)
            accepted = int(h["eventsSinceReport"])
            rejected = int(h["rejectedSinceReport"])
            total = accepted + rejected
            if total:
                update("Rejected events", "warning" if total >= 100 and rejected * 100 > total else None)
            written = int(h["writtenTotal"])
            prior = reports[-2] if len(reports) > 1 else None
            delta = written - int(prior[1]["writtenTotal"]) if prior else written
            if delta > 0:
                update("Writes stalled", None)
            elif accepted and prior and last - prior[0] >= 299 and recording == "RUNNING":
                update("Writes stalled", "critical")
            if (h["session"] == name and last >= boundary and delta > 0 and
                    h["lastEventAgeSeconds"] != "never" and last - age("lastEventAgeSeconds") >= boundary):
                state["progress"] = [name, run]
            healthy = (last >= boundary + 300 and ts - last < 360 and connected and selected > 0
                       and recording == "RUNNING" and free > 15 and poll <= 60
                       and h["lastGainersSuccessAgeSeconds"] != "never" and event < quiet
                       and state.get("progress") == [name, run] and h["session"] == name)

    state["attempts"] = [t for t in state["attempts"] if ts - t < 1800]
    restart = False
    if candidate and not issues[candidate].get("attempted") and len(state["attempts"]) < 3:
        issues[candidate]["attempted"] = True
        state["attempts"].append(ts)
        restart = True
    return name, healthy, restart


def save(state):
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps(state))
    temp.replace(STATE)


def check(now, free, observation, state, notify, restart):
    name, healthy, retry = evaluate(state, now, free, observation)
    save(state)
    if retry:
        restart()
    label = {"PRE_MARKET": "Premarket", "DAY_1": "Regular market", "AFTER_MARKET": "Aftermarket"}[name]
    prefix = f"Webull {now:%Y-%m-%d %H:%M %Z} · {label}"
    issues = state["incidents"]
    # Send critical alerts before less urgent notifications.
    for key, issue in sorted(issues.items(), key=lambda pair: pair[1]["level"] != "critical"):
        level = issue["level"]
        sent = issue.get("sent")
        if not level:
            if sent:
                notify(f"🟢 {prefix} — Recovered: {key}", False)
            del issues[key]
        elif not sent or (level == "critical" and sent == "warning"):
            icon = "🔴" if level == "critical" else "🟡"
            notify(f"{icon} {prefix} — {key} ({level})", False)
            issue["sent"] = level
        save(state)
    if healthy and not issues and name not in state["green"]:
        notify(f"🟢 {prefix} — Connected and recording", name == "PRE_MARKET")
        state["green"].append(name)
        save(state)


def in_window():
    return subprocess.run([str(BASE / "window")], check=False).returncode == 0


def main():
    token, chat = credentials()
    if sys.argv[1:] == ["--check-config"]:
        return
    if not in_window():
        return
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    observation = observe()
    free = shutil.disk_usage(BASE / "data").free / 2**30
    now = datetime.now(CHICAGO)
    if not in_window():
        return
    check(now, free, observation, state,
          lambda text, silent: send(token, chat, text, silent),
          lambda: subprocess.run(["systemctl", "--no-block", "restart", UNIT], check=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # HTTP exception details may contain the bot token.
        sys.exit(f"Collector watchdog failed ({type(error).__name__})")
