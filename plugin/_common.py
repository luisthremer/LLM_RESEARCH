"""Shared helpers for install.py and uninstall.py (Python standard library only)."""
import json
import os
from pathlib import Path

MARKER = "handover-plugin"
PLUGIN_DIR = Path(__file__).resolve().parent


def config_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def data_dir():
    """Handover files and event log live here, outside the repo."""
    return config_dir() / MARKER


def load_settings(cfg):
    p = cfg / "settings.json"
    return json.loads(p.read_text()) if p.exists() else {}


def save_settings(cfg, settings):
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "settings.json").write_text(json.dumps(settings, indent=2) + "\n")


def strip_ours(settings):
    """Remove every hook handler carrying the marker; drop emptied groups/events."""
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        groups = []
        for g in hooks[event]:
            g["hooks"] = [h for h in g["hooks"] if MARKER not in h.get("command", "")]
            if g["hooks"]:
                groups.append(g)
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    if "hooks" in settings and not hooks:
        del settings["hooks"]
