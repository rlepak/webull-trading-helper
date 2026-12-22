import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import watchdog as w


class WatchdogTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        state = patch.object(w, "STATE", Path(folder.name) / "state.json")
        state.start()
        self.addCleanup(state.stop)
        self.notify = Mock()
        self.restart = Mock()
        self.now = datetime(2026, 12, 22, 9, 0, tzinfo=w.CHICAGO)

    def tick(self, free=50, active="active", missing=False, **fields):
        ts = self.now.timestamp()
        reports = []
        for i in range(4):
            data = dict(session=w.session(self.now)[0], selected="20", connected="true",
                        recording="RUNNING", lastGainersSuccessAgeSeconds="2",
                        lastEventAgeSeconds="1", eventsSinceReport="100", rejectedSinceReport="0",
                        writtenTotal=str(100 * i))
            data.update(fields)
            reports.append((ts - 900 + 300 * i, data))
        state = json.loads(w.STATE.read_text()) if w.STATE.exists() else {}
        w.check(self.now, free, (active, "run", ts - 3600, [] if missing else reports),
                state, self.notify, self.restart)

    def test_sessions(self):
        for hour, minute, silent in [(3, 5, True), (8, 35, False), (15, 5, False)]:
            self.now = self.now.replace(hour=hour, minute=minute)
            self.tick()
            self.tick()
            self.assertEqual(self.notify.call_args.args[1], silent)
        self.assertEqual(self.notify.call_count, 3)

    def test_notification_date(self):
        self.now = self.now.replace(hour=13, minute=57)
        self.tick()
        self.notify.assert_called_once_with(
            "🟢 Webull 2026-12-22 13:57 CST · Regular market — Connected and recording", False)
        self.now = self.now.replace(year=2027, month=7, day=6, hour=19)
        self.tick(free=4)
        self.assertIn("2027-07-06 19:57 CDT · Aftermarket", self.notify.call_args.args[0])

    def test_delay(self):
        self.now = self.now.replace(hour=8, minute=34)
        self.tick()
        self.notify.assert_not_called()

    def test_alerts(self):
        for fields in [dict(selected="0"), dict(connected="false"), dict(recording="DISABLED"),
                       dict(lastEventAgeSeconds="300"), dict(lastGainersSuccessAgeSeconds="301"),
                       dict(rejectedSinceReport="2"), dict(writtenTotal="1"), dict(missing=True)]:
            with self.subTest(fields=fields):
                w.STATE.unlink(missing_ok=True)
                self.notify.reset_mock()
                self.tick(**fields)
                self.tick(**fields)
                self.notify.assert_called_once()
                self.assertNotIn("🟢", self.notify.call_args.args[0])
                self.tick()
                self.assertIn("Recovered", self.notify.call_args_list[1].args[0])
                self.restart.assert_not_called()

    def test_disk_escalation(self):
        for free in [14, 14, 4, 4, 8]:
            self.tick(free=free)
        self.assertEqual(self.notify.call_count, 2)
        self.tick()
        self.assertIn("Recovered", self.notify.call_args_list[2].args[0])

    def test_restarts(self):
        self.tick(free=4, recording="FAILED")
        self.restart.assert_not_called()
        self.tick(recording="FAILED")
        self.tick(recording="FAILED")
        self.restart.assert_called_once()
        for _ in range(4):
            self.tick()
            self.tick(active="inactive")
            self.tick(active="inactive")
        self.assertEqual(self.restart.call_count, 3)

    def test_retry(self):
        self.notify.side_effect = OSError
        with self.assertRaises(OSError):
            self.tick(recording="FAILED")
        self.notify.side_effect = None
        self.tick(recording="FAILED")
        self.assertEqual(self.notify.call_count, 2)
        self.restart.assert_called_once()

    @patch.object(w, "output", return_value="ActiveState=active\nInvocationID=abc\nExecMainStartTimestampMonotonic=1000000")
    @patch.object(Path, "read_text", return_value="600.00 123.45")
    @patch.object(w.subprocess, "run")
    def test_journal(self, journal, uptime, show):
        journal.return_value.returncode = 0
        journal.return_value.stdout = "\n".join(json.dumps({
            "__REALTIME_TIMESTAMP": str(t * 1000000),
            "MESSAGE": "INFO Health session=DAY_1 connected=true selected=20"
        }) for t in (600, 300))
        active, run, started, reports = w.observe()
        self.assertIn("_SYSTEMD_INVOCATION_ID=abc", journal.call_args.args[0])
        self.assertEqual(reports[0][0], 300)
        self.assertEqual(reports[-1][1]["session"], "DAY_1")

    @patch.object(w, "urlopen")
    def test_telegram(self, post):
        post.return_value.__enter__.return_value.read.return_value = b'{"ok":true}'
        w.send("fake", "1", "test", True)
        self.assertTrue(json.loads(post.call_args.args[0].data)["disable_notification"])

    @patch.object(w, "credentials", return_value=("fake", "1"))
    @patch.object(w, "in_window", return_value=False)
    @patch.object(w, "observe")
    def test_closed(self, observe, window, credentials):
        w.main()
        observe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
