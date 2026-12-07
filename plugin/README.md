# Handover plugin

Claude Code plugin that writes and injects session handovers. Hooks are stubs for now; they are registered but do nothing yet (later tickets).

## Install (one command)

```
python3 plugin/install.py
```

Registers in `settings.json` of the Claude config folder: SessionStart, SessionEnd (timeout 30 s, above the 1.5 s default), UserPromptSubmit, and PostToolUse on `Edit|Write|MultiEdit|NotebookEdit`; and copies the `/handover` command to `commands/handover.md`. Re-running is safe. Other settings and hooks are left untouched.

## Uninstall (one command)

```
python3 plugin/uninstall.py            # removes hooks and command, keeps handovers and event log
python3 plugin/uninstall.py --purge    # also deletes handovers and event log
```

## Where files live

The Claude config folder is `$CLAUDE_CONFIG_DIR` if set, otherwise `~/.claude`. Handover files and the event log are in `<config>/handover-plugin/`, outside the repository. Hooks installed by this plugin are recognised by the marker `handover-plugin` in their command.

Hook commands hold absolute paths to this folder: if you move the repo, re-run install.
