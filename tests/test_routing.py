import json
import unittest
from unittest.mock import patch

from tools.auto_demo import demonstrate, scenario
from tools.context_builder import build
from tools.discount_demo import FIXTURE
from tools.engine import transition
from tools.routing import decide, execute


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.rows = scenario("isolated")

    def route(self):
        return decide(self.rows, FIXTURE, "D2")["mode"]

    def test_isolated(self):
        self.assertEqual(self.route(), "direct")

    def test_review_chain(self):
        rows = scenario("reviewed")
        self.assertEqual(decide(rows, FIXTURE, "D1")["mode"], "compact")
        with self.assertRaisesRegex(ValueError, "unavailable"):
            decide(rows, FIXTURE, "D2")
        rows[-1]["risk"] = "high"
        self.assertEqual(decide(rows, FIXTURE, "D1")["mode"], "routed")

    def test_conservative_defaults(self):
        for name in ("verification", "risk"):
            self.rows = scenario("isolated")
            del self.rows[0][name]
            self.assertEqual(self.route(), "routed")

    def test_escalations(self):
        for change in (dict(risk="medium"), dict(verification="manual"),
                       dict(inputs=[f"source{i}.py" for i in range(5)]),
                       dict(writes=["one.py", "two.py"]),
                       dict(workflow="release", step="package"),
                       dict(workflow="legacy-maintenance", step="change"),
                       dict(status="changes_requested", reason="retest")):
            with self.subTest(change=change):
                self.rows = scenario("isolated")
                self.rows[0].update(change)
                self.assertEqual(self.route(), "routed")

    def test_rework_persists_after_start(self):
        self.rows[0].update(status="changes_requested", reason="retry")
        self.rows = transition(self.rows, FIXTURE, "D2", "start")
        self.assertEqual(self.route(), "routed")
        with self.assertRaises(ValueError):
            transition(self.rows, FIXTURE, "D2", "finish")

    def test_blocked(self):
        self.rows = transition(self.rows, FIXTURE, "D2", "block", reason="pending")
        with self.assertRaises(ValueError):
            self.route()

    def test_packet_preserves_scope(self):
        for name, mode in [("isolated", "direct"), ("reviewed", "compact"), ("critical", "routed")]:
            rows = scenario(name)
            key = rows[0]["id"]
            original = json.loads(build(rows, FIXTURE, key)[0])
            packet = json.loads(build(rows, FIXTURE, key, auto=True)[0])
            self.assertEqual(packet["routing"]["mode"], mode)
            self.assertEqual(packet["task"], original["task"])
            self.assertIn("kit/docs/SECURITY_AND_ENV.md", packet["documents"])
            self.assertIn("kit/.agents/" + packet["role"] + ".md", packet["documents"])
            self.assertIn("input/original.py", packet["documents"])
            self.assertEqual("kit/workflows/bugfix.md" in packet["documents"], mode == "routed")
            with self.assertRaisesRegex(ValueError, "budget"):
                build(rows, FIXTURE, key, 100, auto=True)

    def test_automatic_recovery(self):
        with patch("tools.auto_demo.infer", side_effect=AssertionError):
            result = demonstrate("reviewed", 42)
        self.assertEqual([r["mode"] for r in result["attempts"]], ["compact", "routed"])
        self.assertEqual((result["calls"], result["tokens"]), (5, 5856))
        self.assertTrue(result["complete"])

    def test_no_retry_after_success(self):
        for case in ("isolated", "reviewed", "critical"):
            result = demonstrate(case, 41)
            self.assertTrue(result["complete"])
            self.assertEqual(len(result["attempts"]), 1)

    def test_no_retry_loop(self):
        for mode, count in (("direct", 2), ("compact", 2), ("routed", 1)):
            result = execute({"mode": mode}, lambda m: {"complete": False, "calls": []})
            self.assertFalse(result["complete"])
            self.assertEqual(len(result["attempts"]), count)

    def test_no_retry_on_access_error(self):
        calls = []

        def denied(mode):
            calls.append(mode)
            raise PermissionError()

        with self.assertRaises(PermissionError):
            execute({"mode": "compact"}, denied)
        self.assertEqual(calls, ["compact"])
