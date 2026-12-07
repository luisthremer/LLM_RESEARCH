"""Aggregate requests into the JSON report."""
from .parse import CATEGORIES
from .pricing import cost_usd, find_model


def _empty():
    return {"requests": 0, **{c: 0 for c in CATEGORIES}, "cost_usd_estimate": 0.0}


def build_report(requests, table):
    models = {}
    for r in requests:
        m = models.setdefault(r["model"], _empty())
        m["requests"] += 1
        for c in CATEGORIES:
            m[c] += r[c]
        entry = find_model(table, r["model"])
        if entry:
            m["cost_usd_estimate"] += cost_usd(entry, r)
    totals = {c: sum(m[c] for m in models.values()) for c in CATEGORIES}
    totals["cost_usd_estimate"] = sum(m["cost_usd_estimate"] for m in models.values())
    for m in [totals, *models.values()]:
        m["cost_usd_estimate"] = round(m["cost_usd_estimate"], 6)
    return {
        "cost_note": "All costs are estimates computed from logged token counts and the price table, not billed amounts.",
        "assumptions": [
            "cache_write_unsplit: cache writes logged without a 5-minute/1-hour split are reported on their own line and are not priced in the 5m/1h cost lines, so the cost estimate excludes them.",
        ],
        "price_table": {"source_url": table["source_url"], "retrieved": table["retrieved"]},
        "requests": len(requests),
        "totals": totals,
        "models": dict(sorted(models.items())),
    }
