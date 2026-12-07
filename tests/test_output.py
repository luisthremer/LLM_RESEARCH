import csv
import io
import json
import unittest

from tests.test_replay import FIX, run_cli
from tests.test_counterfactual import FIX as CF_FIX

# One distinctive fragment of each required known-limitation statement.
LIMITATIONS = [
    "estimates cost only and says nothing about quality",
    "cache expiry over time is estimated, not measured",
    "rediscovery cost is a parameter",
    "edits made through Bash are not captured in the side files",
    "two sessions on the same branch in the same worktree may overwrite each other's handover",
]


def flatten(obj, prefix=""):
    """Independent flattener: dotted paths, list items by index."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from flatten(v, prefix + "." + k if prefix else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from flatten(v, "%s.%d" % (prefix, i))
    else:
        yield prefix, obj


def parse_csv(text):
    data = "\n".join(l for l in text.splitlines() if not l.startswith("#"))
    rows = list(csv.reader(io.StringIO(data)))
    assert rows[0] == ["path", "value"]
    return dict(rows[1:])


class OutputFormatsTest(unittest.TestCase):
    def test_every_format_states_every_limitation(self):
        for name, args in [("json", []), ("csv", ["--format", "csv"]), ("summary", ["--summary"])]:
            out = run_cli(str(FIX), *args)
            for lim in LIMITATIONS:
                self.assertIn(lim.lower(), out.lower(),"%s lacks: %s" % (name, lim))

    def test_csv_limitations_are_leading_comment_lines(self):
        lines = run_cli(str(FIX), "--format", "csv").splitlines()
        head = []
        for l in lines:
            if not l.startswith("#"):
                break
            head.append(l)
        for lim in LIMITATIONS:
            self.assertTrue(any(lim.lower() in l.lower() for l in head), lim)

    def test_csv_matches_json_on_fixtures(self):
        for fx in (FIX, CF_FIX):
            js = json.loads(run_cli(str(fx)))
            cs = parse_csv(run_cli(str(fx), "--format", "csv"))
            expected = {p: v for p, v in flatten(js) if not p.startswith("known_limitations")}
            self.assertEqual(set(cs), set(expected))
            for p, v in expected.items():
                if isinstance(v, bool):
                    self.assertEqual(cs[p], str(v).lower(), p)
                elif isinstance(v, (int, float)):
                    self.assertAlmostEqual(float(cs[p]), v, places=9, msg=p)
                else:
                    self.assertEqual(cs[p], "" if v is None else str(v), p)
            self.assertIn("counterfactual.rows.0.cost_usd_estimate", cs)


if __name__ == "__main__":
    unittest.main()
