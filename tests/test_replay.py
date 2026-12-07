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
        # req_1 (no split) adds 100*2 + 120*10 + 1000*0.10 + 500*2.50 (unsplit at the 5m rate) = 2750 micro-USD
        sonnet = out["models"]["claude-sonnet-5-5-20260101"]
        self.assertEqual(sonnet["cache_write_5m"], 100)
        self.assertEqual(sonnet["cache_write_1h"], 200)
        self.assertAlmostEqual(sonnet["cost_usd_estimate"], 0.00434, places=6)

    def test_unsplit_writes_on_own_line_priced_at_5m_rate(self):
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


def fx(name):
    return json.loads(run_cli(str(ROOT / "fixtures" / name)))


class AliasMappingTest(unittest.TestCase):
    def test_same_session_nearest_in_time(self):
        out = fx("mapping_same_session")
        # alias at 10:50 -> sonnet-5-5 (11:00) in same session, not sonnet-4-6 of other session (10:51)
        self.assertEqual(out["models"]["claude-sonnet-5-5-20260101"]["output"], 107)
        self.assertEqual(out["models"]["claude-sonnet-4-6-20260101"]["output"], 100)
        self.assertEqual(out["unmapped"], [])

    def test_same_date_across_logs(self):
        out = fx("mapping_same_date")
        # alias at 09:00 -> opus-4-7 (09:30), nearest on the same date; 4-5 is on another date
        self.assertEqual(out["models"]["claude-opus-4-7"]["output"], 105)
        self.assertEqual(out["models"]["claude-opus-4-8"]["output"], 100)
        self.assertEqual(out["models"]["claude-opus-4-5"]["output"], 100)
        self.assertEqual(out["unmapped"], [])

    def test_alias_never_maps_across_families(self):
        out = fx("mapping_cross_family")
        self.assertEqual([u["model"] for u in out["unmapped"]], ["haiku"])
        self.assertNotIn("haiku", out["models"])
        self.assertEqual(out["models"]["claude-sonnet-5-5-20260101"]["output"], 100)
        self.assertEqual(out["haiku"]["requests"], 0)

    def test_unmapped_listed_and_excluded_from_totals(self):
        out = fx("mapping_unmapped")
        by = {u["model"]: u for u in out["unmapped"]}
        self.assertEqual(sorted(by), ["claude-sonnet-9-9", "mystery-model", "sonnet"])
        self.assertEqual(by["sonnet"]["output"], 4)
        self.assertIn("price table", by["claude-sonnet-9-9"]["reason"])
        # totals: opus 100 + haiku 50 only
        self.assertEqual(out["totals"]["output"], 150)
        self.assertEqual(out["requests"], 2)
        self.assertEqual(out["unmapped_requests"], 3)

    def test_haiku_own_line_and_in_total(self):
        out = fx("mapping_unmapped")
        self.assertEqual(out["haiku"]["output"], 50)
        self.assertEqual(out["haiku"]["requests"], 1)
        self.assertEqual(out["models"]["claude-haiku-4-5-20251001"]["output"], 50)
        # opus 100 out * 25 + haiku 50 out * 5 + input 20 * (5 and 1) = 2750 + 100 + 10 ... see below
        # opus: 10*5 + 100*25 = 2550; haiku: 10*1 + 50*5 = 260; total 2810 micro-USD
        self.assertAlmostEqual(out["totals"]["cost_usd_estimate"], 0.00281, places=6)
        self.assertAlmostEqual(out["haiku"]["cost_usd_estimate"], 0.00026, places=6)

    def test_main_sidechain_split_and_versions(self):
        out = fx("mapping_same_date")
        self.assertEqual(out["split"]["sidechain"]["requests"], 1)
        self.assertEqual(out["split"]["sidechain"]["output"], 5)
        self.assertEqual(out["split"]["main"]["requests"], 3)
        self.assertEqual(out["split"]["main"]["output"], 300)
        self.assertEqual(out["claude_code_versions"], ["1.0.1"])
        self.assertEqual(fx("basic")["claude_code_versions"], ["9.9.9"])


if __name__ == "__main__":
    unittest.main()
