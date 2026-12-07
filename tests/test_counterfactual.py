import json
import unittest

from tests.test_replay import ROOT, run_cli

FIX = ROOT / "fixtures" / "counterfactual"

# Hand-computed (micro-USD = tokens x USD-per-million), sonnet 5.5:
# input 2, output 10, cache_read 0.10, cache_write_5m 2.50.
# Requests r1..r5: context 10000, 13000, 16000, 17000, 21000 tokens;
# outputs 100, 200, 300, 100, 400. Commit call in r2, /clear after r4.
# System prompt estimate S = 10000 (first request context). Handover H = 2000.
# Baseline: 26000 + 10500 + 11800 + 5100 + 15700 = 69100.
# git_commit restart before r3, H=2000:
#   rediscovery 0:     26000+10500+40500+5000+15600  = 97600
#   rediscovery 5000:  26000+10500+53000+5500+16100  = 111100
#   rediscovery 20000: 26000+10500+90500+7000+17600  = 151600
# clear restart before r5, H=2000:
#   0: 26000+10500+11800+5100+44000 = 97400
#   5000: 109900   20000: 147400
# git_commit, H=4000, rediscovery 0: 103000


def cf(*args):
    return json.loads(run_cli(str(FIX), *args))["counterfactual"]


def row(c, trigger, rediscovery):
    (r,) = [r for r in c["rows"] if r["trigger"] == trigger and r["rediscovery_tokens"] == rediscovery]
    return r


class CounterfactualTest(unittest.TestCase):
    def test_baseline_equals_actual_totals(self):
        out = json.loads(run_cli(str(FIX)))
        base = out["counterfactual"]["baseline"]
        self.assertEqual(base["cost_usd_estimate"], out["totals"]["cost_usd_estimate"])
        self.assertAlmostEqual(base["cost_usd_estimate"], 0.0691, places=6)
        self.assertEqual(base["restarts"], 0)

    def test_commit_trigger_all_rediscovery_values(self):
        c = cf()
        for red, micro in [(0, 97600), (5000, 111100), (20000, 151600)]:
            r = row(c, "git_commit", red)
            self.assertAlmostEqual(r["cost_usd_estimate"], micro / 1e6, places=6)
            self.assertAlmostEqual(r["diff_vs_baseline_usd"], (micro - 69100) / 1e6, places=6)
            self.assertEqual(r["restarts"], 1)

    def test_clear_trigger_all_rediscovery_values(self):
        c = cf()
        for red, micro in [(0, 97400), (5000, 109900), (20000, 147400)]:
            r = row(c, "clear", red)
            self.assertAlmostEqual(r["cost_usd_estimate"], micro / 1e6, places=6)
            self.assertAlmostEqual(r["diff_vs_baseline_usd"], (micro - 69100) / 1e6, places=6)

    def test_handover_size_flag(self):
        c = cf("--handover-tokens", "4000")
        self.assertEqual(c["parameters"]["handover_tokens"], 4000)
        self.assertAlmostEqual(row(c, "git_commit", 0)["cost_usd_estimate"], 0.103, places=6)

    def test_default_parameters(self):
        p = cf()["parameters"]
        self.assertEqual(p["handover_tokens"], 2000)
        self.assertEqual(p["rediscovery_tokens"], [0, 5000, 20000])
        self.assertEqual(p["system_prompt_tokens_by_session"], {"sess-cf": 10000})

    def test_assumptions_and_disclaimers_in_json_and_summary(self):
        c = cf()
        text = " ".join(c["assumptions"]).lower()
        for word in ["restart points", "system prompt", "handover size", "rediscovery",
                     "5-minute", "growth", "sidechain"]:
            self.assertIn(word, text)
        self.assertIn("unconfirmed", c["status"].lower())
        self.assertIn("#9", c["status"])
        self.assertIn("estimated, not measured", c["status"])
        summary = run_cli(str(FIX), "--summary")
        for a in c["assumptions"]:
            self.assertIn(a, summary)
        self.assertIn("baseline", summary.lower())
        self.assertIn("unconfirmed", summary.lower())
        self.assertIn("estimated, not measured", summary)

    def test_trigger_list_is_extensible(self):
        from replay.counterfactual import TRIGGERS
        self.assertIn("git_commit", TRIGGERS)
        self.assertIn("clear", TRIGGERS)


if __name__ == "__main__":
    unittest.main()
