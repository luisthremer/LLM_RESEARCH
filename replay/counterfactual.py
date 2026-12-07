"""Counterfactual restart model (no model calls, deterministic).

For each main session, requests are taken in log order. Context of request i:
    C_i = input + cache_read + all cache writes   (prompt tokens)
    growth_i = max(C_i - C_(i-1), 0)              (new tokens that turn added)
System prompt estimate S = C_1, the context of the session's first main request.

A trigger gives restart points; a restart happens just before request k.
  C'_k = S + H + R + growth_k       (H handover tokens, R rediscovery tokens)
  C'_j = C'_(j-1) + growth_j        for later requests, until the next restart
Request k writes all of C'_k fresh to the cache (5-minute rate). Each later
request j reads C'_(j-1) from the cache and writes growth_j (5-minute rate).
Uncached input is 0. Output tokens stay as logged. Each request is priced at
its own model's rates. Requests before the first restart, sidechain requests
and requests of sessions without restart points keep their logged cost.

To add a trigger (ticket #7: threshold sweep, idle pause): write a function
(requests, markers) -> set of request indexes to restart before, and register
it in TRIGGERS. Rows are produced for every registered trigger.
"""
from .pricing import cost_usd, find_model

DEFAULT_HANDOVER_TOKENS = 2000
DEFAULT_REDISCOVERY = (0, 5000, 20000)


def context(r):
    return r["input"] + r["cache_read"] + r["cache_write_5m"] + r["cache_write_1h"] + r["cache_write_unsplit"]


def _marker_trigger(kind):
    def trigger(requests, markers):
        """Restart before the first request after each marker of this kind."""
        points = set()
        for m in markers:
            if m["kind"] != kind:
                continue
            nxt = [i for i, r in enumerate(requests) if r["seq"] > m["seq"]]
            if nxt and nxt[0] > 0:
                points.add(nxt[0])
        return points
    return trigger


TRIGGERS = {
    "git_commit": _marker_trigger("git_commit"),
    "clear": _marker_trigger("clear"),
}

ASSUMPTIONS = [
    "Restart points: git commits (Bash tool calls whose command contains 'git commit', found in the log records; no repository is queried) and existing /clear events. A restart happens before the next main-session request. Each trigger restarts at every one of its points.",
    "System prompt size: the context (uncached input + cache reads + cache writes) of the session's first main request. It includes that first prompt, so it slightly overstates the system prompt.",
    "Handover size: a parameter in tokens (default 2000, flag --handover-tokens) until measured sizes exist. Writing the handover costs nothing extra (script handover); a model-written handover's own output cost is not included.",
    "Restart cost: the restarted request writes system prompt + handover + rediscovery + that turn's growth fresh to the cache at the 5-minute write rate. Later turns read the previous context from the cache and write only their growth (5-minute rate); uncached input is taken as 0.",
    "Context growth: per request, the increase of the logged context over the previous request, never below 0 (a drop in a real /clear is counted as 0 growth). Output tokens stay as logged.",
    "Rediscovery cost: tokens the new session must re-read or re-find after a restart, a parameter reported at 0, 5000 and 20000 tokens (one row each). It is added to the context of the restart request, so it is also read on every later turn. Calibrated later by the local runs.",
    "Sidechain (subagent) requests, unmapped requests and sessions without restart points keep their logged cost in every row.",
    "Prices: each request at its own model's rate from the price table; the long-prompt tier of haiku 5.5 is not applied in counterfactual rows.",
    "Cache expiry over time is estimated, not measured: the cache is assumed to be live whenever a turn reads it. Idle pauses are not modelled yet.",
]

STATUS = ("Results are unconfirmed until the cross-check against an independent usage tool (#9) passes. "
          "Cache expiry over time is estimated, not measured. Cost only; no statement about quality.")


def _session_cost(requests, table, restarts, handover, rediscovery):
    """Cost of one main session's requests under the restart points; returns (usd, restarts)."""
    total, prev_actual, ctx = 0.0, None, None
    s = context(requests[0])
    for i, r in enumerate(requests):
        entry = find_model(table, r["model"])
        actual = context(r)
        growth = max(actual - prev_actual, 0) if prev_actual is not None else 0
        prev_actual = actual
        if ctx is None and i not in restarts:
            total += cost_usd(entry, r)
            continue
        base = {"input": 0, "output": r["output"], "cache_read": 0, "cache_write_5m": 0,
                "cache_write_1h": 0, "cache_write_unsplit": 0}
        if i in restarts:
            ctx = s + handover + rediscovery + growth
            base["cache_write_5m"] = ctx
        else:
            base["cache_read"] = ctx
            base["cache_write_5m"] = growth
            ctx += growth
        total += cost_usd(entry, base)
    return total, len(restarts)


def build(priced, markers, table, handover=DEFAULT_HANDOVER_TOKENS, rediscovery=DEFAULT_REDISCOVERY):
    """priced: mapped, priced requests (those counted in the report totals)."""
    sessions = {}
    per_base = {}
    for r in priced:
        per_base[r["session_id"]] = per_base.get(r["session_id"], 0.0) + cost_usd(find_model(table, r["model"]), r)
        if not r["is_sidechain"]:
            sessions.setdefault(r["session_id"], []).append(r)
    for rs in sessions.values():
        rs.sort(key=lambda r: r["seq"])
    system = {sid: context(rs[0]) for sid, rs in sorted(sessions.items(), key=lambda kv: str(kv[0]))}

    def row(trigger, red, restarts_for):
        per, n = {}, 0
        for sid, base in per_base.items():
            if sid in sessions:
                rs = sessions[sid]
                old = sum(cost_usd(find_model(table, r["model"]), r) for r in rs)
                pts = restarts_for(sid, rs)
                new, k = _session_cost(rs, table, pts, handover, red) if pts else (old, 0)
                per[sid] = base - old + new
                n += k
            else:
                per[sid] = base
        return per, n

    def fmt(per):
        return {str(k): round(v, 6) for k, v in sorted(per.items(), key=lambda kv: str(kv[0]))}

    per0, _ = row("baseline", 0, lambda sid, rs: set())
    base_cost = round(sum(per0.values()), 6)
    baseline = {"trigger": "baseline", "rediscovery_tokens": None, "restarts": 0,
                "cost_usd_estimate": base_cost, "per_session": fmt(per0)}
    rows = []
    for name, fn in TRIGGERS.items():
        for red in rediscovery:
            per, n = row(name, red, lambda sid, rs, fn=fn: fn(rs, [m for m in markers if m["session_id"] == sid]))
            cost = round(sum(per.values()), 6)
            diff = round(cost - base_cost, 6)
            rows.append({"trigger": name, "rediscovery_tokens": red, "restarts": n,
                         "cost_usd_estimate": cost, "diff_vs_baseline_usd": diff,
                         "diff_vs_baseline_pct": round(100 * diff / base_cost, 2) if base_cost else None,
                         "per_session": fmt(per)})
    return {
        "status": STATUS,
        "parameters": {"handover_tokens": handover, "rediscovery_tokens": list(rediscovery),
                       "triggers": list(TRIGGERS), "system_prompt_tokens_by_session": {str(k): v for k, v in system.items()}},
        "assumptions": ASSUMPTIONS,
        "baseline": baseline,
        "rows": rows,
    }
