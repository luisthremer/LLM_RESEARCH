"""Counterfactual restart model (no model calls, deterministic).

For each main session, requests are taken in log order. Context of request i:
    C_i = input + cache_read + all cache writes   (prompt tokens)
    growth_i = max(C_i - C_(i-1), 0)              (new tokens that turn added)
System prompt estimate S = C_1, the context of the session's first main request.

A trigger gives restart points; a restart happens just before request k.
  C'_k = S + H + R + growth_k       (H handover tokens, R rediscovery tokens)
  C'_j = C'_(j-1) + growth_j        for later requests, until the next restart
Request k writes all of C'_k fresh to the cache (at the session's write lifetime rate). Prices use the
long-prompt tier of a model when the prompt (C'_k, or C'_(j-1) + growth_j) is over its limit. Each later
request j reads C'_(j-1) from the cache and writes growth_j (same lifetime rate).
Write lifetime of a session: 1 hour if any of its logged main-session requests wrote
1-hour cache, else 5 minutes.
Uncached input is 0. Output tokens stay as logged. Each request is priced at
its own model's rates. Requests before the first restart, sidechain requests
and requests of sessions without restart points keep their logged cost.

To add a trigger: write a function (requests, markers, handover=0,
rediscovery=0) -> set of request indexes to restart before, and register it in
TRIGGERS. Rows are produced for every registered trigger, and for every value of
the context-size threshold sweep (one trigger per threshold, see sweep_triggers).
"""
from datetime import datetime

from .pricing import cost_usd, find_model

DEFAULT_HANDOVER_TOKENS = 2000
DEFAULT_REDISCOVERY = (0, 5000, 20000)
DEFAULT_THRESHOLDS = (50000, 100000, 150000, 200000, 300000)  # context tokens
CACHE_LIFETIME_S = {"5m": 300, "1h": 3600}


def context(r):
    return r["input"] + r["cache_read"] + r["cache_write_5m"] + r["cache_write_1h"] + r["cache_write_unsplit"]


def _marker_trigger(kind):
    def trigger(requests, markers, **_):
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


def _time(r):
    try:
        return datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00"))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def idle_pause_trigger(requests, markers, **_):
    """Restart before a request that comes more than the cache lifetime after the
    previous request. Lifetime: that of the most recent write (1 hour if it had
    1-hour cache writes, else 5 minutes). A gap exactly equal to it does not trigger."""
    points, life = set(), CACHE_LIFETIME_S["5m"]
    for i, r in enumerate(requests):
        if i > 0:
            a, b = _time(requests[i - 1]), _time(r)
            if a is not None and b is not None and (b - a).total_seconds() > life:
                points.add(i)
        if r["cache_write_1h"] > 0:
            life = CACHE_LIFETIME_S["1h"]
        elif r["cache_write_5m"] + r["cache_write_unsplit"] > 0:
            life = CACHE_LIFETIME_S["5m"]
    return points


def threshold_trigger(threshold):
    def trigger(requests, markers, handover=0, rediscovery=0, **_):
        """Restart before a request when the simulated context after the previous
        request has reached the threshold. Before the first restart that context
        is the logged one (a real drop, for example compaction, is followed). After a restart the context is
        S + H + R + growth; if S + H + R alone reaches the threshold a restart
        cannot help and the session is left unchanged."""
        base = context(requests[0]) + handover + rediscovery
        if base >= threshold:
            return set()
        points, ctx, restarted = set(), None, False
        prev = context(requests[0])
        for i in range(1, len(requests)):
            actual = context(requests[i])
            growth = max(actual - prev, 0)
            if not restarted:
                ctx = prev  # the logged context, drops included
            if ctx >= threshold:
                points.add(i)
                restarted = True
                ctx = base + growth
            else:
                ctx += growth
            prev = actual
        return points
    return trigger


TRIGGERS = {
    "git_commit": _marker_trigger("git_commit"),
    "idle_pause": idle_pause_trigger,
}


def sweep_triggers(thresholds):
    return {"context_threshold_%d" % t: threshold_trigger(t) for t in thresholds}

ASSUMPTIONS = [
    "Restart points: git commits (Bash tool calls whose command contains 'git commit', found in the log records; no repository is queried). There is no /clear trigger: /clear always starts a new session ID in real logs (see #9), so the previous session has no later request to restart and the new session already starts fresh. A restart happens before the next main-session request. Each trigger restarts at every one of its points.",
    "System prompt size: the context (uncached input + cache reads + cache writes) of the session's first main request. It includes that first prompt, so it slightly overstates the system prompt.",
    "Handover size: a parameter in tokens (default 2000, flag --handover-tokens) until measured sizes exist. Writing the handover costs nothing extra (script handover); a model-written handover's own output cost is not included.",
    "Restart cost: the restarted request writes system prompt + handover + rediscovery + that turn's growth fresh to the cache. Later turns read the previous context from the cache and write only their growth; uncached input is taken as 0. Simulated writes are priced at the lifetime of the session's logged main-session writes: the 1-hour rate if the session wrote any 1-hour cache, else the 5-minute rate (the baseline uses the logged lifetimes).",
    "Context growth: per request, the increase of the logged context over the previous request, never below 0 (a drop in a real /clear is counted as 0 growth). Output tokens stay as logged.",
    "Rediscovery cost: tokens the new session must re-read or re-find after a restart, a parameter reported at 0, 5000 and 20000 tokens (one row each). It is added to the context of the restart request, so it is also read on every later turn. Calibrated later by the local runs.",
    "Sidechain (subagent) requests, unmapped requests and sessions without restart points keep their logged cost in every row.",
    "Prices: each request at its own model's rate from the price table. The long-prompt tier of haiku 5.5 (prompt over 100000 tokens: uncached input + cache reads + all cache writes) is applied per request in the baseline and in counterfactual rows, using the simulated prompt length after a restart. Cache writes logged without a 5-minute/1-hour split are priced at the 5-minute write rate on both sides (logged baseline and restarted requests).",
    "Known limitation: a /clear starts a new session ID in real logs (see #9), so it is not a restart point and not attached to the previous session. Counterfactuals per session do not follow work across /clear, resume or fork; linking those sessions is a separate issue.",
    "Order: requests and markers are ordered by log timestamp across files (file name and line number only break ties). A record without a timestamp takes the time of the previous line in its file.",
    "Context-size threshold sweep: a restart happens before a request when the simulated context after the previous request has reached the threshold (default values 50000, 100000, 150000, 200000, 300000 tokens; override with --context-thresholds). One result per threshold value, named context_threshold_<value>. After a restart the context is system prompt + handover + rediscovery + growth; if system prompt + handover + rediscovery alone reaches the threshold, no restart is made.",
    "Idle pause: a gap between two consecutive main-session requests (log timestamps) longer than the cache lifetime of the preceding write triggers a restart before the later request: 5 minutes for 5-minute writes, 1 hour for 1-hour writes (the most recent write decides). A gap exactly equal to the lifetime does not trigger. Requests without a timestamp never trigger.",
    "Cache expiry over time is estimated, not measured: the cache is assumed to be live whenever a turn reads it, except that an idle pause as defined above ends the session's cache and restarts it. Real expiry (for example cache reads refreshing the lifetime) is not observed.",
]

STATUS = ("Results are unconfirmed until the cross-check against an independent usage tool (#9) passes. "
          "Cache expiry over time is estimated, not measured. Cost only; no statement about quality.")


def _session_cost(requests, table, restarts, handover, rediscovery):
    """Cost of one main session's requests under the restart points; returns (usd, restarts)."""
    total, prev_actual, ctx = 0.0, None, None
    s = context(requests[0])
    wkey = "cache_write_1h" if any(r["cache_write_1h"] > 0 for r in requests) else "cache_write_5m"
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
            base[wkey] = ctx
        else:
            base["cache_read"] = ctx
            base[wkey] = growth
            ctx += growth
        total += cost_usd(entry, base)
    return total, len(restarts)


def build(priced, markers, table, handover=DEFAULT_HANDOVER_TOKENS, rediscovery=DEFAULT_REDISCOVERY,
          thresholds=DEFAULT_THRESHOLDS):
    """priced: mapped, priced requests (those counted in the report totals)."""
    sessions = {}
    per_base = {}
    for r in priced:
        per_base[r["session_id"]] = per_base.get(r["session_id"], 0.0) + cost_usd(find_model(table, r["model"]), r)
        if not r["is_sidechain"]:
            sessions.setdefault(r["session_id"], []).append(r)
    for rs in sessions.values():
        rs.sort(key=lambda r: r["seq"])  # time order, file and line as tie-breaker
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
    triggers = {**TRIGGERS, **sweep_triggers(thresholds)}
    for name, fn in triggers.items():
        for red in rediscovery:
            per, n = row(name, red, lambda sid, rs, fn=fn, red=red: fn(
                rs, [m for m in markers if m["session_id"] == sid], handover=handover, rediscovery=red))
            cost = round(sum(per.values()), 6)
            diff = round(cost - base_cost, 6)
            rows.append({"trigger": name, "rediscovery_tokens": red, "restarts": n,
                         "cost_usd_estimate": cost, "diff_vs_baseline_usd": diff,
                         "diff_vs_baseline_pct": round(100 * diff / base_cost, 2) if base_cost else None,
                         "per_session": fmt(per)})
    return {
        "status": STATUS,
        "parameters": {"handover_tokens": handover, "rediscovery_tokens": list(rediscovery),
                       "context_thresholds": list(thresholds),
                       "triggers": list(triggers), "system_prompt_tokens_by_session": {str(k): v for k, v in system.items()}},
        "assumptions": ASSUMPTIONS,
        "baseline": baseline,
        "rows": rows,
    }
