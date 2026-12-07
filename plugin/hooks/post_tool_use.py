#!/usr/bin/env python3
"""PostToolUse: record each edited file path once. Never fails, never prints."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main():
    import sidefiles
    data = json.loads(sys.stdin.read())
    ti = data.get("tool_input")
    if not isinstance(ti, dict):
        return
    sidefiles.record_path(data.get("session_id"), ti.get("file_path") or ti.get("notebook_path"))


try:
    main()
except Exception:
    pass
