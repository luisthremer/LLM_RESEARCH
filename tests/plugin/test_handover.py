import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "plugin" / "hooks" / "session_end.py"
sys.path.insert(0, str(ROOT / "plugin"))

SECTIONS = ["## Goal", "## Current state", "## Files touched", "## Decisions",
            "## Open items", "## Next step"]
NA = "not available in script handover"


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


class HandoverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        self.cfg = base / "cfg"
        self.repo = base / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("one\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "first commit")
        self.data = self.cfg / "handover-plugin"

    def session(self, sid, prompts, paths=()):
        d = self.data / "sessions" / sid
        d.mkdir(parents=True)
        (d / "prompts.jsonl").write_text("".join(json.dumps({"prompt": p}) + "\n" for p in prompts))
        (d / "edited_paths.txt").write_text("".join(p + "\n" for p in paths))

    def end(self, sid, cwd, reason="other", raw=None):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.cfg))
        stdin = raw if raw is not None else json.dumps({"session_id": sid, "cwd": str(cwd), "reason": reason})
        r = subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True,
                           text=True, env=env)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def files(self, name="script.md"):
        return list((self.data / "handovers").glob("*/" + name))

    def events(self):
        f = self.data / "events.jsonl"
        return [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []

    def test_sections_in_order_with_content(self):
        self.session("s1", ["build the widget", "second", "third", "fourth"], ["/x/a.py"])
        (self.repo / "a.txt").write_text("one\ntwo\n")
        self.end("s1", self.repo)
        text = self.files()[0].read_text()
        pos = [text.index(s) for s in SECTIONS]
        self.assertEqual(pos, sorted(pos))
        self.assertIn("build the widget", text)
        self.assertIn("/x/a.py", text)
        self.assertIn("branch: main", text)
        self.assertIn("a.txt", text)
        self.assertIn("first commit", text)
        self.assertEqual(text.count(NA), 2)
        self.assertIn("type: script", text)
        self.assertIn("timestamp: ", text)

    def test_short_prompts_use_last_three(self):
        self.session("s2", ["implement login", "ok", "continue", "ok", "yes"])
        self.end("s2", self.repo)
        text = self.files()[0].read_text()
        state = text.split("## Current state")[1].split("## Files touched")[0]
        self.assertIn("continue", state)
        self.assertIn("yes", state)
        self.assertNotIn("implement login", state)
        self.assertIn("implement login", text.split("## Goal")[1].split("## Current state")[0])

    def test_large_diff_is_stat_only(self):
        self.session("s3", ["go"])
        for i in range(40):
            (self.repo / ("f%d.txt" % i)).write_text("x\n" * 50)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "many files")
        for i in range(40):
            (self.repo / ("f%d.txt" % i)).write_text("y\n" * (i + 1))
        self.end("s3", self.repo)
        text = self.files()[0].read_text()
        self.assertNotIn("@@", text)
        self.assertNotIn("+y", text)
        self.assertIn("40 files changed", text)
        self.assertLess(text.count(".txt |"), 15)

    def test_every_reason(self):
        for i, reason in enumerate(["clear", "logout", "prompt_input_exit",
                                    "bypass_permissions_disabled", "other", "weird"]):
            self.session("r%d" % i, ["hi"])
            self.end("r%d" % i, self.repo, reason=reason)
        self.assertEqual(len(self.events()), 12)
        self.assertEqual(len(self.files()), 1)  # same project+branch key

    def test_empty_session_keeps_good_script_md(self):
        self.session("good", ["build the widget"], ["/x/a.py"])
        self.end("good", self.repo)
        before = self.files()[0].read_text()
        n = len(self.events())
        self.session("empty", [], [])
        self.end("empty", self.repo, reason="clear")
        self.assertEqual(self.files()[0].read_text(), before)
        new = self.events()[n:]
        self.assertEqual([e["event"] for e in new], ["session_end"])

    def test_non_git_cwd_keys_by_session(self):
        plain = Path(self.tmp.name) / "plain"
        plain.mkdir()
        self.session("sess9", ["hello"])
        self.end("sess9", plain)
        f = self.files()[0]
        self.assertEqual(f.parent.name, "session-sess9")
        self.assertIn("not a git repo", f.read_text())

    def test_detached_head(self):
        git(self.repo, "checkout", "-q", "--detach")
        self.session("s4", ["hi"])
        self.end("s4", self.repo)
        self.assertIn("branch: detached", self.files()[0].read_text())

    def test_events_logged(self):
        self.session("s5", ["hi"])
        self.end("s5", self.repo)
        ev = self.events()
        self.assertEqual([(e["event"], e["handover_type"]) for e in ev],
                         [("handover_written", "script"), ("session_end", None)])
        self.assertGreater(ev[0]["approx_size"], 0)

    def test_truncated_with_marker(self):
        self.session("s6", ["g"], ["/p/" + "x" * 200 + str(i) for i in range(100)])
        self.end("s6", self.repo)
        body = self.files()[0].read_text().split("---\n", 2)[2]
        self.assertLessEqual(len(body), 8000)
        self.assertIn("[truncated]", body)

    def test_defensive_bad_input(self):
        for raw in ["", "not json", "[]", json.dumps({"session_id": "../x", "cwd": "/nonexistent"}),
                    json.dumps({"session_id": "nope", "cwd": 5})]:
            self.end("x", self.repo, raw=raw)

    def test_api_read_and_in_progress(self):
        import handover
        self.session("s7", ["hi"])
        self.end("s7", self.repo)
        d = self.files()[0].parent
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.cfg)
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR", None)
        self.assertEqual(handover.handover_dir(str(self.repo), "s7"), d)
        h = handover.read_handover(d, "script")
        self.assertEqual((h["type"], h["branch"]), ("script", "main"))
        self.assertRegex(h["timestamp"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")
        self.assertFalse(handover.write_in_progress(d, "script"))
        (d / ".writing.script").write_text("")
        self.assertTrue(handover.write_in_progress(d, "script"))
        self.assertFalse(handover.write_in_progress(d, "model"))
        self.assertIsNone(handover.read_handover(d, "model"))

    def test_template_timeout_documented(self):
        t = json.loads((ROOT / "plugin" / "hooks.template.json").read_text())
        self.assertEqual(t["hooks"]["SessionEnd"][0]["hooks"][0]["timeout"], 30)
        self.assertIn("30 s", (ROOT / "plugin" / "README.md").read_text())


if __name__ == "__main__":
    unittest.main()
