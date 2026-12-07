"""Side-file locations and writers for the capture hooks (standard library only).

Per session, under <config>/handover-plugin/sessions/<session_id>/:
  edited_paths.txt  one edited file path per line, each path once, first-edit order
  prompts.jsonl     one JSON object per line, key "prompt", first 300 chars of the prompt
Paths containing a newline are skipped (they would break the line format).
"""
import json
import re

from _common import data_dir

PROMPT_MAX = 300
EDITED_PATHS = "edited_paths.txt"
PROMPTS = "prompts.jsonl"
_SAFE_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")


def session_dir(session_id):
    """Directory for a session, or None if the id is not a safe folder name."""
    if not isinstance(session_id, str) or not _SAFE_ID.fullmatch(session_id) or session_id.strip(".") == "":
        return None
    return data_dir() / "sessions" / session_id


def record_path(session_id, path):
    d = session_dir(session_id)
    if d is None or not isinstance(path, str) or not path or "\n" in path or "\r" in path:
        return
    f = d / EDITED_PATHS
    if f.exists() and path in f.read_text().splitlines():
        return
    d.mkdir(parents=True, exist_ok=True)
    with open(f, "a") as fh:
        fh.write(path + "\n")


def record_prompt(session_id, prompt):
    d = session_dir(session_id)
    if d is None or not isinstance(prompt, str):
        return
    d.mkdir(parents=True, exist_ok=True)
    with open(d / PROMPTS, "a") as fh:
        fh.write(json.dumps({"prompt": prompt[:PROMPT_MAX]}) + "\n")
