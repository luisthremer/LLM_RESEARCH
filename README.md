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

## License

Pending: the license name needs developer confirmation (asked on [issue #2](https://github.com/luisthremer/LLM_RESEARCH/issues/2)). No LICENSE file yet.
