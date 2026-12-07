#!/usr/bin/env python3
"""Write the model-written handover (model.md) from stdin. Called by /handover through Bash.

Usage: write_model_handover.py [--session-id ID] [--cwd DIR]  < markdown body
Session id: --session-id, else $CLAUDE_SESSION_ID, else "unknown" (then, inside git, the
key is project+branch of cwd anyway). cwd defaults to the current directory.
Body is capped at 8000 characters (truncation marker). script.md is never touched.
Prints one line: size in approx tokens (characters / 4) and whether it was truncated.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    import handover
    from event_log import log_event
    ap = argparse.ArgumentParser()
    ap.add_argument("--session-id", default=os.environ.get("CLAUDE_SESSION_ID") or "unknown")
    ap.add_argument("--cwd", default=os.getcwd())
    a = ap.parse_args()
    body = sys.stdin.read()
    truncated = len(body) > handover.MAX_CHARS
    folder = handover.handover_dir(a.cwd, a.session_id)
    text = handover.write_handover(folder, "model", body, handover.current_branch(a.cwd))
    log_event(a.session_id, "handover_written", "model", text)
    print("Model handover written: about %d tokens (%d characters / 4), %s."
          % (len(text) // 4, len(text), "truncated to the 8000 character cap" if truncated else "not truncated"))


if __name__ == "__main__":
    main()
