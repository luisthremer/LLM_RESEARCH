## Project

This repo is a research study on how a developer who works with AI coding agents can change everyday workflow to get more results for the same money, and whether those changes can be automated into an easy-to-install Claude Code plugin. It has two parts: a replay tool that estimates cost from the developer's own session logs without any model calls, and a handover plugin whose variants are compared with local model runs. The full specification is [issue #1](https://github.com/luisthremer/LLM_RESEARCH/issues/1).

Rules for every session:
- Never commit or paste real log content, file paths, prompts or code from the developer's own sessions.
- Test fixtures are synthetic: write them by hand, never copy them from real sessions.
- Real outputs go only into git-ignored folders (`output/` and `reports/`).
- The replay makes no model calls. It reads logs and computes totals only.
- Never modify the developer's project repos. Work on them is read-only: only `git log` and `git cat-file`, never checkout, stash or reset.

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues for this repo, using the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default triage vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
