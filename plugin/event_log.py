"""Shared event log (standard library only). Used by the hooks (tickets #14-#17).

File: <config>/handover-plugin/events.jsonl, one JSON object per line, append only.
Fixed fields, in this order:
  session_id     string, Claude Code session ID
  timestamp      string, ISO 8601 UTC, seconds, e.g. 2026-01-01T12:00:00+00:00
  event          one of EVENTS
  handover_type  string ("script", "model") or null
  approx_size    integer, len(text) // 4 (characters divided by four); 0 without text
  injected       boolean, true if the handover was injected into the session
The log holds no prompt or file content, only these fields.
"""
import json
from datetime import datetime, timezone

from _common import data_dir

EVENTS = ["session_start", "session_end", "handover_written", "handover_injected", "handover_skipped"]
LOG_NAME = "events.jsonl"


def log_event(session_id, event, handover_type=None, text="", injected=False):
    if event not in EVENTS:
        raise ValueError(f"unknown event: {event}")
    record = {
        "session_id": session_id,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "event": event,
        "handover_type": handover_type,
        "approx_size": len(text) // 4,
        "injected": bool(injected),
    }
    d = data_dir()
    d.mkdir(parents=True, exist_ok=True)
    with open(d / LOG_NAME, "a") as f:
        f.write(json.dumps(record) + "\n")
