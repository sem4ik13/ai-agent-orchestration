import tempfile
import unittest
from pathlib import Path

from tools.check_repo import PRIVATE, check, sources
from tools.contracts import local


class DistributionTests(unittest.TestCase):
    def test_inventory(self):
        files = check()
        self.assertIn(".agents/planner.md", files)
        self.assertIn(".github/workflows/ci.yml", files)
        self.assertIn("LICENSE", files)

    def test_exclude_local_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("work", "dist", "backups", ".git", "__pycache__"):
                (root / name).mkdir()
                (root / name / "private.json").touch()
            self.assertEqual(sources(root), {})

    def test_unknown_files_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").touch()
            with self.assertRaises(ValueError):
                sources(root)

    def test_path_filter(self):
        for name in ("NUL.txt", "aux", "CON", "COM1.md", "folder/PRN"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                local(Path.cwd(), name)
        self.assertTrue(PRIVATE.search("mail" + "@" + "example.invalid"))
        self.assertTrue(PRIVATE.search("ghp_" + "x" * 24))
