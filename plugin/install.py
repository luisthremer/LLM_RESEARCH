#!/usr/bin/env python3
"""Install: register the plugin's hooks and /handover command in the Claude config folder."""
import json
import re
import shlex

from _common import PLUGIN_DIR, config_dir, load_settings, save_settings, strip_ours


def fill(node):
    """Substitute {PLUGIN_DIR}<rest> in the command strings of the parsed template,
    shell-quoted as one path word."""
    if isinstance(node, dict):
        return {k: fill(v) if k != "command" else
                re.sub(r"\{PLUGIN_DIR\}(\S*)", lambda m: shlex.quote(str(PLUGIN_DIR) + m.group(1)), v)
                for k, v in node.items()}
    if isinstance(node, list):
        return [fill(v) for v in node]
    return node


def fill_text(text):
    """Fill {PLUGIN_DIR} in the command file (not in `:*)` suffixes of allowed-tools)."""
    return re.sub(r"\{PLUGIN_DIR\}([^\s:)]*)", lambda m: shlex.quote(str(PLUGIN_DIR) + m.group(1)), text)


def main():
    cfg = config_dir()
    settings = load_settings(cfg)
    strip_ours(settings)  # idempotent: re-install replaces, never duplicates
    ours = fill(json.loads((PLUGIN_DIR / "hooks.template.json").read_text()))["hooks"]
    hooks = settings.setdefault("hooks", {})
    for event, groups in ours.items():
        hooks.setdefault(event, []).extend(groups)
    save_settings(cfg, settings)
    (cfg / "commands").mkdir(parents=True, exist_ok=True)
    cmd = (PLUGIN_DIR / "commands" / "handover.md").read_text()
    (cfg / "commands" / "handover.md").write_text(fill_text(cmd))
    print(f"Installed handover plugin into {cfg}")


if __name__ == "__main__":
    main()
