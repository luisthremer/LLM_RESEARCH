"""CLI: python3 -m replay LOG_FOLDER  (reads logs only, makes no model calls)."""
import argparse
import json

from . import counterfactual
from .events import handover_sizes, read_events
from .output import to_csv
from .parse import read_markers, read_requests
from .pricing import load_prices
from .report import build_report, summary_text


def main(argv=None):
    p = argparse.ArgumentParser(prog="replay", description=__doc__)
    p.add_argument("folder", help="folder with session logs (*.jsonl, searched recursively)")
    p.add_argument("--handover-tokens", type=int, default=None,
                   help="handover size in tokens for counterfactual restarts (default: mean measured size from --event-log if any, else %d)" % counterfactual.DEFAULT_HANDOVER_TOKENS)
    p.add_argument("--event-log", metavar="PATH", help="plugin event log (events.jsonl): splits sessions into with-plugin and without-plugin and reports measured handover sizes")
    p.add_argument("--context-thresholds", type=lambda v: [int(x) for x in v.split(",") if x],
                   default=list(counterfactual.DEFAULT_THRESHOLDS), metavar="N,N,...",
                   help="context-size thresholds (tokens) to sweep, comma separated (default %s)"
                   % ",".join(map(str, counterfactual.DEFAULT_THRESHOLDS)))
    p.add_argument("--summary", action="store_true", help="print a readable text summary instead of JSON")
    p.add_argument("--format", choices=["json", "csv"], default="json",
                   help="machine-readable format (default json); csv has the limitations as leading '#' lines")
    args = p.parse_args(argv)
    stats = {}
    event_log, handover, source = None, args.handover_tokens, "set by --handover-tokens"
    if args.event_log:
        events, skipped = read_events(args.event_log)
        _, measured = handover_sizes(events)
        if handover is None:
            handover, source = (measured, "measured, from the event log") if measured is not None else (
                counterfactual.DEFAULT_HANDOVER_TOKENS, "default, no measured sizes in the event log")
        event_log = {"events": events, "skipped_lines": skipped, "handover_source": source}
    if handover is None:
        handover = counterfactual.DEFAULT_HANDOVER_TOKENS
    report = build_report(read_requests(args.folder, stats), load_prices(), read_markers(args.folder),
                          handover=handover, thresholds=args.context_thresholds,
                          skipped_lines=stats["skipped_lines"], event_log=event_log)
    if args.summary:
        print(summary_text(report))
    elif args.format == "csv":
        print(to_csv(report), end="")
    else:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
