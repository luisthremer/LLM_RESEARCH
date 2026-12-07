#!/usr/bin/env python3
"""SessionStart: inject the handover after /clear. Never fails, exit 0, no stderr.

Assumed input (unverified, see README): session_id, cwd, source (clear, startup, resume,
compact). Injection assumed via stdout JSON hookSpecificOutput.additionalContext.
One handler per source in HANDLERS; ticket #16 adds its startup handler there.
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MAX_WAIT_ENV = "HANDOVER_MAX_WAIT_S"
DEFAULT_MAX_WAIT = 3.0
POLL_S = 0.05


def max_wait():
    try:
        return max(0.0, float(os.environ[MAX_WAIT_ENV]))
    except (KeyError, ValueError):
        return DEFAULT_MAX_WAIT


def wait_for_write(folder, type):
    """Poll while a write of that type is running. True if no write is in progress."""
    import handover
    deadline = time.monotonic() + max_wait()
    while handover.write_in_progress(folder, type):
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_S)
    return True


def emit(text):
    out = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}
    json.dump(out, sys.stdout)


def header(h):
    return "---\ntimestamp: %s\nbranch: %s\ntype: %s\n---\n" % (h["timestamp"], h["branch"], h["type"])


def handle_clear(sid, cwd):
    import handover
    import settings
    from event_log import log_event
    type = settings.inject_type()
    folder = handover.handover_dir(cwd, sid)
    h = None
    if wait_for_write(folder, type):
        h = handover.read_handover(folder, type)
    if h is None:
        log_event(sid, "handover_skipped", type)
        return
    text = header(h) + h["text"]
    emit(text)
    log_event(sid, "handover_injected", type, text, injected=True)


def handle_startup(sid, cwd):
    pass  # ticket #16


HANDLERS = {"clear": handle_clear, "startup": handle_startup}


def main():
    from event_log import log_event
    data = json.loads(sys.stdin.read())
    sid, cwd, source = data.get("session_id"), data.get("cwd"), data.get("source")
    log_event(sid, "session_start")
    handler = HANDLERS.get(source)  # resume, compact, unknown: inject nothing
    if handler:
        handler(sid, cwd)


try:
    main()
except Exception:
    pass
