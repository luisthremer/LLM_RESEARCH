import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugin"
sys.path.insert(0, str(PLUGIN))
import event_log  # noqa: E402

FIELDS = ["session_id", "timestamp", "event", "handover_type", "approx_size", "injected"]


class EventLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Path(self.tmp.name)
        os.environ["CLAUDE_CONFIG_DIR"] = self.cfg.as_posix()
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR")
        self.path = self.cfg / "handover-plugin" / "events.jsonl"

    def lines(self):
        return self.path.read_text().splitlines()

    def test_each_event_type_writes_exactly_one_line_in_fixed_format(self):
        for i, event in enumerate(event_log.EVENTS, start=1):
            event_log.log_event("s1", event, "script", "x" * 40, event == "handover_injected")
            lines = self.lines()
            self.assertEqual(len(lines), i)
            rec = json.loads(lines[-1])
            self.assertEqual(list(rec), FIELDS)
            self.assertEqual(rec["session_id"], "s1")
            self.assertEqual(rec["event"], event)
            self.assertEqual(rec["handover_type"], "script")
            self.assertEqual(rec["approx_size"], 10)
            self.assertIs(rec["injected"], event == "handover_injected")
            self.assertRegex(rec["timestamp"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")

    def test_event_types(self):
        self.assertEqual(
            event_log.EVENTS,
            ["session_start", "session_end", "handover_written", "handover_injected", "handover_skipped"],
        )

    def test_unknown_event_rejected_and_nothing_written(self):
        with self.assertRaises(ValueError):
            event_log.log_event("s1", "bogus")
        self.assertFalse(self.path.exists())

    def test_size_defaults_to_zero_without_text(self):
        event_log.log_event("s1", "session_start")
        rec = json.loads(self.lines()[0])
        self.assertEqual((rec["approx_size"], rec["handover_type"], rec["injected"]), (0, None, False))

    def test_log_survives_uninstall_unless_purge(self):
        event_log.log_event("s1", "session_end")
        script = (PLUGIN / "uninstall.py").as_posix()
        subprocess.run([sys.executable, script], check=True, capture_output=True)
        self.assertEqual(len(self.lines()), 1)
        subprocess.run([sys.executable, script, "--purge"], check=True, capture_output=True)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
