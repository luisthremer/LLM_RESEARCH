import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugin"
EVENTS = ["SessionStart", "SessionEnd", "UserPromptSubmit", "PostToolUse"]


def run(script, config_dir, *args):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
    env["CLAUDE_CONFIG_DIR"] = str(config_dir)
    return subprocess.run([sys.executable, str(PLUGIN / script), *args],
                          env=env, capture_output=True, text=True, check=True)


def ours(settings):
    """All hook handlers registered by the plugin, by event."""
    found = {}
    for event, groups in settings.get("hooks", {}).items():
        for g in groups:
            for h in g["hooks"]:
                if "handover-plugin" in h["command"]:
                    found.setdefault(event, []).append((g.get("matcher"), h))
    return found


class InstallTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.cfg = Path(self._tmp.name)
        self.data = self.cfg / "handover-plugin"

    def settings(self):
        return json.loads((self.cfg / "settings.json").read_text())

    def test_installed_command_has_filled_script_path(self):
        run("install.py", self.cfg)
        text = (self.cfg / "commands" / "handover.md").read_text()
        self.assertNotIn("{PLUGIN_DIR}", text)
        self.assertIn(shlex.quote(str(PLUGIN / "write_model_handover.py")), text)
        self.assertIn("allowed-tools: Bash(", text)
        for section in ["Goal", "Current state", "Files touched", "Decisions", "Open items", "Next step"]:
            self.assertIn(section, text)

    def test_install_registers_hooks_and_command(self):
        run("install.py", self.cfg)
        found = ours(self.settings())
        self.assertEqual(sorted(found), sorted(EVENTS))
        self.assertEqual(found["PostToolUse"][0][0], "Edit|Write|MultiEdit|NotebookEdit")
        self.assertGreater(found["SessionEnd"][0][1]["timeout"], 1.5)
        self.assertTrue((self.cfg / "commands" / "handover.md").is_file())

    def test_install_twice_does_not_duplicate_and_keeps_foreign_hooks(self):
        foreign = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo mine"}]}]},
                   "theme": "dark"}
        (self.cfg / "settings.json").write_text(json.dumps(foreign))
        run("install.py", self.cfg)
        run("install.py", self.cfg)
        s = self.settings()
        self.assertEqual(len(ours(s)["SessionStart"]), 1)
        self.assertEqual(s["theme"], "dark")
        self.assertEqual(len(s["hooks"]["SessionStart"]), 2)

    def test_uninstall_leaves_no_hooks_or_commands_but_keeps_foreign(self):
        foreign = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
        (self.cfg / "settings.json").write_text(json.dumps(foreign))
        run("install.py", self.cfg)
        run("uninstall.py", self.cfg)
        s = self.settings()
        self.assertEqual(ours(s), {})
        self.assertEqual(list(s["hooks"]), ["SessionStart"])
        self.assertFalse((self.cfg / "commands" / "handover.md").exists())

    def test_uninstall_keeps_data_and_purge_removes_it(self):
        run("install.py", self.cfg)
        (self.data / "handovers").mkdir(parents=True)
        (self.data / "handovers" / "p-main.script.md").write_text("x")
        (self.data / "events.jsonl").write_text("{}\n")
        run("uninstall.py", self.cfg)
        self.assertTrue((self.data / "handovers" / "p-main.script.md").exists())
        self.assertTrue((self.data / "events.jsonl").exists())
        run("uninstall.py", self.cfg, "--purge")
        self.assertFalse(self.data.exists())

    def test_uninstall_on_clean_dir_is_harmless(self):
        run("uninstall.py", self.cfg)

    def test_no_auto_loaded_hooks_json_only_install_registers_hooks(self):
        self.assertFalse((PLUGIN / "hooks" / "hooks.json").exists())
        self.assertTrue((PLUGIN / "hooks.template.json").is_file())

    def test_install_from_path_with_quote_and_space(self):
        root = self.cfg / "it's a dir"
        shutil.copytree(PLUGIN, root / "plugin")
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.cfg / "c")}
        subprocess.run([sys.executable, str(root / "plugin" / "install.py")], env=env, check=True,
                       capture_output=True)
        s = json.loads((self.cfg / "c" / "settings.json").read_text())
        found = ours(s)
        self.assertEqual(sorted(found), sorted(EVENTS))
        for event, items in found.items():
            for _, h in items:
                argv = shlex.split(h["command"])
                self.assertTrue(argv[1].startswith(str((root / "plugin").resolve())), argv)
                r = subprocess.run(h["command"], shell=True, input="{}", capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, (event, r.stderr))

    def test_hook_stubs_run_and_exit_zero(self):
        for name in ["session_start", "session_end", "user_prompt_submit", "post_tool_use"]:
            r = subprocess.run([sys.executable, str(PLUGIN / "hooks" / f"{name}.py")],
                               input="{}", capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, name)


if __name__ == "__main__":
    unittest.main()
