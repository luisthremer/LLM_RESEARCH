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


def cost_usd(entry, tokens):
    """Cost of one token-count dict at one price entry (USD per million tokens).

    Unsplit cache writes have no lifetime, so no rate: they are not priced.
    """
    return sum(tokens[c] * entry[c] for c in CATEGORIES if c in entry) / 1e6
