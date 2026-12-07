# Handover plugin

Claude Code plugin that writes and injects session handovers. The SessionEnd hook writes the script handover, `/handover` writes the model handover, the SessionStart hook injects a handover after `/clear` and (under rules) on startup, and the prompt and edit hooks record side files.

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

## Side files (edited paths and prompts)

Written per session to `<config>/handover-plugin/sessions/<session_id>/`; helpers in `plugin/sidefiles.py` (later tickets read these files).

- `edited_paths.txt`: one path per line, each path once, first-edit order. Filled by the PostToolUse hook.
- `prompts.jsonl`: one JSON line per prompt (key `prompt`), truncated to 300 characters; JSON keeps newlines out of the line format. Filled by the UserPromptSubmit hook.

Assumed hook input fields (the #11 verification could not be run, so these are unverified): `session_id` on both hooks; PostToolUse `tool_input.file_path` (`tool_input.notebook_path` for NotebookEdit); UserPromptSubmit `prompt`. Hooks are defensive: missing or odd fields, bad JSON, or an unsafe `session_id` (not `[A-Za-z0-9._-]`) mean nothing is written, no output, exit 0.

Limitation: edits made through Bash (`sed -i`, `echo >`, `git apply`, ...) are not captured, only Edit, Write, MultiEdit and NotebookEdit.

## Model handover (`/handover`)

`plugin/commands/handover.md` tells the model to write a handover from its own knowledge of the session (sections Goal, Current state, Files touched, Decisions, Open items, Next step; about 2,000 tokens, 8,000 characters) and pipe it into `plugin/write_model_handover.py [--session-id ID] [--cwd DIR]` through Bash (stdin = body). The command file holds `{PLUGIN_DIR}`; `install.py` fills in the absolute, shell-quoted path in the installed copy `<config>/commands/handover.md` (both in the `allowed-tools` line and in the Bash call), so re-run install if you move the repo. Uninstall removes the command.

The script writes `model.md` only (`script.md` is never touched), caps the body at 8000 characters with the `[truncated]` marker, logs `handover_written` with type `model` (`approx_size` = characters / 4), and prints one line with the measured size in approximate tokens and whether it was truncated. Session id: `--session-id`, else `$CLAUDE_SESSION_ID`, else `unknown`. Inside git the storage key is project plus branch of the cwd, so the unknown id does not matter; outside git a missing id means the shared folder `session-unknown`.

Unverified assumptions (#11 could not be run): a custom slash command triggers a model turn (it must, since the model writes the handover); the front matter `allowed-tools: Bash(python3 <script>:*)` pre-approves that one command without a prompt; the model usually does not know its session id.

## Script handover (SessionEnd)

`plugin/hooks/session_end.py` calls `plugin/handover.py` at every session end, whatever the `reason`. No model call. Unverified assumptions (#11 could not be run): SessionEnd input has `session_id`, `cwd`, `reason`. The SessionEnd timeout is 30 s in `hooks.template.json`; this value is chosen, not verified. The hook never fails: bad input or errors mean no output and exit 0.

Storage: `<config>/handover-plugin/handovers/<key>/script.md` (and `model.md` for the model handover). Key = project (sanitized git toplevel name plus hash) and branch (sanitized plus hash; detached HEAD uses `detached`); outside git the key is `session-<session_id>`. Git is only read (`rev-parse`, `diff --stat`, `log --oneline -5`), never changed.

File format: header between `---` lines with `timestamp` (ISO UTC), `branch`, `type` (`script` or `model`), then the body. The body is capped at 8000 characters (about 2000 tokens, characters divided by four) and ends with `[truncated]` when cut. Writes are atomic (temp file, then rename); a `.writing.<type>` lock file exists while a write runs (`handover.write_in_progress`).

Script body sections, in order: Goal (first prompt), Current state (last three prompts), Files touched (edited paths), Decisions and Open items (both "not available in script handover"), Next step (last prompt), then git diff stat (stat only, never the diff; large stats are cut to the top 10 files plus the summary line) and the last 5 commits. Events `handover_written` (script) and `session_end` are logged.

Empty session: if the session has no recorded prompts and no edited paths (for example an empty session after `/clear`), the write is skipped so an existing good `script.md` is kept. `session_end` is still logged; `handover_written` is not.

## Handover injection (SessionStart)

`plugin/hooks/session_start.py` has one handler per `source` (`HANDLERS` dict); `clear` injects, `resume` and `compact` print nothing, `startup` applies the rules below. Unverified assumptions (#11 could not be run): SessionStart input has `session_id`, `cwd`, `source` (`clear`, `startup`, `resume`, `compact`); injection works by printing JSON with `hookSpecificOutput.hookEventName = "SessionStart"` and `hookSpecificOutput.additionalContext = "<text>"` on stdout. The hook never fails: errors mean no output, exit 0, nothing on stderr.

On `clear` the handover of the type set in `<config>/handover-plugin/settings.json` is injected (`plugin/settings.py`: `inject_type`, `"script"` default or `"model"`; `staleness_hours`, default 24, window for the startup rule; bad or missing file means defaults). The injected text begins with the stored header (`---`, `timestamp`, `branch`, `type`, `---`), then the body. Events: `session_start` always; then `handover_injected` (injected true, with type and size) or `handover_skipped` (handover missing, or a write did not finish in time).

Wait rule: #11 could not show whether SessionStart can run before SessionEnd has finished writing. If `.writing.<type>` exists, the hook polls every 50 ms for up to 3 s (override with env `HANDOVER_MAX_WAIT_S`, seconds), then reads the complete file. On timeout nothing is injected (`handover_skipped`), so no half-written text appears. Tested with a lock removed mid-wait by a background thread.

### Startup rules

On `startup` the handover of the selected type is injected (same header and output as `clear`) only if it sits in the key folder of the current project and branch (branch read from git in the cwd) and is at most `staleness_hours` old (default 24, timestamp from the file header). Otherwise nothing is injected as handover context; instead one line is output as `additionalContext`: `An older handover exists at <path> (not injected: stale|other branch)`. `stale` names the same-branch file; if there is none, `other branch` names the most recently written handover of that type in another branch folder of the same project. Nothing stored: no output. Outside git the key is the session id, so normally nothing is found. Events: `handover_injected`, or `handover_skipped` (with type, also when only a path is named). Handover files are only read.

Storage change: `handover.project_dirs(cwd)` lists the existing key folders of the project (key prefix `<project>-<hash8>--`, already part of the key, so existing keys and files are unchanged).

## Known limitations

- Outside git the handover is keyed by session id, and `/clear` starts a new session ID, so `/clear` injection outside git finds nothing and is logged as `handover_skipped`.
- On startup the "older handover exists" line goes into the model's context (`additionalContext`), not directly to the developer.
- `/clear` with `inject_type` = `model` injects whatever `model.md` exists for the branch, with no age check; the header timestamp shows its age.
- `approx_size` in the event log includes the header (about 15 tokens).
- The plugin runs read-only git queries (`rev-parse`, `symbolic-ref`, `diff --stat`, `log`) inside the developer's repo. It never modifies it. This is the product, not the study's replay: the CLAUDE.md rule about developer repos concerns the study tooling.
- The replay uses one handover-size parameter for both handover types. Measured sizes from the event log are mixed over both types (per-type stats are reported, but only the overall mean is used).
