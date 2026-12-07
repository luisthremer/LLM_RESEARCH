#!/usr/bin/env python3
"""UserPromptSubmit: record each prompt (first 300 chars). Never fails, never prints."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main():
    import sidefiles
    data = json.loads(sys.stdin.read())
    sidefiles.record_prompt(data.get("session_id"), data.get("prompt"))


try:
    main()
except Exception:
    pass
