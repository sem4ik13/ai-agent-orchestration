import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.context_builder import build
from tools.contracts import ROOT, ROUTES, SCHEMAS, read, role, schema
from tools.engine import transition, validate
from tools.task_manager import update


class QueueTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name) / "fixture"
        shutil.copytree(ROOT / "examples/greenfield", self.base, ignore=shutil.ignore_patterns("backups"))
        self.path = self.base / "tasks.json"
        self.tasks = read(self.path, "tasks")
        self.target = self.tasks[2]
        self.report = {"task": "G3", "role": "initializer", "summary": "Example setup",
                       "artifacts": ["env.md"], "limitations": "Synthetic fixture",
                       "checks": [{"name": self.target["check"], "expected": "ok",
                                   "actual": "ok", "outcome": "pass"}]}
        self.write_report()
        (self.base / "env.md").write_text("Example setup", encoding="utf-8")

    def write_report(self):
        (self.base / "reports/G3.json").write_text(json.dumps(self.report), encoding="utf-8")

    def ready(self):
        return [t["id"] for t in validate(self.tasks, self.base)]

    def step(self, action, key="G3", **kwargs):
        self.tasks = transition(self.tasks, self.base, key, action, **kwargs)
        return self.tasks[2]

    def submit(self):
        self.step("start")
        return self.step("submit", report="reports/G3.json")["digest"]

    def approve(self):
        self.step("approve", actor="example-owner", reason="checked", confirm=self.submit())

    def test_initial_and_routing(self):
        self.assertEqual(self.ready(), ["G3", "G4"])
        self.assertEqual(role(self.target), "initializer")
        profiles = {p.stem for p in (ROOT / ".agents").glob("*.md")} - {"README"}
        self.assertEqual(profiles, {r for route in ROUTES.values() for r in route.values()})
        for flow, route in ROUTES.items():
            for stage, expected in route.items():
                self.assertEqual(role({"workflow": flow, "step": stage}), expected)

    def test_schema_files(self):
        for name in SCHEMAS:
            path = ROOT / "schemas" / (name + ".schema.json")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), schema(name))

    def test_partial(self):
        self.approve()
        self.step("finish")
        self.assertEqual(self.ready(), ["G4", "G5"])

    def test_blocked(self):
        self.step("block", reason="pending")
        self.assertEqual(self.ready(), ["G4"])
        with self.assertRaises(ValueError):
            self.step("start")
        self.step("unblock")
        self.assertIn("G3", self.ready())

    def test_cycle(self):
        self.target["depends"].append("G8")
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.ready()

    def test_premature_completion(self):
        self.tasks[-1].update(status="done")
        with self.assertRaisesRegex(ValueError, "unfinished"):
            self.ready()

    def test_invalid_entries(self):
        for change in (dict(id="G1"), dict(step="missing"), dict(depends=["XX"]),
                       dict(status="done"), dict(status="blocked"), dict(check=""),
                       dict(requirement="UNKNOWN"), dict(evidence="-"), dict(writes=["../x"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(self.tasks[:-1] + [dict(self.tasks[-1], **change)], self.base)

    def test_context_is_scoped(self):
        data, skipped = build(self.tasks, self.base, "G4")
        packet = json.loads(data)
        self.assertNotIn("input/openapi.json", packet["documents"])
        self.assertEqual(skipped, 1)
        self.assertEqual(list(packet["dependencies"]), ["G2"])
        self.assertEqual(packet["role"], "ui")
        self.assertIn("input/openapi.json", json.loads(
            build(self.tasks, self.base, "G3")[0])["documents"])

    def test_byte_budget(self):
        size = len(build(self.tasks, self.base, "G3")[0])
        build(self.tasks, self.base, "G3", size)
        with self.assertRaisesRegex(ValueError, "budget"):
            build(self.tasks, self.base, "G3", size - 1)

    def test_unavailable_task(self):
        with self.assertRaises(ValueError):
            build(self.tasks, self.base, "G5")

    def test_missing_and_private_input(self):
        for path in ["missing.md", ".env", "a/../x.md", "logs/a.log", "x.key",
                     "backups/report.md", "/input.md", "folder\\file.md"]:
            self.target["inputs"] = [path]
            with self.subTest(path=path), self.assertRaises(ValueError):
                build(self.tasks, self.base, "G3")

    def test_write_conflict(self):
        self.tasks[3]["writes"] = ["env.md"]
        self.step("start")
        self.assertNotIn("G4", self.ready())
        with self.assertRaises(ValueError):
            self.step("start", "G4")

    def test_report_and_approval_required(self):
        with self.assertRaises(ValueError):
            self.step("finish")
        digest = self.submit()
        with self.assertRaises(ValueError):
            self.step("finish")
        with self.assertRaises(ValueError):
            self.step("approve", actor="owner", reason="checked", confirm=digest[::-1])

    def test_failed_checks(self):
        self.step("start")
        for value in ["skipped", "fail"]:
            self.report["checks"][0]["outcome"] = value
            self.write_report()
            with self.assertRaisesRegex(ValueError, "not all"):
                self.step("submit", report="reports/G3.json")

    def test_missing_report_or_artifact(self):
        self.step("start")
        for name in ["missing.json", "reports/G1.json"]:
            with self.assertRaises((ValueError, OSError)):
                self.step("submit", report=name)
        self.report["artifacts"] = ["missing.md"]
        self.write_report()
        with self.assertRaises(ValueError):
            self.step("submit", report="reports/G3.json")

    def test_changed_evidence(self):
        self.approve()
        (self.base / "env.md").write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.step("finish")
        self.step("reopen", reason="review again")
        self.assertEqual(self.tasks[2]["status"], "changes_requested")
        self.step("start")

    def test_reopen_cascades(self):
        self.approve()
        self.step("finish")
        self.step("start", "G5")
        self.step("reopen", "G2", reason="contract changed")
        self.assertEqual(self.ready(), ["G2"])
        self.assertEqual(self.tasks[4]["status"], "pending")
        self.assertNotIn("approval", self.tasks[2])

    def test_safe_write(self):
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            update(self.path, "G3", "finish")
        self.assertEqual(self.path.read_bytes(), before)
        update(self.path, "G3", "start")
        backup, = (self.base / "backups").glob("*.json")
        self.assertEqual(backup.read_bytes(), before)
        self.assertEqual(read(self.path, "tasks")[2]["status"], "in_progress")

    def test_lock(self):
        self.path.with_suffix(".lock").touch()
        with self.assertRaises(FileExistsError):
            update(self.path, "G3", "start")

    def test_cli(self):
        for script, args in [("check_tasks", ["--role", "ui"]),
                             ("context_builder", ["--task", "G3"]),
                             ("task_manager", ["G3", "start"])]:
            run = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / (script + ".py")),
                                  str(self.path), *args], capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            if script == "context_builder":
                self.assertEqual(json.loads(run.stdout)["role"], "initializer")

    def test_changed_input_after_approval(self):
        (self.base / "isolated.md").write_text("baseline", encoding="utf-8")
        self.target["inputs"] = ["isolated.md"]
        self.approve()
        (self.base / "isolated.md").write_text("new baseline", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.step("finish")

    def test_report_changed_after_submit(self):
        digest = self.submit()
        self.report["summary"] = "Updated after review"
        self.write_report()
        with self.assertRaisesRegex(ValueError, "stale"):
            self.step("approve", actor="example", reason="checked", confirm=digest)

    def test_duplicate_json_keys(self):
        self.path.write_text('[{"id": "G1", "id": "G2"}]', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            read(self.path, "tasks")
