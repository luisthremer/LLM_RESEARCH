#!/usr/bin/env python3
"""SessionEnd: write the script handover. Never fails, never prints.

Assumed input (unverified, see README): session_id, cwd, reason. The reason is ignored:
the handover is written for every reason.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main():
    import handover
    import sidefiles
    data = json.loads(sys.stdin.read())
    sid = data.get("session_id")
    if sidefiles.session_dir(sid) is None:
        return
    handover.write_script_handover(sid, data.get("cwd"))


try:
    main()
except Exception:
    pass
