import json
import unittest

from tests.test_replay import ROOT, run_cli

FIX = ROOT / "fixtures" / "plugin_split"
LOGS = str(FIX / "logs")
EVENTS = str(FIX / "events.jsonl")


def run(*extra):
    return json.loads(run_cli(LOGS, "--event-log", EVENTS, *extra))


class PluginSplitTest(unittest.TestCase):
    def test_sessions_split_by_event_log_presence(self):
        s = run()["plugin_split"]
        w, o = s["with_plugin"], s["without_plugin"]
        self.assertEqual((w["requests"], o["requests"]), (2, 1))
        self.assertEqual(w["totals"]["output"], 300)
        self.assertEqual(o["totals"]["output"], 20)
        self.assertAlmostEqual(w["totals"]["cost_usd_estimate"], 0.0058, places=6)
        self.assertAlmostEqual(o["totals"]["cost_usd_estimate"], 0.0008, places=6)
        self.assertEqual(w["counterfactual"]["baseline"]["cost_usd_estimate"], w["totals"]["cost_usd_estimate"])
        self.assertEqual(s["event_log"], {"events": 6, "skipped_lines": 1, "sessions": 2})

    def test_handover_sizes_overall_and_by_type(self):
        h = run()["plugin_split"]["handover_sizes"]
        self.assertEqual(h["overall"], {"count": 3, "mean": 666.67, "min": 400, "max": 1000})
        self.assertEqual(h["by_type"]["script"], {"count": 2, "mean": 500.0, "min": 400, "max": 600})
        self.assertEqual(h["by_type"]["model"], {"count": 1, "mean": 1000.0, "min": 1000, "max": 1000})

    def test_measured_size_replaces_default(self):
        out = run()
        self.assertEqual(out["counterfactual"]["parameters"]["handover_tokens"], 667)
        self.assertEqual(out["plugin_split"]["handover_sizes"]["handover_tokens_used"], 667)
        self.assertEqual(out["plugin_split"]["with_plugin"]["counterfactual"]["parameters"]["handover_tokens"], 667)
        self.assertIn("667", " ".join(out["assumptions"]))

    def test_explicit_flag_wins(self):
        out = run("--handover-tokens", "123")
        self.assertEqual(out["counterfactual"]["parameters"]["handover_tokens"], 123)
        self.assertEqual(out["plugin_split"]["handover_sizes"]["handover_tokens_used"], 123)

    def test_no_measured_sizes_keeps_default(self):
        out = json.loads(run_cli(LOGS, "--event-log", str(FIX / "no_sizes.jsonl")))
        self.assertEqual(out["counterfactual"]["parameters"]["handover_tokens"], 2000)
        self.assertEqual(out["plugin_split"]["handover_sizes"]["overall"]["count"], 0)

    def test_without_flag_no_split_section(self):
        self.assertNotIn("plugin_split", json.loads(run_cli(LOGS)))

    def test_csv_and_summary(self):
        csv_out = run_cli(LOGS, "--event-log", EVENTS, "--format", "csv")
        self.assertIn("plugin_split.with_plugin.requests,2", csv_out)
        self.assertIn("plugin_split.handover_sizes.by_type.script.count,2", csv_out)
        text = run_cli(LOGS, "--event-log", EVENTS, "--summary")
        self.assertIn("With plugin", text)
        self.assertIn("Without plugin", text)
        self.assertIn("script", text)

    def test_missing_event_log_file_is_empty(self):
        out = json.loads(run_cli(LOGS, "--event-log", str(FIX / "nope.jsonl")))
        self.assertEqual(out["plugin_split"]["with_plugin"]["requests"], 0)
        self.assertEqual(out["plugin_split"]["without_plugin"]["requests"], 3)


class AliasAcrossGroupsTest(unittest.TestCase):
    def test_groups_sum_to_overall_when_alias_resolves_via_other_group(self):
        fix = ROOT / "fixtures" / "plugin_split_alias"
        out = json.loads(run_cli(str(fix / "logs"), "--event-log", str(fix / "events.jsonl")))
        s = out["plugin_split"]
        w, o = s["with_plugin"], s["without_plugin"]
        self.assertEqual(out["requests"], 2)
        self.assertEqual(w["requests"] + o["requests"], out["requests"])
        self.assertEqual(w["unmapped_requests"] + o["unmapped_requests"], out["unmapped_requests"])
        self.assertEqual(w["totals"]["output"] + o["totals"]["output"], out["totals"]["output"])
        self.assertAlmostEqual(w["totals"]["cost_usd_estimate"] + o["totals"]["cost_usd_estimate"],
                               out["totals"]["cost_usd_estimate"], places=6)


if __name__ == "__main__":
    unittest.main()
