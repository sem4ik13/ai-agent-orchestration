import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import discount_demo, engine
from tools.auto_demo import scenario
from tools.contracts import ROOT, read
from tools.demo_report import replay
from tools.discount_demo import FIXTURE, candidate, run
from tools.routing import decide
from tools.task_manager import update


class StabilizationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "queue"
        shutil.copytree(FIXTURE, self.base)
        self.path = self.base / "tasks.json"

    def test_bad_templates_rejected(self):
        source = self.base / "original.py"
        original = source.read_text(encoding="utf-8")
        for mutation in ("// 5", "/ 10", "// 10 + 1", "// 10\n    extra = 1", "// 10 # drift"):
            source.write_text(original.replace("// 10", mutation), encoding="utf-8")
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                candidate(self.base, ">=")
        source.write_text(original.replace("member and ", ""), encoding="utf-8")
        with self.assertRaises(ValueError):
            candidate(self.base, ">=")

    def test_modified_output_rejected(self):
        write = Path.write_text

        def corrupt(path, data, **kwargs):
            if path.name == "corrected.py":
                data = data.replace("// 10", "// 5")
            return write(path, data, **kwargs)

        with patch.object(Path, "write_text", corrupt), self.assertRaises(ValueError):
            candidate(self.base, ">=")

    def test_rework_survives_pause(self):
        rows = scenario("isolated")
        rows[0].update(status="changes_requested", reason="Review the boundary")
        for _ in range(2):
            rows = engine.transition(rows, self.base, "D2", "block", reason="Await fixture")
            rows = engine.transition(rows, self.base, "D2", "unblock")
            self.assertEqual(rows[0]["status"], "changes_requested")
            rows = engine.transition(rows, self.base, "D2", "start")
            self.assertEqual(rows[0]["reason"], "Review the boundary")
            self.assertEqual(decide(rows, self.base, "D2")["mode"], "routed")

    def stale_pair(self):
        rows = []
        for key in ("A1", "B1"):
            task = dict(scenario("isolated")[0], id=key, writes=[key + ".txt"])
            rows.append(task)
            artifact = self.base / (key + ".txt")
            artifact.write_text("before", encoding="utf-8")
            report = {"task": key, "role": "developer", "summary": "Example",
                      "checks": [{"name": task["check"], "expected": "ok",
                                  "actual": "ok", "outcome": "pass"}],
                      "artifacts": [artifact.name], "limitations": "Example only"}
            (self.base / (key + ".json")).write_text(json.dumps(report), encoding="utf-8")
            rows = engine.transition(rows, self.base, key, "start")
            rows = engine.transition(rows, self.base, key, "submit", report=key + ".json")
            rows = engine.transition(rows, self.base, key, "approve", actor="simulation",
                                     reason="test", confirm=rows[-1]["digest"])
            rows = engine.transition(rows, self.base, key, "finish")
        rows.append(dict(scenario("isolated")[0], id="C1", depends=["A1", "B1"],
                         status="in_progress"))
        self.path.write_text(json.dumps(rows), encoding="utf-8")
        (self.base / "A1.txt").write_text("different", encoding="utf-8")
        (self.base / "B1.txt").unlink()
        return rows

    def test_atomic_recovery(self):
        rows = self.stale_pair()
        before = self.path.read_bytes()
        plan = engine.audit(rows, self.base)
        self.assertEqual(set(plan["stale"]), {"A1", "B1"})
        self.assertEqual(plan["dependents"], ["C1"])
        self.assertEqual(self.path.read_bytes(), before)
        with self.assertRaises(ValueError):
            update(self.path, None, "reopen-stale", reason="retry", confirm="wrong")
        self.assertEqual(self.path.read_bytes(), before)
        update(self.path, None, "reopen-stale", reason="retry", confirm=plan["confirm"])
        after = read(self.path, "tasks")
        self.assertEqual([t["status"] for t in after],
                         ["changes_requested", "changes_requested", "pending"])
        self.assertEqual(len(engine.validate(after, self.base)), 2)
        backup, = (self.base / "backups").glob("*.json")
        self.assertEqual(backup.read_bytes(), before)

    def test_prompt_substitution(self):
        def answer(*args):
            return {"choice": ">=", "summary": "Example"}, {}
        record = run("direct", 41, answer)
        replay(record)
        with patch("tools.discount_demo.INSTRUCTION", "x" * len(discount_demo.INSTRUCTION)):
            with self.assertRaises(ValueError):
                replay(record)

    def test_expired_preview(self):
        plan = engine.audit(self.stale_pair(), self.base)
        (self.base / "A1.txt").write_text("newer data", encoding="utf-8")
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "audit changed"):
            update(self.path, None, "reopen-stale", reason="recheck", confirm=plan["confirm"])
        self.assertEqual(self.path.read_bytes(), before)

    def test_stale_parent_and_child(self):
        base = ROOT / "examples/greenfield"
        shutil.copytree(base, self.base, dirs_exist_ok=True)
        for name in ("openapi.json", "requirements.json"):
            file = self.base / name
            file.write_bytes(file.read_bytes() + b"\n")
        rows = read(self.path, "tasks")
        plan = engine.audit(rows, self.base)
        self.assertEqual(set(plan["stale"]), {"G1", "G2"})
        rows = engine.reopen_stale(rows, self.base, confirm=plan["confirm"], reason="retest")
        self.assertEqual([r["id"] for r in engine.validate(rows, self.base)], ["G1"])
        with self.assertRaises(ValueError):
            engine.transition(rows, self.base, "G2", "start")

    def test_recorded_v2(self):
        data = json.loads((ROOT / "benchmarks/validation-v2/results.json").read_text("utf-8"))
        self.assertEqual(data["format_version"], 2)
        for record in data["runs"]:
            self.assertTrue(record["revisions"])
            replay(record)
            del record["calls"][0]["prompt_sha256"]
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                replay(record)

    def test_cli_batch(self):
        import subprocess
        import sys
        self.stale_pair()
        cmd = [sys.executable, "-B", "-m", "tools.task_manager", str(self.path)]
        preview = json.loads(subprocess.check_output([*cmd, "audit"], cwd=ROOT))
        applied = json.loads(subprocess.check_output(
            [*cmd, "reopen-stale", "--reason", "retest", "--confirm", preview["confirm"]],
            cwd=ROOT))
        self.assertEqual(set(applied["changed"]), {"A1", "B1", "C1"})
