---
description: Write the model-written handover for this session (run before /clear)
allowed-tools: Bash(python3 {PLUGIN_DIR}/write_model_handover.py:*)
---

Write a handover for this session so a fresh session can continue the work. Use only what you know from this session; do not explore the repo or run other commands.

1. Compose the handover in markdown with exactly these sections, in this order:
   `## Goal`, `## Current state`, `## Files touched`, `## Decisions`, `## Open items`, `## Next step`.
   Keep it under about 2,000 tokens (8,000 characters, characters divided by four). Be specific and short: paths, decisions with the reason, concrete next action. No secrets.
2. Write it by piping it into the script through Bash, with a quoted heredoc so nothing is expanded:

```
python3 {PLUGIN_DIR}/write_model_handover.py --cwd "$PWD" <<'HANDOVER_EOF'
<your markdown>
HANDOVER_EOF
```

   If you know the session id, add `--session-id <id>`. If not, leave it out: the script then keys the handover by project and branch of the current directory.
3. Reply with the one-line report the script prints (size in approximate tokens, truncated or not). Nothing else.
