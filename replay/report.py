"""Aggregate requests into the JSON report."""
from .aliases import resolve
from . import counterfactual
from .output import KNOWN_LIMITATIONS
from .parse import CATEGORIES
from .pricing import cost_usd, find_model


def _empty():
    return {"requests": 0, **{c: 0 for c in CATEGORIES}, "cost_usd_estimate": 0.0}


def _add(line, r, cost):
    line["requests"] += 1
    for c in CATEGORIES:
        line[c] += r[c]
    line["cost_usd_estimate"] += cost


def build_report(requests, table, markers=(), handover=counterfactual.DEFAULT_HANDOVER_TOKENS,
                 rediscovery=counterfactual.DEFAULT_REDISCOVERY,
                 thresholds=counterfactual.DEFAULT_THRESHOLDS, skipped_lines=0):
    mapped, unmapped_pairs = resolve(requests)
    models, haiku = {}, _empty()
    split = {"main": _empty(), "sidechain": _empty()}
    totals = _empty()
    priced = []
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
        priced.append(r)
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
    cf = counterfactual.build(priced, list(markers), table, handover, rediscovery, thresholds)
    cf["baseline"]["cost_usd_estimate"] = totals["cost_usd_estimate"]  # same number as the actual totals
    return {
        "cost_note": "All costs are estimates computed from logged token counts and the price table, not billed amounts.",
        "known_limitations": list(KNOWN_LIMITATIONS),
        "assumptions": [
            "cache_write_unsplit: cache writes logged without a 5-minute/1-hour split (or the part of cache_creation_input_tokens that the split does not account for) are reported on their own line and priced at the 5-minute write rate, in the actual totals and in the counterfactual alike.",
            "Alias mapping: a short alias (for example sonnet) is mapped to the full model ID of the same family logged nearest in time in the same session, else nearest on the same date across logs. It is never mapped to another family.",
            "unmapped: entries that cannot be mapped, or whose model is not in the price table, are listed under unmapped and are excluded from totals, haiku, split and models.",
            "haiku: the haiku line is a subset of the totals, not an addition to them.",
        ],
        "price_table": {"source_url": table["source_url"], "retrieved": table["retrieved"]},
        "skipped_lines": skipped_lines,
        "claude_code_versions": sorted({r["version"] for r in requests if r.get("version")}),
        "requests": totals["requests"],
        "unmapped_requests": sum(u["requests"] for u in unmapped_list),
        "totals": {k: v for k, v in totals.items() if k != "requests"},
        "haiku": haiku,
        "split": split,
        "models": dict(sorted(models.items())),
        "unmapped": unmapped_list,
        "counterfactual": cf,
    }


def summary_text(report):
    """Readable text version of the report (ticket #8 extends it)."""
    cf = report["counterfactual"]
    t = report["totals"]
    L = ["Replay summary",
         "Price table: %s (retrieved %s)" % (report["price_table"]["source_url"], report["price_table"]["retrieved"]),
         "Claude Code versions: %s" % (", ".join(report["claude_code_versions"]) or "none logged"),
         "Requests: %d (unmapped, excluded: %d; skipped bad lines: %d)" % (report["requests"], report["unmapped_requests"], report["skipped_lines"]),
         "Actual total: $%.6f (estimate)" % t["cost_usd_estimate"],
         "",
         "Counterfactual restarts (handover %d tokens)" % cf["parameters"]["handover_tokens"],
         "STATUS: " + cf["status"], "",
         "%-12s %12s %9s %14s %14s %9s" % ("trigger", "rediscovery", "restarts", "cost USD", "diff vs base", "diff %"),
         "%-12s %12s %9d %14.6f %14s %9s" % ("baseline", "-", 0, cf["baseline"]["cost_usd_estimate"], "-", "-")]
    for r in cf["rows"]:
        pct = "-" if r["diff_vs_baseline_pct"] is None else "%+.2f" % r["diff_vs_baseline_pct"]
        L.append("%-12s %12d %9d %14.6f %+14.6f %9s" % (r["trigger"], r["rediscovery_tokens"], r["restarts"],
                                                         r["cost_usd_estimate"], r["diff_vs_baseline_usd"], pct))
    L += ["", "Known limitations"] + ["- " + x for x in report["known_limitations"]]
    L += ["", "Assumptions"] + ["- " + a for a in report["assumptions"] + cf["assumptions"]]
    return "\n".join(L)
