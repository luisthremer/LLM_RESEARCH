import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def ignored(path):
    r = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
    return r.returncode == 0


class GitignoreTest(unittest.TestCase):
    def test_jsonl_in_output_is_ignored(self):
        self.assertTrue(ignored("output/x.jsonl"))

    def test_jsonl_in_reports_is_ignored(self):
        self.assertTrue(ignored("reports/x.jsonl"))

    def test_jsonl_elsewhere_is_ignored(self):
        self.assertTrue(ignored("x.jsonl"))

    def test_jsonl_in_fixtures_is_not_ignored(self):
        self.assertFalse(ignored("fixtures/x.jsonl"))


if __name__ == "__main__":
    unittest.main()
