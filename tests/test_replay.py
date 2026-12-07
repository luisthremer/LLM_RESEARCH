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

    def test_json_matches_stored_expected_file(self):
        out = json.loads(run_cli(str(FIX)))
        expected = json.loads((FIX / "expected.json").read_text())
        self.assertEqual(out, expected)


if __name__ == "__main__":
    unittest.main()
