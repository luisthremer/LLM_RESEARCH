"""Plugin settings (standard library only): <data_dir>/settings.json.

Keys (all optional; missing file, bad JSON or bad values fall back to the defaults):
  inject_type      "script" (default) or "model": which handover is injected after /clear
  staleness_hours  number, default 24: used by the startup rules (ticket #16)
"""
import json

from _common import data_dir

DEFAULTS = {"inject_type": "script", "staleness_hours": 24}


def read_settings():
    try:
        d = json.loads((data_dir() / "settings.json").read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def inject_type():
    v = read_settings().get("inject_type")
    return v if v in ("script", "model") else DEFAULTS["inject_type"]


def staleness_hours():
    v = read_settings().get("staleness_hours")
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
    return v if ok else DEFAULTS["staleness_hours"]
