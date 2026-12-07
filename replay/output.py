"""Output formats beyond JSON: CSV, plus the known-limitations block shared by every format.

CSV layout: leading comment lines (prefix '#') carry the known limitations, then a
header `path,value` and one row per leaf of the JSON report. Paths are dotted keys,
list items are indexed (for example counterfactual.rows.0.cost_usd_estimate), so any
new report section or trigger type appears automatically. Booleans are written as
true/false, null as an empty value.
"""
import csv
import io

KNOWN_LIMITATIONS = [
    "The replay estimates cost only and says nothing about quality (that comes from the local runs).",
    "Cache expiry over time is estimated, not measured.",
    "Rediscovery cost is a parameter, not a measured value.",
    "Edits made through Bash are not captured in the side files.",
    "Two sessions on the same branch in the same worktree may overwrite each other's handover.",
]


def flatten(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from flatten(v, prefix + "." + k if prefix else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from flatten(v, "%s.%d" % (prefix, i))
    else:
        yield prefix, obj


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v).lower()
    return repr(v) if isinstance(v, float) else str(v)


def to_csv(report):
    out = io.StringIO()
    out.write("# Known limitations\n")
    for lim in report["known_limitations"]:
        out.write("# - %s\n" % lim)
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["path", "value"])
    for path, v in flatten({k: v for k, v in report.items() if k != "known_limitations"}):
        w.writerow([path, _cell(v)])
    return out.getvalue()
