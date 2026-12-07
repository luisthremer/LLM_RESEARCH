"""Startup injection rules (#16). Synthetic data, temp config dir, throwaway git repos."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "plugin" / "hooks" / "session_start.py"
sys.path.insert(0, str(ROOT / "plugin"))


def git(cwd, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
                   cwd=cwd, check=True, capture_output=True)


class StartupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        self.cfg = base / "cfg"
        self.data = self.cfg / "handover-plugin"
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.cfg), HANDOVER_MAX_WAIT_S="0.3")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.cfg)
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR", None)
        import handover
        self.handover = handover
        self.repo = self.make_repo(base / "repo")
        self.cwd = self.repo
        self.folder = handover.handover_dir(str(self.repo), "s1")

    def make_repo(self, path):
        path.mkdir()
        git(path, "init", "-q", "-b", "main")
        git(path, "commit", "-q", "--allow-empty", "-m", "x")
        return path

    def store(self, type, body, folder=None, branch="main"):
        return self.handover.write_handover(folder or self.folder, type, body, branch)

    def age(self, hours, folder=None, type="script"):
        f = (folder or self.folder) / (type + ".md")
        lines = f.read_text().split("\n")
        ts = datetime.now(timezone.utc) - timedelta(hours=hours)
        lines[1] = "timestamp: " + ts.isoformat(timespec="seconds")
        f.write_text("\n".join(lines))

    def other_branch_folder(self):
        git(self.repo, "checkout", "-q", "-b", "feat-y")
        f = self.handover.handover_dir(str(self.repo), "s1")
        git(self.repo, "checkout", "-q", "main")
        return f

    def run_hook(self, source="startup"):
        stdin = json.dumps({"session_id": "s1", "cwd": str(self.cwd), "source": source})
        r = subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True,
                           text=True, env=self.env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def context(self, out):
        o = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(o["hookEventName"], "SessionStart")
        return o["additionalContext"]

    def events(self):
        p = self.data / "events.jsonl"
        return [json.loads(l)["event"] for l in p.read_text().splitlines()] if p.exists() else []

    def write_settings(self, text):
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "settings.json").write_text(text)

    def test_recent_same_branch_injected_with_header(self):
        self.store("script", "BODY")
        text = self.context(self.run_hook())
        self.assertTrue(text.startswith("---\ntimestamp: 20"))
        self.assertIn("branch: main\ntype: script\n---\n", text)
        self.assertIn("BODY", text)
        self.assertEqual(self.events(), ["session_start", "handover_injected"])

    def test_other_branch_not_injected_path_named(self):
        other = self.other_branch_folder()
        self.store("script", "OTHERBODY", folder=other, branch="feat-y")
        text = self.context(self.run_hook())
        self.assertNotIn("OTHERBODY", text)
        self.assertIn(str(other / "script.md"), text)
        self.assertIn("other branch", text)
        self.assertEqual(len(text.splitlines()), 1)
        self.assertEqual(self.events(), ["session_start", "handover_skipped"])

    def test_stale_not_injected_path_named(self):
        self.store("script", "OLDBODY")
        self.age(30)
        text = self.context(self.run_hook())
        self.assertNotIn("OLDBODY", text)
        self.assertIn(str(self.folder / "script.md"), text)
        self.assertIn("stale", text)
        self.assertEqual(self.events(), ["session_start", "handover_skipped"])

    def test_window_configurable(self):
        self.store("script", "BODY")
        self.age(30)
        self.write_settings('{"staleness_hours": 48}')
        self.assertIn("BODY", self.context(self.run_hook()))
        self.write_settings('{"staleness_hours": 1}')
        self.age(2)
        self.assertIn("stale", self.context(self.run_hook()))

    def test_selected_type_used(self):
        self.store("script", "S")
        self.store("model", "M")
        self.write_settings('{"inject_type": "model"}')
        self.assertIn("type: model", self.context(self.run_hook()))

    def test_nothing_stored_no_output(self):
        self.assertEqual(self.run_hook(), "")
        self.assertEqual(self.events(), ["session_start", "handover_skipped"])

    def test_resume_compact_inject_nothing(self):
        self.store("script", "BODY")
        for src in ("resume", "compact"):
            self.assertEqual(self.run_hook(src), "")

    def test_files_not_modified(self):
        self.store("script", "BODY")
        before = (self.folder / "script.md").read_bytes()
        self.run_hook()
        self.assertEqual((self.folder / "script.md").read_bytes(), before)

    def test_outside_git_nothing_found(self):
        self.cwd = Path(self.tmp.name).resolve() / "plain"
        self.cwd.mkdir()
        self.assertEqual(self.run_hook(), "")

    def test_other_project_ignored(self):
        other = self.make_repo(Path(self.tmp.name).resolve() / "repo2")
        self.store("script", "X", folder=self.handover.handover_dir(str(other), "s1"))
        self.assertEqual(self.run_hook(), "")

    def test_project_dirs_lists_branch_folders(self):
        other = self.other_branch_folder()
        self.store("script", "A")
        self.store("script", "B", folder=other, branch="feat-y")
        self.assertEqual(set(self.handover.project_dirs(str(self.repo))), {self.folder, other})
        self.assertEqual(self.handover.project_dirs(str(self.cwd / "nope")), [])


if __name__ == "__main__":
    unittest.main()
