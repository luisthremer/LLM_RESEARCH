"""Read session logs (JSONL) and count each API request once."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

CATEGORIES = ["input", "output", "cache_read", "cache_write_5m", "cache_write_1h",
              "cache_write_unsplit"]


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _usage(record):
    """Normalise a raw usage dict to the token categories (null fields count as 0)."""
    u = record["message"]["usage"]
    split = u.get("cache_creation") or {}
    w5, w1 = _num(split.get("ephemeral_5m_input_tokens")), _num(split.get("ephemeral_1h_input_tokens"))
    total = _num(u.get("cache_creation_input_tokens"))
    # whatever the split does not account for has no logged lifetime: report on its own, never guess
    wu = max(total - w5 - w1, 0)
    return {
        "input": _num(u.get("input_tokens")),
        "output": _num(u.get("output_tokens")),
        "cache_read": _num(u.get("cache_read_input_tokens")),
        "cache_write_5m": w5,
        "cache_write_1h": w1,
        "cache_write_unsplit": wu,
    }


def _epoch(ts):
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, TypeError, AttributeError):
        return None


def _lines(path):
    """Yield (seq, line) for each line; seq = (timestamp, path, lineno) orders records
    across files by time, with file and line only as tie-breaker. A line without a
    usable timestamp takes the time of the previous line of its file. Bad bytes are replaced."""
    last = 0.0
    with open(path, encoding="utf-8", errors="replace") as f:
        for lineno, line in enumerate(f):
            try:
                t = _epoch(json.loads(line).get("timestamp"))
            except (ValueError, AttributeError):
                t = None
            last = last if t is None else t
            yield (last, str(path), lineno), line


def read_requests(folder, stats=None):
    """Return one request per requestId (the record with the largest usage).

    Each request is a dict: request_id, model, session_id, is_sidechain,
    version, timestamp plus the token categories. If stats (a dict) is given,
    stats["skipped_lines"] counts lines that are not valid JSON or hold a malformed
    assistant record.
    """
    best = {}
    skipped = 0
    for path in sorted(Path(folder).rglob("*.jsonl")):
        for seq, line in _lines(path):
            if not line.strip():
                continue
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
                    "seq": seq,  # time order across files, for counterfactual replay
                    **_usage(rec),
                }
            except (ValueError, KeyError, TypeError, AttributeError):
                skipped += 1
                continue
            old = best.get(req["request_id"])
            if old is None or _size(req) >= _size(old):
                if old is not None:
                    req["seq"] = min(req["seq"], old["seq"])
                best[req["request_id"]] = req
            else:
                old["seq"] = min(old["seq"], req["seq"])
    if stats is not None:
        stats["skipped_lines"] = skipped
    return list(best.values())


def _size(req):
    return sum(req[c] for c in CATEGORIES)


_ARG = r"""(?:"[^"]*"|'[^']*'|\S+)"""
_COMMIT = re.compile(r"(?<![\w-])git(?:\s+(?:-[Cc]\s+" + _ARG + r"|--[\w-]+(?:=" + _ARG + r")?))*\s+commit(?![\w-])")
_END = re.compile(r"&&|\|\||[;|\n]")


def is_commit(command):
    """True if the command runs `git commit` (global options allowed before it);
    not `git commit-tree`, and not a `--dry-run` commit."""
    for m in _COMMIT.finditer(command):
        end = _END.search(command, m.end())
        if "--dry-run" not in command[m.end():end.start() if end else None].split():
            return True
    return False


def _blocks(rec):
    c = rec.get("message", {}).get("content")
    return c if isinstance(c, list) else [{"type": "text", "text": c}] if isinstance(c, str) else []


def read_markers(folder):
    """Restart points found in the log records: Bash `git commit` tool calls
    and /clear events. Returns dicts: session_id, kind ("git_commit" or
    "clear"), seq (same time order as request seq). Nothing is run against any repo."""
    out = []
    for path in sorted(Path(folder).rglob("*.jsonl")):
        for seq, line in _lines(path):
            try:
                rec = json.loads(line)
                kinds = set()
                for b in _blocks(rec):
                    if rec.get("type") == "assistant" and not rec.get("isSidechain") \
                            and b.get("type") == "tool_use" and b.get("name") == "Bash" \
                            and is_commit(b["input"].get("command", "")):
                        kinds.add("git_commit")
                    if rec.get("type") == "user" and b.get("type") == "text" \
                            and isinstance(b.get("text"), str) \
                            and ("<command-name>/clear</command-name>" in b["text"]
                                 or b["text"].strip() == "/clear"):
                        kinds.add("clear")
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            for k in sorted(kinds):
                out.append({"session_id": rec.get("sessionId"), "kind": k, "seq": seq})
    return out
