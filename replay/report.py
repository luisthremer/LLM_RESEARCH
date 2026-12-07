"""Aggregate requests into the JSON report."""
from .aliases import resolve
from .parse import CATEGORIES
from .pricing import cost_usd, find_model


def _empty():
    return {"requests": 0, **{c: 0 for c in CATEGORIES}, "cost_usd_estimate": 0.0}


def _add(line, r, cost):
    line["requests"] += 1
    for c in CATEGORIES:
        line[c] += r[c]
    line["cost_usd_estimate"] += cost


def build_report(requests, table):
    mapped, unmapped_pairs = resolve(requests)
    models, haiku = {}, _empty()
    split = {"main": _empty(), "sidechain": _empty()}
    totals = _empty()
    unmapped = {}
    for r, reason in unmapped_pairs:
        _add(unmapped.setdefault(r["model"], {"model": r["model"], "reason": reason, **_empty()}), r, 0.0)
    for r in mapped:
        entry = find_model(table, r["model"])
        if entry is None:  # not in the price table: list separately, keep out of totals
            reason = "model not in price table"
            _add(unmapped.setdefault(r["model"], {"model": r["model"], "reason": reason, **_empty()}), r, 0.0)
            continue
        cost = cost_usd(entry, r)
        _add(models.setdefault(r["model"], _empty()), r, cost)
        _add(totals, r, cost)
        _add(split["sidechain" if r["is_sidechain"] else "main"], r, cost)
        if entry["family"] == "haiku":
            _add(haiku, r, cost)
    unmapped_list = sorted(unmapped.values(), key=lambda u: u["model"])
    for u in unmapped_list:
        u.pop("cost_usd_estimate")
    for m in [totals, haiku, *models.values(), *split.values()]:
        m["cost_usd_estimate"] = round(m["cost_usd_estimate"], 6)
    return {
        "cost_note": "All costs are estimates computed from logged token counts and the price table, not billed amounts.",
        "assumptions": [
            "cache_write_unsplit: cache writes logged without a 5-minute/1-hour split are reported on their own line and are not priced in the 5m/1h cost lines, so the cost estimate excludes them.",
            "Alias mapping: a short alias (for example sonnet) is mapped to the full model ID of the same family logged nearest in time in the same session, else nearest on the same date across logs. It is never mapped to another family.",
            "unmapped: entries that cannot be mapped, or whose model is not in the price table, are listed under unmapped and are excluded from totals, haiku, split and models.",
            "haiku: the haiku line is a subset of the totals, not an addition to them.",
        ],
        "price_table": {"source_url": table["source_url"], "retrieved": table["retrieved"]},
        "claude_code_versions": sorted({r["version"] for r in requests if r.get("version")}),
        "requests": totals["requests"],
        "unmapped_requests": sum(u["requests"] for u in unmapped_list),
        "totals": {k: v for k, v in totals.items() if k != "requests"},
        "haiku": haiku,
        "split": split,
        "models": dict(sorted(models.items())),
        "unmapped": unmapped_list,
    }
