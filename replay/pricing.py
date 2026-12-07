"""Versioned price table and per-request cost."""
import json
from pathlib import Path

from .parse import CATEGORIES

PRICES_PATH = Path(__file__).resolve().parent.parent / "prices" / "prices.json"


def load_prices(path=PRICES_PATH):
    return json.loads(Path(path).read_text())


def find_model(table, model_id):
    """Price entry whose id_prefix is the longest prefix of model_id, or None."""
    hits = [m for m in table["models"].values() if model_id.startswith(m["id_prefix"])]
    return max(hits, key=lambda m: len(m["id_prefix"]), default=None)


def prompt_tokens(tokens):
    """Prompt length: uncached input + cache reads + all cache writes."""
    return (tokens["input"] + tokens["cache_read"] + tokens["cache_write_5m"]
            + tokens["cache_write_1h"] + tokens["cache_write_unsplit"])


def rates(entry, tokens):
    """Rates for one request: the tier with the highest limit that the prompt is
    strictly over, else the base rates."""
    n = prompt_tokens(tokens)
    over = [t for t in entry.get("tiers", []) if n > t["over_prompt_tokens"]]
    return {**entry, **max(over, key=lambda t: t["over_prompt_tokens"])} if over else entry


def cost_usd(entry, tokens):
    """Cost of one token-count dict at one price entry (USD per million tokens).

    Long-prompt tiers apply per request (see rates). Cache writes logged without a
    lifetime split are priced at the 5-minute write rate.
    """
    r = rates(entry, tokens)
    total = sum(tokens[c] * r[c] for c in CATEGORIES if c in r)
    return (total + tokens["cache_write_unsplit"] * r["cache_write_5m"]) / 1e6
