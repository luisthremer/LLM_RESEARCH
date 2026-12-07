#!/usr/bin/env python3
"""Install: register the plugin's hooks and /handover command in the Claude config folder."""
import json
import shutil

from _common import PLUGIN_DIR, config_dir, load_settings, save_settings, strip_ours


def main():
    cfg = config_dir()
    settings = load_settings(cfg)
    strip_ours(settings)  # idempotent: re-install replaces, never duplicates
    template = (PLUGIN_DIR / "hooks" / "hooks.json").read_text()
    ours = json.loads(template.replace("{PLUGIN_DIR}", str(PLUGIN_DIR)))["hooks"]
    hooks = settings.setdefault("hooks", {})
    for event, groups in ours.items():
        hooks.setdefault(event, []).extend(groups)
    save_settings(cfg, settings)
    (cfg / "commands").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PLUGIN_DIR / "commands" / "handover.md", cfg / "commands" / "handover.md")
    print(f"Installed handover plugin into {cfg}")


if __name__ == "__main__":
    main()
