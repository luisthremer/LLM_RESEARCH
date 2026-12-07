import json
import unittest
from pathlib import Path

PRICES = Path(__file__).resolve().parent.parent / "prices" / "prices.json"
FIELDS = ["input", "output", "cache_read", "cache_write_5m", "cache_write_1h"]


def numeric(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


class PriceTableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = json.loads(PRICES.read_text())

    def test_header_has_source_url_and_retrieval_date(self):
        self.assertRegex(self.table["source_url"], r"^https://")
        self.assertRegex(self.table["retrieved"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(self.table["unit"], "USD per million tokens")

    def test_every_family_is_covered(self):
        families = {m["family"] for m in self.table["models"].values()}
        self.assertTrue({"opus", "sonnet", "haiku"} <= families)

    def test_every_model_has_all_numeric_prices(self):
        for name, m in self.table["models"].items():
            for f in FIELDS:
                self.assertTrue(numeric(m[f]), f"{name}.{f}={m.get(f)!r}")
            self.assertTrue(m["id_prefix"].startswith("claude-"), name)
            for tier in m.get("tiers", []):
                for f in FIELDS:
                    self.assertTrue(numeric(tier[f]), f"{name} tier {f}")
                self.assertTrue(numeric(tier["over_prompt_tokens"]))

    def test_cache_prices_are_ordered(self):
        for name, m in self.table["models"].items():
            self.assertLess(m["cache_read"], m["input"], name)
            self.assertLess(m["input"], m["cache_write_5m"], name)
            self.assertLess(m["cache_write_5m"], m["cache_write_1h"], name)


if __name__ == "__main__":
    unittest.main()
