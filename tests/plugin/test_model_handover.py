import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugin"
BODY = "\n\n".join("## %s\nsynthetic text" % s for s in
                   ["Goal", "Current state", "Files touched", "Decisions", "Open items", "Next step"]) + "\n"


class ModelHandoverTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.cfg = Path(self._tmp.name) / "cfg"
        self.proj = Path(self._tmp.name) / "proj"
        self.proj.mkdir()
        self.data = self.cfg / "handover-plugin"

    def write(self, body, *args, cwd=None):
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "CLAUDE_SESSION_ID")}
        env["CLAUDE_CONFIG_DIR"] = str(self.cfg)
        env.update(self.extra_env)
        return subprocess.run([sys.executable, str(PLUGIN / "write_model_handover.py"),
                               "--cwd", str(cwd or self.proj), *args],
                              input=body, env=env, capture_output=True, text=True, check=True)

    extra_env = {}

    def folder(self):
        (f,) = list((self.data / "handovers").iterdir())
        return f

    def events(self):
        return [json.loads(l) for l in (self.data / "events.jsonl").read_text().splitlines()]

    def test_writes_model_md_with_header_and_leaves_script_md(self):
        folder = self.data / "handovers" / "session-s1"
        folder.mkdir(parents=True)
        (folder / "script.md").write_bytes(b"---\nSCRIPT\xc3\xa4\n")
        before = (folder / "script.md").read_bytes()
        self.write(BODY, "--session-id", "s1")
        text = (folder / "model.md").read_text()
        self.assertTrue(text.startswith("---\ntimestamp: "))
        self.assertIn("type: model\n---\n## Goal", text)
        self.assertEqual((folder / "script.md").read_bytes(), before)

    def test_reports_size_and_logs_event(self):
        r = self.write(BODY, "--session-id", "s1")
        text = (self.folder() / "model.md").read_text()
        self.assertIn("%d tokens" % (len(text) // 4), r.stdout)
        self.assertIn("not truncated", r.stdout)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        (e,) = self.events()
        self.assertEqual((e["event"], e["handover_type"], e["session_id"]), ("handover_written", "model", "s1"))
        self.assertEqual(e["approx_size"], len(text) // 4)

    def test_over_cap_is_truncated(self):
        r = self.write("x" * 20000, "--session-id", "s1")
        body = (self.folder() / "model.md").read_text().split("---\n", 2)[2]
        self.assertEqual(len(body), 8000)
        self.assertTrue(body.endswith("[truncated]"))
        self.assertIn("truncated", r.stdout)
        self.assertNotIn("not truncated", r.stdout)

    def test_without_session_id_keys_by_project_and_branch(self):
        subprocess.run(["git", "init", "-q", "-b", "feat", str(self.proj)], check=True)
        self.write(BODY)
        self.assertIn("--feat-", self.folder().name)
        self.assertEqual(self.events()[0]["session_id"], "unknown")
        self.assertIn("branch: feat\n", (self.folder() / "model.md").read_text())

    def test_session_id_from_env(self):
        self.extra_env = {"CLAUDE_SESSION_ID": "envsid"}
        self.write(BODY)
        self.assertEqual(self.events()[0]["session_id"], "envsid")
        self.assertEqual(self.folder().name, "session-envsid")


if __name__ == "__main__":
    unittest.main()
