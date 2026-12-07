"""CLI: python3 -m replay LOG_FOLDER  (reads logs only, makes no model calls)."""
import argparse
import json

from .parse import read_requests
from .pricing import load_prices
from .report import build_report


def main(argv=None):
    p = argparse.ArgumentParser(prog="replay", description=__doc__)
    p.add_argument("folder", help="folder with session logs (*.jsonl, searched recursively)")
    args = p.parse_args(argv)
    report = build_report(read_requests(args.folder), load_prices())
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
