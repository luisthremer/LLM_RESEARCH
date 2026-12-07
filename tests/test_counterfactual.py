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


IDLE = ROOT / "fixtures" / "idle_pause"
# idle_pause fixture: six sessions of 3 requests (context 10000, 11000, 12000), gap
# before the 3rd request: 5m writes: 301 s (triggers), 3601 s (triggers), 300 s (no);
# 1h writes: 301 s (no), 3601 s (triggers), 3600 s (no).
IDLE_TRIGGERED = {"idle-5m-over", "idle-5m-wr-1h-gap", "idle-1h-over"}
IDLE_NOT = {"idle-1h-wr-5m-gap", "idle-5m-equal", "idle-1h-equal"}


class ThresholdSweepTest(unittest.TestCase):
    def test_one_result_per_threshold_and_rediscovery(self):
        c = cf("--context-thresholds", "12000,15000")
        names = [r["trigger"] for r in c["rows"] if r["trigger"].startswith("context_threshold_")]
        self.assertEqual(sorted(set(names)), ["context_threshold_12000", "context_threshold_15000"])
        self.assertEqual(len(names), 2 * 3)
        self.assertEqual(c["parameters"]["context_thresholds"], [12000, 15000])

    def test_default_thresholds(self):
        c = cf()
        self.assertEqual(c["parameters"]["context_thresholds"], [50000, 100000, 150000, 200000, 300000])
        self.assertIn("context_threshold_300000", c["parameters"]["triggers"])

    def test_threshold_restart_costs(self):
        # 15000: context reaches 16000 after r3, restart before r4 (rediscovery 0 only).
        # r4: 1000 + 13000*2.5 = 33500; r5: 4000 + 1300 + 10000 = 15300;
        # total 26000+10500+11800+33500+15300 = 97100.
        c = cf("--context-thresholds", "15000")
        r = row(c, "context_threshold_15000", 0)
        self.assertEqual(r["restarts"], 1)
        self.assertAlmostEqual(r["cost_usd_estimate"], 0.0971, places=6)
        # S+H+R = 17000 >= threshold: a restart cannot help, session unchanged
        r = row(c, "context_threshold_15000", 5000)
        self.assertEqual(r["restarts"], 0)
        self.assertAlmostEqual(r["cost_usd_estimate"], 0.0691, places=6)

    def test_threshold_not_reached_or_useless(self):
        c = cf("--context-thresholds", "12000,30000")
        for t in ("12000", "30000"):  # 12000: S+H = 12000 already reaches it
            r = row(c, "context_threshold_" + t, 0)
            self.assertEqual(r["restarts"], 0)
            self.assertAlmostEqual(r["cost_usd_estimate"], 0.0691, places=6)


class IdlePauseTest(unittest.TestCase):
    def test_boundaries(self):
        c = json.loads(run_cli(str(IDLE)))["counterfactual"]
        base = c["baseline"]["per_session"]
        r = row(c, "idle_pause", 0)
        self.assertEqual(r["restarts"], len(IDLE_TRIGGERED))
        for sid in IDLE_TRIGGERED:
            self.assertNotEqual(r["per_session"][sid], base[sid], sid)
        for sid in IDLE_NOT:
            self.assertEqual(r["per_session"][sid], base[sid], sid)

    def test_idle_pause_cost(self):
        # sonnet 5.5, session idle-5m-over (micro-USD): r1 1000+25000 = 26000;
        # r2 1000+1000+2500 = 4500; r3 baseline 1000+1100+2500 = 4600 (total 35100).
        # Restart before r3, H=2000, R=0: writes 10000+2000+1000 = 13000 tokens:
        # 1000+32500 = 33500 (total 64000).
        c = json.loads(run_cli(str(IDLE)))["counterfactual"]
        self.assertAlmostEqual(c["baseline"]["per_session"]["idle-5m-over"], 0.0351, places=6)
        self.assertAlmostEqual(row(c, "idle_pause", 0)["per_session"]["idle-5m-over"], 0.064, places=6)

    def test_rule_in_assumptions_json_and_summary(self):
        c = json.loads(run_cli(str(FIX)))["counterfactual"]
        text = " ".join(c["assumptions"]).lower()
        for word in ["context-size threshold sweep", "--context-thresholds", "idle pause",
                     "5 minutes", "1 hour", "exactly equal"]:
            self.assertIn(word, text)
        summary = run_cli(str(FIX), "--summary")
        for a in c["assumptions"]:
            self.assertIn(a, summary)


class OneHourLifetimeTest(unittest.TestCase):
    def test_restart_in_1h_session_priced_at_1h_rate(self):
        # sonnet 5.5, all logged writes 1-hour (4 per million). micro-USD:
        # r1 1000+40000 = 41000; r2 2000+1000+12000 = 15000; r3 3000+1300+12000 = 16300 (total 72300).
        # git commit in r2: restart before r3, H=2000, R=0: writes 10000+2000+3000 = 15000 tokens
        # at the 1h rate: 3000+60000 = 63000 (total 119000; at the 5m rate it would be 40500).
        c = json.loads(run_cli(str(ROOT / "fixtures" / "counterfactual_1h")))["counterfactual"]
        self.assertAlmostEqual(c["baseline"]["cost_usd_estimate"], 0.0723, places=6)
        r = row(c, "git_commit", 0)
        self.assertEqual(r["restarts"], 1)
        self.assertAlmostEqual(r["cost_usd_estimate"], 0.119, places=6)

    def test_assumption_states_lifetime_rule(self):
        c = json.loads(run_cli(str(FIX)))["counterfactual"]
        self.assertIn("1-hour rate if the session wrote any 1-hour cache", " ".join(c["assumptions"]))


if __name__ == "__main__":
    unittest.main()
