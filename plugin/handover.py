"""Handover storage layer and script handover (standard library only).

Shared by tickets #14 (script), #15, #16, #17. Public API:
  handover_dir(cwd, session_id)            -> Path of the key folder (not created)
  header(timestamp, branch, type)          -> in-file header, also used for injected text
  current_branch(cwd)                      -> branch, "detached", or None outside git
  write_handover(folder, type, body, branch) -> write script.md / model.md atomically
  read_handover(folder, type)              -> {"timestamp","branch","type","text"} or None
  project_dirs(cwd)                        -> existing key folders of the project, all branches (#16)
  write_in_progress(folder, type)          -> True while a write of that type is running
  build_script_handover(session_id, cwd)   -> (markdown body, branch label)
  write_script_handover(session_id, cwd)   -> build, write, log events

Layout: <data_dir>/handovers/<key>/script.md and model.md.
Key: "<project>-<hash8>--<branch>-<hash8>" (project = git toplevel of cwd, sanitized
name + hash of the full path; branch from `git rev-parse --abbrev-ref HEAD`, "detached"
for detached HEAD). Outside git: "session-<session_id>".

File format: in-file header, then the body:
  ---
  timestamp: 2026-01-01T12:00:00+00:00   (ISO UTC)
  branch: main
  type: script
  ---
  <body, at most 8000 characters = ~2000 tokens, cut with "[truncated]" marker>

Atomic write: a lock file ".writing.<type>" exists from start to finish; the content
goes to a temp file which is renamed onto <type>.md. Readers use write_in_progress().
"""
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timezone

from _common import data_dir
from event_log import log_event
import sidefiles

MAX_CHARS = 8000
MARKER = "\n[truncated]"
TYPES = ("script", "model")
NA = "not available in script handover"
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _h(s):
    return hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()[:8]


def _slug(s):
    return _SAFE.sub("_", s).strip("._")[:40] or "x"


def _git(cwd, *args):
    """Read-only git call; returns stripped stdout or None on any failure."""
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=10)
    except Exception:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def _toplevel(cwd):
    return _git(cwd, "rev-parse", "--show-toplevel") if isinstance(cwd, str) and cwd else None


def current_branch(cwd):
    """Branch name, "detached" for detached HEAD, None if not a git repo."""
    b = _git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    if b is None:  # repo without commits
        b = _git(cwd, "symbolic-ref", "--short", "HEAD")
    if b is None:
        return None
    return "detached" if b in ("", "HEAD") else b


def _project_prefix(top):
    return _slug(os.path.basename(top)) + "-" + _h(top) + "--"


def _key(cwd, session_id):
    top = _toplevel(cwd)
    if top:
        branch = current_branch(cwd) or "detached"
        return _project_prefix(top) + _slug(branch) + "-" + _h(branch), branch
    return "session-" + _slug(str(session_id)), None


def handover_dir(cwd, session_id):
    return data_dir() / "handovers" / _key(cwd, session_id)[0]


def project_dirs(cwd):
    """Existing key folders of the cwd's project (all branches); [] outside git."""
    top = _toplevel(cwd)
    if not top:
        return []
    prefix = _project_prefix(top)
    try:
        return sorted(d for d in (data_dir() / "handovers").iterdir()
                      if d.is_dir() and d.name.startswith(prefix))
    except OSError:
        return []


def write_in_progress(folder, type):
    return (folder / (".writing." + type)).exists()


def header(timestamp, branch, type):
    """The in-file header; also the header of injected text (session_start)."""
    return "---\ntimestamp: %s\nbranch: %s\ntype: %s\n---\n" % (timestamp, branch, type)


def write_handover(folder, type, body, branch):
    if type not in TYPES:
        raise ValueError("unknown type: " + str(type))
    if len(body) > MAX_CHARS:
        body = body[:MAX_CHARS - len(MARKER)] + MARKER
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    text = header(ts, branch or "none", type) + body
    folder.mkdir(parents=True, exist_ok=True)
    lock, tmp = folder / (".writing." + type), folder / ("." + type + ".md.tmp")
    lock.write_text("")
    try:
        tmp.write_text(text)
        os.replace(tmp, folder / (type + ".md"))
    finally:
        for p in (tmp, lock):
            try:
                p.unlink()
            except FileNotFoundError:
                pass
    return text


def read_handover(folder, type):
    try:
        raw = (folder / (type + ".md")).read_text()
        _, head, body = raw.split("---\n", 2)
        meta = dict(l.split(": ", 1) for l in head.splitlines())
        return {"timestamp": meta["timestamp"], "branch": meta["branch"],
                "type": meta["type"], "text": body}
    except Exception:
        return None


def _prompts(session_id):
    out = []
    try:
        d = sidefiles.session_dir(session_id)
        for l in (d / sidefiles.PROMPTS).read_text().splitlines():
            out.append(json.loads(l)["prompt"])
    except Exception:
        pass
    return out


def _paths(session_id):
    try:
        return (sidefiles.session_dir(session_id) / sidefiles.EDITED_PATHS).read_text().splitlines()
    except Exception:
        return []


def _diff_stat(cwd, top_entries=10):
    out = _git(cwd, "diff", "--stat")
    if not out:
        return "no uncommitted changes"
    lines = out.splitlines()
    entries, summary = lines[:-1], lines[-1]
    if len(entries) > top_entries:
        def size(l):
            m = re.search(r"\|\s*(\d+)", l)
            return int(m.group(1)) if m else 0
        entries = sorted(entries, key=size, reverse=True)[:top_entries]
        entries.append("... top %d of the changed files by size" % top_entries)
    return "\n".join(entries + [summary])


def build_script_handover(session_id, cwd):
    prompts = _prompts(session_id)
    last = prompts[-3:]
    branch = current_branch(cwd) if _toplevel(cwd) else None
    paths = _paths(session_id)
    log = _git(cwd, "log", "--oneline", "-5") if branch else None
    fence = "```"
    parts = [
        "# Handover (script)",
        "Branch: " + (branch or "none (not a git repo)"),
        "## Goal\n" + (prompts[0] if prompts else NA),
        "## Current state\n" + ("Last prompts:\n" + "\n".join("- " + p for p in last) if last else NA),
        "## Files touched\n" + ("\n".join("- " + p for p in paths) if paths else "none recorded"),
        "## Decisions\n" + NA,
        "## Open items\n" + NA,
        "## Next step\n" + ("Continue from the last prompt: " + last[-1] if last else NA),
        "## Git diff stat\n" + (fence + "\n" + _diff_stat(cwd) + "\n" + fence if branch else "not a git repo"),
        "## Recent commits\n" + (fence + "\n" + log + "\n" + fence if log else "none"),
    ]
    return "\n\n".join(parts) + "\n", branch


def write_script_handover(session_id, cwd):
    if not _prompts(session_id) and not _paths(session_id):
        log_event(session_id, "session_end")  # empty session: keep the existing script.md
        return
    body, branch = build_script_handover(session_id, cwd)
    folder = handover_dir(cwd, session_id)
    text = write_handover(folder, "script", body, branch)
    log_event(session_id, "handover_written", "script", text)
    log_event(session_id, "session_end")
