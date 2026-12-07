"""Map short model aliases (for example "sonnet") to a full model ID of the same family."""
import re
from datetime import datetime

FAMILIES = ["fable", "mythos", "opus", "sonnet", "haiku"]
_FULL = re.compile(r"^claude-(%s)-\d" % "|".join(FAMILIES))
_ALIAS = re.compile(r"^(%s)(\[.*\])?$" % "|".join(FAMILIES))


def full_family(model):
    m = _FULL.match(model)
    return m.group(1) if m else None


def alias_family(model):
    m = _ALIAS.match(model)
    return m.group(1) if m else None


def _t(req):
    try:
        return datetime.fromisoformat(req["timestamp"].replace("Z", "+00:00"))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def _nearest(req, candidates):
    t = _t(req)
    timed = [(abs((_t(c) - t).total_seconds()), c["model"]) for c in candidates if t and _t(c)]
    return min(timed)[1] if timed else None


def resolve(requests):
    """Return (mapped, unmapped_pairs).

    mapped: requests with `model` replaced by a full ID (alias kept in `alias`).
    unmapped_pairs: (request, reason). Rule order: same session, then same date
    across logs; never another family.
    """
    full = [r for r in requests if full_family(r["model"])]
    mapped, unmapped = [], []
    for r in requests:
        if full_family(r["model"]):
            mapped.append(r)
            continue
        fam = alias_family(r["model"])
        if not fam:
            unmapped.append((r, "model is neither a full model ID nor a known alias"))
            continue
        same_fam = [c for c in full if full_family(c["model"]) == fam]
        date = (r.get("timestamp") or "")[:10]
        target = _nearest(r, [c for c in same_fam if c["session_id"] == r["session_id"]])
        if target is None and date:
            target = _nearest(r, [c for c in same_fam if (c.get("timestamp") or "")[:10] == date])
        if target is None:
            unmapped.append((r, "no %s full model ID in the same session or on the same date" % fam))
        else:
            mapped.append({**r, "model": target, "alias": r["model"]})
    return mapped, unmapped
