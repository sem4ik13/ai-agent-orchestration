import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools.contracts import ROOT, read
from tools.demo_report import replay, summarize
from tools.discount_demo import FIXTURE, OPS, prices, run
from tools.engine import validate
from tools.local_model import infer
from tools.recovery_demo import recover


class DemonstrationTests(unittest.TestCase):
    def test_only_one_fix(self):
        winners = [op for op in OPS if all(case["pass"] for case in prices(FIXTURE, op))]
        self.assertEqual(winners, [">="])
        with self.assertRaises(ValueError):
            prices(FIXTURE, "invalid")

    def test_recorded_queues_and_source(self):
        for series in ("local-01", "local-02", "context"):
            base = ROOT / "benchmarks" / series
            for path in base.glob("*/corrected.py"):
                before = (path.parent / "original.py").read_text(encoding="utf-8")
                self.assertEqual(before, (FIXTURE / "original.py").read_text(encoding="utf-8"))
                self.assertEqual(path.read_text(encoding="utf-8"),
                                 before.replace("cents > 10000", "cents >= 10000"))
                queue = read(path.parent / "tasks.json", "tasks")
                self.assertEqual(validate(queue, path.parent), [])
                self.assertTrue(all(t["status"] == "done" for t in queue))
                if path.parent.name == "direct":
                    self.assertEqual([t["id"] for t in queue], ["D2"])

    def test_offline_replay(self):
        for series in ("local-01", "local-02", "context"):
            path = ROOT / "benchmarks" / series / "results.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            summarize(data)
            for record in data["runs"]:
                replay(record)
            data["runs"].pop()
            with self.assertRaises(ValueError):
                summarize(data)

    def test_recovery(self):
        data = json.loads((ROOT / "benchmarks/recovery.json").read_text(encoding="utf-8"))
        records = iter(data["retry"])
        result = recover(lambda *args: (next(records), {}))
        self.assertEqual(result, data)
        self.assertEqual(result["passed_after_fault"], 7)
        self.assertEqual(result["passed_after_retry"], 8)
        self.assertEqual(result["final"], ["done", "done", "review"])

    def test_wrong_order_stops(self):
        def wrong(prompt, choices, seed):
            return {"choice": choices[0], "summary": "Example failure"}, {}
        with TemporaryDirectory() as temp:
            path = Path(temp) / "copy"
            result = run("routed", 1, wrong, path)
            self.assertFalse(result["complete"])
            self.assertEqual(result["passed"], 7)
            rows = read(path / "tasks.json", "tasks")
            self.assertEqual([r["status"] for r in rows], ["done", "blocked", "pending"])

    def test_unexpected_choice(self):
        with self.assertRaises(ValueError):
            run("direct", 1, lambda *args: ({"choice": "invalid"}, {}))

    @patch("tools.local_model.model_info", return_value={})
    def test_local_response_validation(self, _metadata):
        invalid = [{"done": False}, {"done": True, "done_reason": "stop",
                    "message": {"content": '{"choice":"bad","summary":"bad"}'}}]
        for data in invalid:
            with patch("tools.local_model.api", return_value=data), self.assertRaises(ValueError):
                infer("test", OPS, 1)

    def test_retry_accounting(self):
        from tools.retry_failed import retry
        context = ROOT / "benchmarks/context/results.json"
        saved = ROOT / "benchmarks/retry/retries.json"
        data = json.loads(context.read_text(encoding="utf-8"))
        recorded = json.loads(saved.read_text(encoding="utf-8"))
        calls = iter(recorded[0]["retry"]["calls"])

        def offline(prompt, choices, seed):
            call = next(calls)
            self.assertEqual(call["prompt_bytes"], len(prompt.encode()))
            return call, {k: call[k] for k in ("input", "output")}

        with TemporaryDirectory() as temp:
            result = retry(data, offline, Path(temp) / "retry")
            self.assertTrue(result[0]["retry"]["complete"])
            self.assertEqual(result[0]["both_attempts_tokens"], 5856)
            self.assertEqual(result[0]["both_attempts_tokens"], recorded[0]["both_attempts_tokens"])
