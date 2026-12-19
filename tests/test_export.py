"""Regression cases for rc.2 scenario drift and incomplete direct exports."""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools.auto_demo import demonstrate, scenario
from tools.contracts import ROOT, read
from tools.demo_report import replay
from tools.discount_demo import run
from tools.engine import validate


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def verify(self, name, directory, statuses):
        rows = read(directory / "tasks.json", "tasks")
        self.assertEqual([r["status"] for r in rows], statuses)
        validate(rows, directory)
        requested = read(directory / "request.json", "tasks")
        self.assertEqual(requested, scenario(name))
        for t in rows:
            self.assertEqual(t["verification"], "automated")
            self.assertEqual(t["risk"], "high" if name == "critical" else "low")
            if t["status"] == "done":
                self.assertEqual(t["approval"]["by"], "simulation")
                self.assertEqual(read(directory / t["report"], "report")["task"], t["id"])
            else:
                self.assertNotIn("approval", t)
        return rows

    def test_isolated_cli(self):
        out = self.root / "sample"
        cmd = [sys.executable, "-B", "-m", "tools.auto_demo", "isolated", "--output", str(out)]
        result = json.loads(subprocess.check_output(cmd, cwd=ROOT))
        self.assertEqual(result, json.loads((out / "decision.json").read_text("utf8")))
        self.assertTrue(result["complete"])
        rows = self.verify("isolated", out / "direct", ["done"])
        self.assertEqual([t["id"] for t in rows], ["D2"])
        self.assertEqual(rows[0]["depends"], [])
        self.assertEqual(validate(rows, out / "direct"), [])
        self.assertNotEqual(subprocess.run(cmd, cwd=ROOT, capture_output=True).returncode, 0)

    def test_critical(self):
        outcome = demonstrate("critical", 42, output=self.root)
        self.assertEqual(outcome["decision"]["mode"], "routed")
        self.verify("critical", self.root / "routed", ["done"] * 3)

    def test_compact(self):
        outcome = demonstrate("reviewed", 41, output=self.root)
        self.assertTrue(outcome["complete"])
        self.verify("reviewed", self.root / "compact", ["done"] * 3)

    def test_compact_retry_keeps_both_attempts(self):
        outcome = demonstrate("reviewed", 42, output=self.root)
        self.assertEqual(outcome["tokens"], 5856)
        self.verify("reviewed", self.root / "compact", ["done", "blocked", "pending"])
        self.verify("reviewed", self.root / "routed", ["done"] * 3)
        for record in outcome["attempts"]:
            replay(record)

    def test_direct_retry_expands_only_the_second_attempt(self):
        answers = iter([">", "threshold", ">=", "accept"])

        def fake(prompt, choices, seed):
            return {"choice": next(answers), "summary": "Example"}, {"input": 1, "output": 1}

        with patch("tools.auto_demo.infer", fake):
            result = demonstrate("isolated", 42, live=True, output=self.root)
        self.assertEqual([r["complete"] for r in result["attempts"]], [False, True])
        self.verify("isolated", self.root / "direct", ["blocked"])
        rows = self.verify("isolated", self.root / "routed", ["done"] * 3)
        self.assertEqual(rows[1]["depends"], ["D1"])
        for record in result["attempts"]:
            replay(record)

    def test_direct_benchmark_failure(self):
        def wrong(*args):
            return {"choice": ">", "summary": "Example"}, {}
        result = run("direct", 1, wrong, self.root / "attempt")
        self.assertFalse(result["complete"])
        self.verify("isolated", self.root / "attempt", ["blocked"])

    def test_reviewer_rejection_preserves_evidence(self):
        answers = iter(["threshold", ">=", "reject"])

        def fake(prompt, choices, seed):
            return {"choice": next(answers), "summary": "Example"}, {"input": 1, "output": 1}

        with patch("tools.auto_demo.infer", fake):
            result = demonstrate("critical", 41, live=True, output=self.root)
        self.assertFalse(result["complete"])
        self.assertEqual(len(result["attempts"]), 1)
        self.assertEqual(result["attempts"][0]["passed"], 8)
        self.verify("critical", self.root / "routed", ["done", "done", "blocked"])

    def test_changed_request_rejected_before_inference(self):
        request = scenario("critical")
        request[0]["risk"] = "low"
        with self.assertRaisesRegex(ValueError, "changed after routing"):
            run("routed", 41, self.fail, scenario_name="critical", request=request)
