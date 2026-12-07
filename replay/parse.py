"""Read session logs (JSONL) and count each API request once."""
import json
import re
from pathlib import Path

CATEGORIES = ["input", "output", "cache_read", "cache_write_5m", "cache_write_1h",
              "cache_write_unsplit"]


def _usage(record):
    """Normalise a raw usage dict to the five token categories."""
    u = record["message"]["usage"]
    split = u.get("cache_creation")
    if split:
        w5, w1 = split.get("ephemeral_5m_input_tokens", 0), split.get("ephemeral_1h_input_tokens", 0)
        wu = 0
    else:  # no lifetime split logged: report on its own, never guess a lifetime
        w5, w1, wu = 0, 0, u.get("cache_creation_input_tokens", 0)
    return {
        "input": u.get("input_tokens", 0),
        "output": u.get("output_tokens", 0),
        "cache_read": u.get("cache_read_input_tokens", 0),
        "cache_write_5m": w5,
        "cache_write_1h": w1,
        "cache_write_unsplit": wu,
    }


def read_requests(folder):
    """Return one request per requestId (the record with the largest usage).

    Each request is a dict: request_id, model, session_id, is_sidechain,
    version, timestamp plus the five token categories.
    """
    best = {}
    for path in sorted(Path(folder).rglob("*.jsonl")):
        with open(path, encoding="utf-8") as f:
            for lineno, line in enumerate(f):
                try:
                    rec = json.loads(line)
                    if rec.get("type") != "assistant" or not rec.get("requestId"):
                        continue
                    req = {
                        "request_id": rec["requestId"],
                        "model": rec["message"]["model"],
                        "session_id": rec.get("sessionId"),
                        "is_sidechain": rec.get("isSidechain", False),
                        "version": rec.get("version"),
                        "timestamp": rec.get("timestamp"),
                        "seq": (str(path), lineno),  # file order, for counterfactual replay
                        **_usage(rec),
                    }
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue  # malformed or non-usage line
                old = best.get(req["request_id"])
                if old is None or _size(req) >= _size(old):
                    if old is not None:
                        req["seq"] = min(req["seq"], old["seq"])
                    best[req["request_id"]] = req
                else:
                    old["seq"] = min(old["seq"], req["seq"])
    return list(best.values())


def _size(req):
    return sum(req[c] for c in CATEGORIES)


_COMMIT = re.compile(r"\bgit\s+commit\b")


def _blocks(rec):
    c = rec.get("message", {}).get("content")
    return c if isinstance(c, list) else [{"type": "text", "text": c}] if isinstance(c, str) else []


def read_markers(folder):
    """Restart points found in the log records: Bash `git commit` tool calls
    and /clear events. Returns dicts: session_id, kind ("git_commit" or
    "clear"), seq (same file order as request seq). Nothing is run against any repo."""
    out = []
    for path in sorted(Path(folder).rglob("*.jsonl")):
        with open(path, encoding="utf-8") as f:
            for lineno, line in enumerate(f):
                try:
                    rec = json.loads(line)
                    kinds = set()
                    for b in _blocks(rec):
                        if rec.get("type") == "assistant" and not rec.get("isSidechain") \
                                and b.get("type") == "tool_use" and b.get("name") == "Bash" \
                                and _COMMIT.search(b["input"].get("command", "")):
                            kinds.add("git_commit")
                        if rec.get("type") == "user" and b.get("type") == "text" \
                                and isinstance(b.get("text"), str) \
                                and ("<command-name>/clear</command-name>" in b["text"]
                                     or b["text"].strip() == "/clear"):
                            kinds.add("clear")
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                for k in sorted(kinds):
                    out.append({"session_id": rec.get("sessionId"), "kind": k,
                                "seq": (str(path), lineno)})
    return out
