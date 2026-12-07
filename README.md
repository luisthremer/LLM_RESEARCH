# LLM_RESEARCH

A research study on how a developer who works with AI coding agents can change everyday workflow to get more results for the same money, and whether those changes can be automated into an easy-to-install Claude Code plugin. It has two parts: a replay tool that estimates cost from session logs without any model calls, and a handover plugin whose variants are compared with local model runs.

Full specification: [issue #1](https://github.com/luisthremer/LLM_RESEARCH/issues/1).

## Layout

- `replay/` replay tool (Python 3, standard library only)
- `tests/` unit tests
- `fixtures/` synthetic test fixtures only (see its README)
- `prices/prices.json` versioned price table with source URL and retrieval date
- `output/`, `reports/` real outputs, git-ignored

## Run the tests

```
python3 -m unittest discover -s tests -t .
```

## Output formats

`python3 -m replay LOG_FOLDER` prints JSON; `--format csv` prints CSV; `--summary` prints readable text. Every format carries the known-limitations block (JSON key `known_limitations`, CSV leading `#` comment lines, a "Known limitations" section in the summary). CSV is `path,value` with one row per JSON leaf (dotted paths, list items indexed), so new report sections appear automatically. See `replay/output.py`.

## Known limitations

- Counterfactual restart points come from `/clear` and `git commit` records. A `/clear` that starts a new session ID is not attached to the previous session: its marker sits before the new session's first request, so it creates no restart point (that request already starts fresh). How Claude Code really logs `/clear` is not verified against real logs.
- Cache writes logged without a 5-minute/1-hour split are priced at the 5-minute write rate, in the actual totals and in the counterfactual alike.
- Lines that are not valid JSON or hold a malformed assistant record are skipped and counted (`skipped_lines` in the output); invalid bytes are replaced when reading.
- Records are ordered by log timestamp across files (file name and line number only break ties).

## License

Pending: the license name needs developer confirmation (asked on [issue #2](https://github.com/luisthremer/LLM_RESEARCH/issues/2)). No LICENSE file yet.
