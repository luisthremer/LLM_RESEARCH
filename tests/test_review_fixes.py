"""Regression tests for the code-review findings. All logs are small synthetic ones written here."""
import json
import tempfile
import unittest
from pathlib import Path

from replay.parse import read_markers, read_requests
from tests.test_replay import ROOT, run_cli


def rec(rid, sid, ts, model="claude-sonnet-5-5-20260101", out=0, read=0, w5=0, wu=0, cmd=None, usage=None):
    if usage is None:
        usage = {"input_tokens": 0, "output_tokens": out, "cache_read_input_tokens": read,
                 "cache_creation_input_tokens": w5 + wu}
        if w5:
            usage["cache_creation"] = {"ephemeral_5m_input_tokens": w5, "ephemeral_1h_input_tokens": 0}
    content = [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}] if cmd else []
    return {"type": "assistant", "requestId": rid, "sessionId": sid, "isSidechain": False,
            "timestamp": ts, "message": {"model": model, "content": content, "usage": usage}}


class Logs:
    """Temporary log folder; files are given as name -> list of records or raw bytes."""
    def __init__(self, test, files):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        for name, content in files.items():
            data = content if isinstance(content, bytes) else \
                "".join(json.dumps(r) + "\n" for r in content).encode()
            (self.path / name).write_bytes(data)

    def run(self, *args):
        return json.loads(run_cli(str(self.path), *args))

    def cf_row(self, trigger, red, *args):
        c = self.run(*args)["counterfactual"]
        (r,) = [r for r in c["rows"] if r["trigger"] == trigger and r["rediscovery_tokens"] == red]
        return c, r


class TierTest(unittest.TestCase):  # finding 1
    H = "claude-haiku-5-5-20260101"

    def test_actual_totals_use_tier_only_over_the_limit(self):
        over = Logs(self, {"a.jsonl": [rec("r1", "s", "2026-01-01T10:00:00Z", self.H, out=1000, read=150000)]})
        # tier: 150000*0.05 + 1000*2.50 = 10000 micro-USD
        self.assertAlmostEqual(over.run()["totals"]["cost_usd_estimate"], 0.01, places=6)
        at = Logs(self, {"a.jsonl": [rec("r1", "s", "2026-01-01T10:00:00Z", self.H, out=1000, read=100000)]})
        # exactly at the limit is not over: 100000*0.01 + 1000*0.50 = 1500 micro-USD
        self.assertAlmostEqual(at.run()["totals"]["cost_usd_estimate"], 0.0015, places=6)

    def test_counterfactual_uses_tier(self):
        logs = Logs(self, {"a.jsonl": [
            rec("r1", "s", "2026-01-01T10:00:00Z", self.H, w5=90000),
            rec("r2", "s", "2026-01-01T10:00:01Z", self.H, read=90000, w5=5000, cmd="git commit -m x"),
            rec("r3", "s", "2026-01-01T10:00:02Z", self.H, read=95000, w5=5000)]})
        c, r = logs.cf_row("git_commit", 20000)
        # baseline: 11250 + 1525 + 1575 = 14350 micro-USD (no request over 100000)
        self.assertAlmostEqual(c["baseline"]["cost_usd_estimate"], 0.01435, places=6)
        # restart before r3: 90000+2000+20000+5000 = 117000 tokens at the tier 5m rate 0.625 = 73125
        self.assertAlmostEqual(r["cost_usd_estimate"], (11250 + 1525 + 73125) / 1e6, places=6)
        self.assertNotIn("not applied", " ".join(c["assumptions"]))


class UnsplitTest(unittest.TestCase):  # finding 2
    def test_unsplit_priced_at_5m_rate_on_both_sides(self):
        logs = Logs(self, {"a.jsonl": [
            rec("r1", "s", "2026-01-01T10:00:00Z", wu=10000),
            rec("r2", "s", "2026-01-01T10:00:01Z", read=10000, wu=1000, cmd="git commit -m x"),
            rec("r3", "s", "2026-01-01T10:00:02Z", read=11000, wu=1000)]})
        out = logs.run()
        # sonnet 5.5, unsplit at the 5m rate 2.50: 25000 + 3500 + 3600 = 32100 micro-USD
        self.assertAlmostEqual(out["totals"]["cost_usd_estimate"], 0.0321, places=6)
        c, r = logs.cf_row("git_commit", 0)
        self.assertAlmostEqual(c["baseline"]["cost_usd_estimate"], 0.0321, places=6)
        # restart before r3: 13000 tokens at 2.50 = 32500 -> 25000 + 3500 + 32500
        self.assertAlmostEqual(r["cost_usd_estimate"], 0.061, places=6)
        text = " ".join(out["assumptions"] + c["assumptions"]).lower()
        self.assertIn("5-minute rate", text)
        self.assertNotIn("excludes them", text)


class TolerantParseTest(unittest.TestCase):  # findings 3 and 4
    def test_bad_byte_does_not_crash_and_is_counted(self):
        good = json.dumps(rec("r1", "s", "2026-01-01T10:00:00Z", out=5, read=100)).encode() + b"\n"
        logs = Logs(self, {"a.jsonl": b"\xff\xfe broken\n" + good + b'{"type": "assistant", "requestId": "x"}\n'})
        out = logs.run()
        self.assertEqual(out["requests"], 1)
        self.assertEqual(out["skipped_lines"], 2)

    def test_null_usage_fields_count_as_zero(self):
        usage = {"input_tokens": None, "output_tokens": 5, "cache_read_input_tokens": None,
                 "cache_creation_input_tokens": None, "cache_creation": None}
        logs = Logs(self, {"a.jsonl": [rec("r1", "s", "2026-01-01T10:00:00Z", usage=usage)]})
        (r,) = read_requests(logs.path)
        self.assertEqual((r["output"], r["input"], r["cache_read"], r["cache_write_unsplit"]), (5, 0, 0, 0))

    def test_partial_split_remainder_is_unsplit(self):
        usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                 "cache_creation_input_tokens": 300,
                 "cache_creation": {"ephemeral_5m_input_tokens": 100, "ephemeral_1h_input_tokens": None}}
        logs = Logs(self, {"a.jsonl": [rec("r1", "s", "2026-01-01T10:00:00Z", usage=usage)]})
        (r,) = read_requests(logs.path)
        self.assertEqual((r["cache_write_5m"], r["cache_write_1h"], r["cache_write_unsplit"]), (100, 0, 200))


class DropTest(unittest.TestCase):  # finding 5
    def test_threshold_follows_real_context_drop(self):
        ts = "2026-01-01T10:00:%02dZ"
        ctxs = [10000, 20000, 12000, 22000, 24000]  # compaction before the 3rd request
        prev, recs = 0, []
        for i, c in enumerate(ctxs):
            recs.append(rec("r%d" % i, "s", ts % i, read=min(prev, c), w5=max(c - prev, 0) if i else c))
            prev = c
        logs = Logs(self, {"a.jsonl": recs})
        c, r = logs.cf_row("context_threshold_25000", 0, "--context-thresholds", "25000")
        self.assertEqual(r["restarts"], 0)  # real context never reaches 25000 before a restart


class DocumentedLimitTest(unittest.TestCase):  # finding 7
    def test_clear_with_new_session_id_is_documented(self):
        c = json.loads(run_cli(str(ROOT / "fixtures" / "counterfactual")))["counterfactual"]
        self.assertIn("new session id", " ".join(c["assumptions"]).lower())
        self.assertIn("new session id", (ROOT / "README.md").read_text().lower())


class OrderTest(unittest.TestCase):  # finding 9
    def test_session_split_over_files_in_reverse_name_order(self):
        logs = Logs(self, {
            "b.jsonl": [rec("r1", "s", "2026-01-01T10:00:00Z", w5=10000),
                        rec("r2", "s", "2026-01-01T10:00:01Z", read=10000, w5=3000, cmd="git commit -m x")],
            "a.jsonl": [rec("r3", "s", "2026-01-01T10:00:02Z", read=13000, w5=3000),
                        rec("r4", "s", "2026-01-01T10:00:03Z", read=16000, w5=1000)]})
        c, r = logs.cf_row("git_commit", 0)
        self.assertEqual(c["parameters"]["system_prompt_tokens_by_session"], {"s": 10000})
        self.assertEqual(r["restarts"], 1)


class CommitRegexTest(unittest.TestCase):  # finding 10
    def kinds(self, cmds):
        recs = [rec("r%d" % i, "s", "2026-01-01T10:00:%02dZ" % i, cmd=c) for i, c in enumerate(cmds)]
        logs = Logs(self, {"a.jsonl": recs})
        return {m["seq"][2] for m in read_markers(logs.path) if m["kind"] == "git_commit"}

    def test_commit_forms(self):
        cmds = ["git commit -m a",                       # 0 yes
                "git -C some/dir commit -m a",            # 1 yes
                "git -c user.name=x commit -m a",         # 2 yes
                "git -C 'my dir' -c a.b=c commit -m a",   # 3 yes
                "git commit-tree abc123",                 # 4 no
                "git commit --dry-run",                   # 5 no
                "git status && git commit --dry-run -m a",  # 6 no
                "git status && git commit -m a",          # 7 yes
                "git log"]                                # 8 no
        self.assertEqual(self.kinds(cmds), {0, 1, 2, 3, 7})


if __name__ == "__main__":
    unittest.main()
