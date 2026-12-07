import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "plugin" / "hooks" / "session_start.py"
sys.path.insert(0, str(ROOT / "plugin"))


class SessionStartTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        self.cfg = base / "cfg"
        self.cwd = base / "work"  # not a git repo: key is session-<id>
        self.cwd.mkdir()
        self.data = self.cfg / "handover-plugin"
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.cfg), HANDOVER_MAX_WAIT_S="0.3")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.cfg)
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR", None)
        import handover
        self.handover = handover
        self.folder = handover.handover_dir(str(self.cwd), "s1")

    def store(self, type, body):
        return self.handover.write_handover(self.folder, type, body, "feat-x")

    def run_hook(self, source, raw=None, env=None):
        stdin = raw if raw is not None else json.dumps(
            {"session_id": "s1", "cwd": str(self.cwd), "source": source})
        r = subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True,
                           text=True, env=env or self.env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def events(self):
        p = self.data / "events.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

    def injected(self, out):
        o = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(o["hookEventName"], "SessionStart")
        return o["additionalContext"]

    def write_settings(self, text):
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "settings.json").write_text(text)

    def test_clear_injects_script_with_header(self):
        self.store("script", "SCRIPT BODY")
        self.store("model", "MODEL BODY")
        text = self.injected(self.run_hook("clear"))
        lines = text.splitlines()
        self.assertEqual(lines[0], "---")
        self.assertTrue(lines[1].startswith("timestamp: 20"))
        self.assertEqual(lines[2:5], ["branch: feat-x", "type: script", "---"])
        self.assertIn("SCRIPT BODY", text)
        self.assertNotIn("MODEL BODY", text)

    def test_resume_compact_startup_inject_nothing(self):
        self.store("script", "SCRIPT BODY")
        for src in ("resume", "compact", "startup", "bogus"):
            self.assertEqual(self.run_hook(src), "")
        self.assertEqual([e["event"] for e in self.events()], ["session_start"] * 4)

    def test_setting_selects_model(self):
        self.store("script", "SCRIPT BODY")
        self.store("model", "MODEL BODY")
        self.write_settings(json.dumps({"inject_type": "model"}))
        text = self.injected(self.run_hook("clear"))
        self.assertIn("type: model", text)
        self.assertIn("MODEL BODY", text)

    def test_bad_setting_falls_back_to_script(self):
        self.store("script", "SCRIPT BODY")
        self.write_settings("not json")
        self.assertIn("SCRIPT BODY", self.injected(self.run_hook("clear")))
        self.write_settings(json.dumps({"inject_type": "x"}))
        self.assertIn("SCRIPT BODY", self.injected(self.run_hook("clear")))

    def test_settings_accessors(self):
        import settings
        self.assertEqual((settings.inject_type(), settings.staleness_hours()), ("script", 24))
        self.write_settings(json.dumps({"staleness_hours": 6}))
        self.assertEqual(settings.staleness_hours(), 6)

    def test_missing_handover_outputs_nothing_and_logs_skip(self):
        self.assertEqual(self.run_hook("clear"), "")
        self.assertEqual([e["event"] for e in self.events()], ["session_start", "handover_skipped"])

    def test_wait_rule_lock_removed_mid_wait(self):
        self.store("script", "OLD BODY")
        lock = self.folder / ".writing.script"
        lock.write_text("")

        def finish():
            time.sleep(0.4)
            tmp = self.folder / ".t"
            tmp.write_text("---\ntimestamp: 2030-01-01T00:00:00+00:00\nbranch: feat-x\n"
                           "type: script\n---\nNEW BODY")
            os.replace(tmp, self.folder / "script.md")
            lock.unlink()

        th = threading.Thread(target=finish)
        th.start()
        env = dict(self.env, HANDOVER_MAX_WAIT_S="5")
        text = self.injected(self.run_hook("clear", env=env))
        th.join()
        self.assertIn("NEW BODY", text)
        self.assertNotIn("OLD BODY", text)
        self.assertIn("timestamp: 2030", text)

    def test_wait_timeout_skips(self):
        self.store("script", "OLD BODY")
        (self.folder / ".writing.script").write_text("")
        self.assertEqual(self.run_hook("clear"), "")
        ev = self.events()
        self.assertEqual([e["event"] for e in ev], ["session_start", "handover_skipped"])
        self.assertFalse(ev[1]["injected"])

    def test_events_on_inject(self):
        self.store("script", "SCRIPT BODY")
        text = self.injected(self.run_hook("clear"))
        ev = self.events()
        self.assertEqual([e["event"] for e in ev], ["session_start", "handover_injected"])
        self.assertTrue(ev[1]["injected"])
        self.assertEqual(ev[1]["handover_type"], "script")
        self.assertEqual(ev[1]["approx_size"], len(text) // 4)
        self.assertEqual(ev[0]["session_id"], "s1")

    def test_defensive_bad_input(self):
        for raw in ("", "not json", "[]", "{}", json.dumps({"source": "clear"})):
            self.assertEqual(self.run_hook("clear", raw=raw), "")


if __name__ == "__main__":
    unittest.main()
