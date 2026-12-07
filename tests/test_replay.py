import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "fixtures" / "basic"


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "replay", *args],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout


class ReplayBasicTest(unittest.TestCase):
    def test_duplicates_count_the_largest_record(self):
        out = json.loads(run_cli(str(FIX)))
        sonnet = out["models"]["claude-sonnet-5-5-20260101"]
        # req_1 appears 4 times with output 10, 50, 120, 80: 120 is kept
        self.assertEqual(sonnet["output"], 120 + 30)
        self.assertEqual(out["requests"], 3)

    def test_output_has_price_table_date(self):
        out = json.loads(run_cli(str(FIX)))
        self.assertRegex(out["price_table"]["retrieved"], r"^\d{4}-\d{2}-\d{2}$")

    def test_lifetimes_priced_separately(self):
        out = json.loads(run_cli(str(FIX)))
        # req_2 (sonnet 5.5): 20 in, 30 out, 2000 read, 100 x 5m, 200 x 1h
        # = 20*2 + 30*10 + 2000*0.10 + 100*2.50 + 200*4 = 1590 micro-USD
        # req_1 (no split) adds 100*2 + 120*10 + 1000*0.10 = 1500 micro-USD
        sonnet = out["models"]["claude-sonnet-5-5-20260101"]
        self.assertEqual(sonnet["cache_write_5m"], 100)
        self.assertEqual(sonnet["cache_write_1h"], 200)
        self.assertAlmostEqual(sonnet["cost_usd_estimate"], 0.00309, places=6)

    def test_unsplit_writes_on_own_line_and_not_priced(self):
        out = json.loads(run_cli(str(FIX)))
        self.assertEqual(out["totals"]["cache_write_unsplit"], 500)
        self.assertEqual(out["models"]["claude-sonnet-5-5-20260101"]["cache_write_unsplit"], 500)
        self.assertIn("cache_write_unsplit", " ".join(out["assumptions"]))

    def test_cost_labelled_as_estimate(self):
        out = json.loads(run_cli(str(FIX)))
        self.assertNotIn("cost_usd", out["totals"])
        self.assertIn("cost_usd_estimate", out["totals"])
        self.assertIn("estimate", out["cost_note"].lower())

    def test_json_matches_stored_expected_file(self):
        out = json.loads(run_cli(str(FIX)))
        expected = json.loads((FIX / "expected.json").read_text())
        self.assertEqual(out, expected)


if __name__ == "__main__":
    unittest.main()
