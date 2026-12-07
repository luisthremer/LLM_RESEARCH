# Handover plugin

Claude Code plugin that writes and injects session handovers. Hooks are stubs for now; they are registered but do nothing yet (later tickets).

## Install (one command)

```
python3 plugin/install.py
```

Registers in `settings.json` of the Claude config folder: SessionStart, SessionEnd (timeout 30 s, above the 1.5 s default), UserPromptSubmit, and PostToolUse on `Edit|Write|MultiEdit|NotebookEdit`; and copies the `/handover` command to `commands/handover.md`. Re-running is safe. The hook entries come from `plugin/hooks.template.json` (not named `hooks/hooks.json` on purpose: Claude Code auto-loads that path from a plugin, which would register the hooks a second time with an unfilled `{PLUGIN_DIR}`). Only `install.py` registers hooks; it fills in the path, shell-quoted. Other settings and hooks are left untouched.

## Uninstall (one command)

```
python3 plugin/uninstall.py            # removes hooks and command, keeps handovers and event log
python3 plugin/uninstall.py --purge    # also deletes handovers and event log
```

## Where files live

The Claude config folder is `$CLAUDE_CONFIG_DIR` if set, otherwise `~/.claude`. Handover files and the event log are in `<config>/handover-plugin/`, outside the repository. Hooks installed by this plugin are recognised by the marker `handover-plugin` in their command.

Hook commands hold absolute paths to this folder: if you move the repo, re-run install.

## Event log

`<config>/handover-plugin/events.jsonl`, written by `plugin/event_log.py` (`log_event(session_id, event, handover_type, text, injected)`). One JSON line per event, fields in this order: `session_id`, `timestamp` (ISO 8601 UTC), `event`, `handover_type` (`script`, `model` or null), `approx_size` (characters divided by four), `injected` (true/false). Events: `session_start`, `session_end`, `handover_written`, `handover_injected`, `handover_skipped`. No prompt or file content is logged. Kept on uninstall, removed with `--purge`.
