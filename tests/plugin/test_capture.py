import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[2] / "plugin" / "hooks"


class CaptureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Path(self.tmp.name)
        self.sess = self.cfg / "handover-plugin" / "sessions" / "s1"

    def run_hook(self, name, stdin):
        if not isinstance(stdin, str):
            stdin = json.dumps(stdin)
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.cfg))
        r = subprocess.run([sys.executable, str(HOOKS / name)], input=stdin,
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0)
        self.assertEqual((r.stdout, r.stderr), ("", ""))

    def edit(self, path, key="file_path", tool="Edit"):
        self.run_hook("post_tool_use.py", {"session_id": "s1", "tool_name": tool,
                                           "tool_input": {key: path}})

    def paths(self):
        f = self.sess / "edited_paths.txt"
        return f.read_text().splitlines() if f.exists() else []

    def prompts(self):
        f = self.sess / "prompts.jsonl"
        return [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []

    def test_repeated_edits_give_one_entry(self):
        self.edit("/x/a.py")
        self.edit("/x/a.py")
        self.edit("/x/b.py", tool="Write")
        self.assertEqual(self.paths(), ["/x/a.py", "/x/b.py"])

    def test_notebook_path(self):
        self.edit("/x/n.ipynb", key="notebook_path", tool="NotebookEdit")
        self.assertEqual(self.paths(), ["/x/n.ipynb"])

    def test_long_prompt_truncated_to_300(self):
        self.run_hook("user_prompt_submit.py", {"session_id": "s1", "prompt": "a" * 500})
        self.assertEqual(self.prompts(), [{"prompt": "a" * 300}])

    def test_prompt_newlines_stay_on_one_line(self):
        self.run_hook("user_prompt_submit.py", {"session_id": "s1", "prompt": "one\ntwo"})
        self.run_hook("user_prompt_submit.py", {"session_id": "s1", "prompt": "three"})
        self.assertEqual([p["prompt"] for p in self.prompts()], ["one\ntwo", "three"])

    def test_odd_input_is_silent_and_writes_nothing(self):
        for h in ("post_tool_use.py", "user_prompt_submit.py"):
            for bad in ["", "not json", "[]", "null", "{}",
                        json.dumps({"session_id": "s1", "tool_input": "x", "prompt": 5}),
                        json.dumps({"session_id": 7, "tool_input": {"file_path": 3}}),
                        json.dumps({"session_id": "../evil", "prompt": "p",
                                    "tool_input": {"file_path": "/a"}})]:
                self.run_hook(h, bad)
        self.assertEqual(self.paths(), [])
        self.assertEqual(self.prompts(), [])
        self.assertFalse((self.cfg / "evil").exists())
        self.assertFalse((self.cfg / "handover-plugin" / "evil").exists())


if __name__ == "__main__":
    unittest.main()
