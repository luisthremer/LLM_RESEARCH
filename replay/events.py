"""Read the plugin event log (see plugin/event_log.py) and split sessions by it.

Rules:
- With plugin: the session ID has at least one event in the log (any event type).
  Every other session is without plugin.
- Handover sizes: approx_size of `handover_written` events, overall and per
  handover_type (a null type is listed as "unknown"). mean is rounded to 2 decimals.
- Measured default: the overall mean rounded to an int, or None if there is none.
- Lines that are not JSON objects with a string session_id and an event are skipped
  and counted. A missing file is an empty log.
"""
import json
from pathlib import Path


def read_events(path):
    events, skipped = [], 0
    p = Path(path)
    if p.is_file():
        for line in p.read_text(errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if not isinstance(rec, dict) or not isinstance(rec["session_id"], str) or "event" not in rec:
                    raise ValueError
            except (ValueError, KeyError):
                skipped += 1
                continue
            events.append(rec)
    return events, skipped


def _stats(sizes):
    if not sizes:
        return {"count": 0, "mean": None, "min": None, "max": None}
    return {"count": len(sizes), "mean": round(sum(sizes) / len(sizes), 2), "min": min(sizes), "max": max(sizes)}


def handover_sizes(events):
    sizes, by_type = [], {}
    for e in events:
        size = e.get("approx_size")
        if e["event"] != "handover_written" or isinstance(size, bool) or not isinstance(size, int):
            continue
        sizes.append(size)
        by_type.setdefault(e.get("handover_type") or "unknown", []).append(size)
    measured = round(sum(sizes) / len(sizes)) if sizes else None
    return {"overall": _stats(sizes), "by_type": {t: _stats(v) for t, v in sorted(by_type.items())}}, measured
